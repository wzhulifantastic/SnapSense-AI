# SnapSense AI 发布清单

- [ ] 在 Windows 桌面版确认 Anki 版本、Qt 版本及最低兼容版本。检查非 Windows 打开菜单的提示。上传时按验证结果填写最低版本。
- [ ] 使用独立的 Anki 数据目录手动检查全新安装与旧版切换。新建档案仍共用插件及本机服务配置。确认只出现一个菜单入口。
- [ ] 在测试牌组检查双字段映射、填空与筛选牌组拦截、首字段空值与重复提示、纯文本与附图写入。
- [ ] 混合 DPI 双屏检查区域和窗口截图、右键取消、放大标注。空队列连续复制七张不同图片，预期一张编辑、五张等待、一张跳过。
- [ ] 确认取消附图后仍发送文字历史，换图重置对话。检查切换档案、预览清理、清除服务和环境变量回退。用临时配置，避免误删日常凭据。
- [ ] 人工核对 [AnkiWeb 条款](https://ankiweb.net/account/terms) 和 [插件目录](https://ankiweb.net/shared/addons)。核对名称、服务披露、数字 ID、渠道冲突和更新路径。上传前填写真实源码与隐私说明链接。
- [ ] 核对构建清单和 SHA-256。只发布 main 和对应版本标签，不推送内部检查点。确保发布的源码与发行包对应。

## AnkiWeb 介绍草稿

SnapSense AI – Screenshot to Anki (Windows, Qt 6, Chinese UI)

Capture a screenshot, mark a phrase and save it with its sentence to an existing Anki note type. Manual entry works without AI. Optional clipboard monitoring accepts images from all applications. AI extraction sends the entire annotated image to your configured provider. Chat sends conversation text and optionally the current image. Bring your own compatible API credentials. Fees may apply. Back up settings and remove any local installation before installing the AnkiWeb version. Regular decks and non-cloze note types only.
