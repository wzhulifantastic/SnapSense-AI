# SnapSense AI · 截图制卡

[AnkiWeb 插件页](https://ankiweb.net/shared/info/1513627628) · **安装代码** `1513627628` · [GitHub Releases](https://github.com/wzhulifantastic/SnapSense-AI/releases/latest)

在游戏、影视字幕或网页截图中标出想学的词，提取目标词和原句，直接用已有的 Anki 笔记类型制卡。

Capture words in context from games, videos and web pages. A Windows desktop add-on for Anki with a Chinese interface.

**使用前请留意**　手动制卡无需 AI。识图需要自备支持图片的 OpenAI Chat Completions 服务和相应密钥，第三方可能收费。识图会上传整张标注截图，框选词组不会裁掉周围画面。提问会累计本图全部成功文字问答，轮数越多，可能消耗的 Token 越多。详见[隐私说明](PRIVACY.md)。

## 安装与升级

仅支持 Windows 桌面版 Anki（Qt 6，内置 Python 3.10+），无需 AnkiConnect。已在 Anki 26.09.4 上实测。插件的设计下限为 23.10，尚未在该版本实测。可通过 AnkiWeb 安装的版本范围以[商店页面](https://ankiweb.net/shared/info/1513627628)为准。

> **从本地版或旧版切换到 AnkiWeb** 请先备份字段映射和提示词，卸载本地版（`snapsense_ai`）、ShotLex 或早期截图制卡版，重启 Anki 后再安装。设置不会自动迁移。同一 Anki 用户目录下的各档案共用插件，请勿同时启用两个版本。

### 通过 AnkiWeb 安装（推荐）

1. 在 Anki 中打开「工具 → 插件 → 获取插件」。
2. 粘贴安装代码 `1513627628`，点击「确定」。
3. 安装完成后重启 Anki，从「工具 → SnapSense AI · 截图制卡」打开插件。

后续可在「工具 → 插件」中点击「检查更新」。

### 从文件安装

从 [GitHub Releases](https://github.com/wzhulifantastic/SnapSense-AI/releases/latest) 下载以 `.ankiaddon` 结尾的文件。在 Anki 中选择「工具 → 插件 → 从文件安装」，选中该文件并重启 Anki。更新本地版时，下载新版安装包并重复上述操作。

## 第一次制卡

1. 在「制卡设置」选择普通牌组和非填空笔记类型。至少需要两个字段。比如目标词映射到正面，原句映射到背面。首字段必须有内容且不能重复，日期和截图可选。保存后仅作用于新笔记，模板由用户管理。筛选牌组不支持直接写入。
2. 点击「开始截图」并拖选区域，右键取消。用矩形或荧光笔标记目标，跨行可以分两笔。也可开启剪贴板监听，接收其他工具复制的图片。混合缩放多屏若出现偏移，请先用此方式取图。窗口和控件模式只截取可见内容，浏览器和游戏可能只能识别整个窗口。
3. 手填目标词和完整原句即可「写入 Anki」。首次使用请选测试牌组。如需 AI，先按下文配置，点「提取词句」核对后写入。「AI 提取并制卡」会补齐缺项并尝试直接写入。识别可能出错，请检查结果。
4. 「快速提问」发送保存的问题。「提问」发送输入框里的问题。两者共享本图对话。提取单独使用提取提示词，需保留 text 和 context 的 JSON 返回格式。

## AI 服务

在「AI 服务」填写 Base URL、API Key 和视觉模型 ID。示例 https://api.example.com/v1 仅演示格式。根地址自动补 /v1，可填写带路径的中转地址或完整 /chat/completions 地址。远程只接受 HTTPS。本机 HTTP 限 localhost、127.0.0.1、[::1]。不要在网址中放密钥、查询参数或片段。获取模型失败时可手填模型 ID。

同一服务地址留空密钥会沿用原值。卸载前可在「AI 服务 → 清除本机配置」确认删除。环境变量回退及手动清除方式见[隐私说明](PRIVACY.md)。

## 构建与许可

用 Python 3.10+ 在仓库根目录执行 python build.py，dist 下生成安装包及校验文件。版本由 addon/version.py 管理。详见[发布清单](RELEASE.md)。

Copyright (C) 2026 SnapSense AI contributors. 本项目使用 [GNU AGPL-3.0-only](LICENSE)。内置 [markdown-it 14.1.1 源码](https://github.com/markdown-it/markdown-it/tree/14.1.1) 对应的发行版使用 [MIT 许可](addon/markdown-it.LICENSE)。
