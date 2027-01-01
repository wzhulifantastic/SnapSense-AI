# SnapSense AI · 截图制卡

**Turn any screenshot into an Anki card.**

从游戏、字幕或网课截图创建笔记，自选保存图片、手写内容或 AI 生成的解释。可以沿用已有的笔记类型，无需安装 AnkiConnect。

[AnkiWeb](https://ankiweb.net/shared/info/1513627628) · 安装代码 `1513627628` · [下载安装包](https://github.com/wzhulifantastic/SnapSense-AI/releases/latest) · [反馈问题](https://github.com/wzhulifantastic/SnapSense-AI/issues)

![SnapSense AI 界面预览](docs/preview.png)

## 安装

适用于 Windows 桌面版 Anki（Qt 6）。

1. 打开「工具 → 插件 → 获取插件」，输入 `1513627628` 并确认。如果已下载 `.ankiaddon` 文件，也可以选择「从文件安装」。
2. 重启 Anki，打开「工具 → SnapSense AI · 截图制卡」。

## 制作第一张卡片

1. **选择字段**　在「制卡设置」选择普通牌组和非填空笔记类型。每个字段可选目标词、原句、截图、日期、手动填写、自定义 AI 或不使用。自定义 AI 点「填写提示词」，应用后保存设置。
2. **截图标词**　点击「开始截图」，拖选字幕或段落，用矩形、荧光笔或画线标出目标词。习惯用其他截图工具时，可以开启「监听剪贴板图片」。
3. **保存卡片**　点击「写入 Anki」自动补齐空的 AI 字段并保存。想先检查结果，点「AI 填充」。

生成失败可直接保存或手动修改。同一张图已请求过的字段留空时，写入不会重复请求。可主动点「AI 填充」重试。首字段不能为空或与已有笔记重复。

## AI 提取与问答（可选）

手动制卡无需密钥。使用 AI 时，在「AI 服务」中填写兼容 OpenAI Chat Completions 的服务地址、API Key 和支持图片的模型 ID，点击「保存服务」。

在右侧输入问题，按 Enter 发送，按 Shift + Enter 或 Alt + Enter 换行。常用问题可以保存到「提示词」，以后点击「快速提问」直接发送。换图后对话重置。

制卡时 AI 会收到整张标注图和全部已填文字，包括手写备注，可能产生费用。提问会带上已填草稿字段，纯文字提问可取消「提问附带标注图」。[隐私与配置说明](PRIVACY.md)

在「日志」查看最近最多 200 条请求的耗时、图片编号、缩略图和字段结果。要在关闭窗口后找回图片，可开启「保留 AI 附图的本地 PNG 副本」。

## 许可

Copyright (C) 2026 SnapSense AI contributors. 本项目使用 [GNU AGPL-3.0-only](LICENSE)。内置 [markdown-it 14.1.1 源码](https://github.com/markdown-it/markdown-it/tree/14.1.1) 对应的发行版使用 [MIT 许可](addon/markdown-it.LICENSE)。

拖动排序使用 [SortableJS 1.15.6](https://github.com/SortableJS/Sortable/tree/1.15.6)，遵循 [MIT 许可](addon/Sortable.LICENSE)。

文字日志默认开启，可在「日志」关闭。服务配置、文字日志和归档截图分别保存在插件目录的 user_files/provider.json、user_files/logs/ 和 user_files/Screenshots/。截图归档默认关闭。可在「日志」分别打开两个目录或删除对应文件。文件不自动清理。
