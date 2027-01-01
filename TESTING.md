# SnapSense AI 自动化测试与维护指南（AI / 开发者参照）

本文档说明本仓库的自动化测试分层、暴露出来的测试接口/解耦钩子、运行方式、GitHub Actions CI 配置以及维护约束，方便后续任何 AI Agent 或开发者直接接手测试与回归验证，无需每次重启 Anki 手动测。

---

## 一、快速运行

在 `SnapSense-AI` 仓库根目录执行：

```powershell
# 1. 运行全部离线自动化测试（单元测试 + 本地 HTTP Mock + Playwright UI E2E）
python -m pytest -v

# 2. 仅运行某一个测试模块
python -m pytest -v tests/test_editor_ui.py
python -m pytest -v tests/test_vision_and_history.py
python -m pytest -v tests/test_backend.py
python -m pytest -v tests/test_field_config.py

# 3. 语法校验与插件打包验证
python -m py_compile addon/*.py
python build.py
```

### 依赖说明

- Python 3.10+：`pytest`、`requests`、`playwright`
- 浏览器：CI 使用 `playwright install chromium --with-deps`；Windows 本机若未下载 Playwright Chromium，测试会自动回退到系统自带的 `msedge` 或 `chrome` 通道（见 `tests/test_editor_ui.py` 中的 `_launch_browser`）。

---

## 二、测试分层与文件清单

| 文件 | 覆盖范围 | 是否依赖 Anki / 网络 |
| :--- | :--- | :--- |
| `tests/conftest.py` | 伪造轻量的 `addon` 包命名空间，绕过 `addon/__init__.py` 对 `aqt` 的顶层导入 | 无 |
| `tests/test_field_config.py` | 中英文字段自动建议、旧映射（dict）向新列表方案迁移、保存前字段合法性校验 | 无 |
| `tests/test_backend.py` | `add_draft` HTML 转义与换行、首字段判重、空卡片拦截、非填空类型限制、写入失败时仅回滚本次新建媒体（不误删已复用媒体） | 无（注入 `FakeCol`） |
| `tests/test_vision_and_history.py` | `base_url` 安全校验（仅允许 HTTPS 与本地 HTTP）、`prompt` 组装、本地 `ThreadingHTTPServer` 模拟 OpenAI-compatible 接口（`/models`、带 PNG 图 `extract`、多轮 `ask`、HTTP 429、302 拒绝重定向、坏 JSON、密钥脱敏、PNG 归档）、`history` 日志读写/坏行容错/清理 + **可选真 API 冒烟** | 离线全覆盖（仅 `test_optional_live_api_smoke` 需联网） |
| `tests/test_editor_ui.py` | Playwright 无头浏览器加载真实 `addon/editor.html` + `markdown-it.min.js` + `Sortable.min.js`，验证正常态键盘编辑（方向键/`Backspace`/`Delete`/`Shift+方向`）、等待 AI 期间仅放行 `manual` 字段且锁住全部 AI 字段 + 防覆盖提示 + 返回后解锁、提示词弹窗编辑、多轮对话历史 | 无（拦截 `window.pycmd`） |

---

## 三、已暴露的测试接口与解耦钩子（维护清单）

为了在不启动 Anki 的前提下进行高可信度测试，生产代码中只保留了最小、零副作用的测试接口。**重构或修改这些文件时，请务必保持以下契约兼容**：

### 1. 前端只读诊断接口：`window.__snapsenseTest`（`addon/editor.html`）

位于 `addon/editor.html` 末尾脚本中，仅做只读状态读取，不修改页面行为：

```js
window.__snapsenseTest.state()
// 返回结构：
{
  filling: boolean,              // 是否处于 AI 请求等待态
  busy: boolean,                 // 是否处于写入/保存配置等忙态
  activeRequestKind: string,     // '' | 'ask' | 'extract'
  sortableDisabled: boolean,     // Sortable 拖拽排序当前是否禁用
  controlsDisabled: boolean,     // 外层 fieldset#controls 是否禁用（连接后应恒为 false）
  plan: object | null,           // 当前生效的 { deck, model, mapping }
  draft: {
    [fieldName]: {
      value: string,             // 当前文本框内容
      disabled: boolean,         // 当前是否锁定
      source: string,            // 'text' | 'context' | 'ai' | 'manual'
    }
  },
  conversation: Array<{ role, content }>, // 当前图片的多轮问答历史副本
  logsCount: number,             // 当前内存日志条数
  status: string,                // 底部 #status 状态文案
  fillNoticeHidden: boolean,     // 右下角防覆盖提示是否隐藏
  fillNoticeText: string,        // 右下角防覆盖提示正文
}
```

### 2. 前端 ↔ Python 桥接协议（`addon/editor.html` & `addon/window.py`）

Playwright 测试通过注入 `window.pycmd` 驱动页面，无需修改页面主逻辑：

- **前端 → 宿主**：`window.pycmd('shot:' + JSON.stringify({ seq, action, ...data }))`
  - 常见 `action`：`fields`、`preferences`、`ai`（`kind: 'extract' | 'ask' | 'models'`）、`config`、`save`、`capture`、`remove`、`history`、`archivePrefs`
- **宿主 → 前端**：
  - `window.shotReply(seq, result)`：回传任意请求结果（测试中可在触发 `ai` 后延迟调用，从而精确停在 `filling === true` 状态验证锁定与手动编辑）
  - `window.receiveShot({ count, skipped, message, photo })`：注入截图预览（测试中直接传 1×1 PNG `data:image/png;base64,...`）
  - `window.finishWrite(ok, message)`：回传写入 Anki 完成结果

### 3. `addon/vision.py` 测试解耦点

- **延迟导入 Qt**：`from aqt.qt import QBuffer, QIODevice` 仅在传入 Qt `QImage` 时于 `run()` 内部导入，不再在模块顶层导入，因此可在无 PyQt6 / Linux 环境中直接 `import addon.vision`。
- **图片支持 `bytes` 入参**：`vision.run(settings, kind, text, image, ...)` 的 `image` 参数除了接受 `QImage`，也接受原始 PNG `bytes`/`bytearray`，用于离线测试与 CI 冒烟。

### 4. `addon/backend.py` 测试解耦点

- **容错导入 `mw`**：顶层使用 `try: from aqt import mw except ImportError: mw = None`。
- **纯函数式依赖注入**：`add_draft(col, deck, model, mapping, values, jpeg)` 与 `_can_render_a_card(col, note, kind)` 均通过参数接收 `col`，测试可直接传入轻量 `FakeCol`（见 `tests/test_backend.py`）。

### 5. `tests/conftest.py` 包隔离钩子

- 向 `sys.modules['addon']` 注册一个仅含 `__path__` 的轻量模块对象，使 `from addon import vision, history, backend, field_config` 不会触发 `addon/__init__.py` 里对 `aqt` 的导入。

---

## 四、GitHub Actions CI 与真 API 安全测试方案

本仓库配置了两条**严格隔离**的 GitHub Actions 工作流：

1. **常规自动化测试（`.github/workflows/ci.yml`）**
   - 触发条件：`push`（`main` / `dev/**`）、`pull_request`、`workflow_dispatch`。
   - **不注入任何 Secrets**，完全离线运行：`py_compile` → `pytest -v`（全部单测 + 本地 HTTP Mock + Chromium Playwright E2E）→ `build.py` 打包 + `sha256sum` 校验。
   - 优点：每次提交/PR 100% 稳定、零 API 费用、外部 PR 无密钥泄露面。

2. **真实 AI API 冒烟测试（`.github/workflows/live-api-smoke.yml`）**
   - 触发条件：**仅限手动 `workflow_dispatch`**，并绑定独立 GitHub Environment `live-smoke`（绝不监听 `pull_request`）。
   - 执行 `pytest -v -k test_optional_live_api_smoke`，验证真实远端接口的纯文本 `ask` 与带图 `extract` JSON 解析，并断言回复中未回显密钥。
   - **安全配置要求**：
     - 在 GitHub 仓库 `Settings -> Environments -> live-smoke` 中配置独立 Secrets：
       - `SNAPSENSE_TEST_BASE_URL`
       - `SNAPSENSE_TEST_MODEL`
       - `SNAPSENSE_TEST_API_KEY`
     - **务必使用单独申请的低额度/限额测试专用 Key**，不要复用个人主 Key；可开启 Environment 的 Required Reviewers 审批进一步防护。
     - 严禁在任何测试日志、异常信息或断言中打印环境变量或完整请求头。

---

## 五、AI 维护规范与人工验证边界

### 改代码时的测试维护规则

- 改 `addon/editor.html`（锁定策略、Sortable、快捷键、提示词弹窗、问答流程）：**必须同步更新或补充 `tests/test_editor_ui.py`**，并确认 `window.__snapsenseTest.state()` 字段未破坏。
- 改 `addon/vision.py` / `addon/history.py`（提示词模板、HTTP 错误码、JSON 解析、日志格式）：**必须同步更新 `tests/test_vision_and_history.py`**。
- 改 `addon/backend.py` / `addon/field_config.py`（字段映射规则、判重、模板检查、媒体写入/回滚）：**必须同步更新 `tests/test_backend.py` / `tests/test_field_config.py`**。
- 禁止把任何真实 API Key、Token 或个人中转站地址写入测试文件或配置文件。

### 自动化无法覆盖、仍需人工实机冒烟的范围

仅在修改 `addon/window.py`（Qt6 `ScreenshotWindow` / `AnkiWebView` / `ShortcutOverride`）或 `addon/picker.py`（Windows 桌面截图取景）时，仍需重启 Windows 版 Anki 做一次快速实机冒烟：
- Windows 原生中文 IME 候选窗与组合态输入；
- Qt6 `AnkiWebView` 宿主快捷键/焦点切换与截图切回后的聚焦；
- 多显示器 / DPI 缩放下的桌面框选截图。
