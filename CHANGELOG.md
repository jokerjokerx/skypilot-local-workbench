# Changelog

## 0.9.14 candidate — prepare the versioned project landing and release documentation

- 整合个人工作助手项目主页、明确版本来源的合成浏览器截图、贡献指南和源码问题反馈模板；运行包随附对应文档和固定截图，反馈模板只在源码。打包时公开版为 v0.7.1 Beta；0.9.14 Beta 的实际下载状态以 GitHub Releases 为准，不宣称真实桌面全量控制或在线模型兼容性。
- 此版仅对项目资料、发行资源与版本做一致性整合，没有新增桌面自动化功能或变更模型执行能力。

## 0.9.13 candidate — clearer local file labels and build preflight

- 本机文档、AI 草稿备份恢复和今日事项恢复采用共享文件名标签：保留可见的首尾与 Unicode 字符边界，明确标注缩短；窄屏换行不溢出。区分相同长前缀但不同尾部的名字不代表来源认证。AI 备份、恢复核对区增加明确辅助可访问标题。
- Linux 发布工具增加实际本机预检：缺少精确 SDK、离线五包、GNU readelf、Node、回环环境或构建空间都在启动 build 目录前明确失败；原来所有构建和重解门禁仍必须通过。[官方固定输入与预检](docs/BUILD-INPUTS.zh-CN.md)。
- 两个早期媒体模拟页面夹具补齐正式页面所用的本机样式与类祖先，原有断言不放松。

## 0.9.12 candidate — carry literal selected excerpts into a checklist

- 摘录篮可手工勾选最多三段符合单行长度限制的原话，核对后明确填入清单输入；仍需在清单预览并确认添加。原件、未选内容与未提交工作不变，不使用模型。[练习与边界](docs/EXCERPT-TO-CHECKLIST.zh-CN.md)。
- AI 主草稿（任务、原文）可手动明确下载 JSON v1 备份，空白草稿才允许确认恢复；不保存回复、追问、模型设置/密钥字段，不自动操作或发送。[练习与边界](docs/AI-DRAFT-RESUME.zh-CN.md)。
- 语音预览/确认恢复键盘焦点（等待期间用户移焦不抢回）；图片识读在同一已核实配置下刷新不再丢失上一轮已完成建议，但作废尚未发送的核对，图片/任务/模型变化和配置不明时清除不再匹配的结果。
- 发布工程增加独立源码 ZIP/运行 TAR 配对核验器，标准库只读验证固定摘要、内层清单、发布资源、路径、版本及静态验收范围，不启动程序或调用模型。

## 0.9.11 candidate — download reviewed handover text without an AI model

- 摘录篮明确核对后可直接下载交班 TXT 副本，不依赖空 AI 草稿，不自动上传。UTF-8 文件可手动重新读取，编号、原话空格和 Unicode 保留。[练习与边界](docs/HANDOVER-TXT.zh-CN.md)。
- 小窗口首次操作和目标引导：打开建议步骤及模型设置时，让真实键盘焦点进入可见区域，不启动文件读取、语音或模型任务。
- 明确 JSON 清单备份中的用户手输私密文字仍是明文；区分运行包根目录的能力说明链接与源码位置。

## 0.9.10 candidate — resume a checklist on another day

- 今日事项新增明确核对并下载 JSON v1 备份，无需设置账号或模型。下次仅从所选的备份本机验证恢复；保留文字、顺序、重复项和勾选状态，不覆盖未提交输入或编辑，也不自动开工。[练习与恢复边界](docs/CHECKLIST-RESUME.zh-CN.md)。

- Ctrl+K 快捷任务面板覆盖 12 个现有工具，优先列出日常 AI、文档、清单、截图、语音、模型设置；小窗口长列表滚动不再推走焦点。只定位面板，不自动执行。
- 保留已完成 AI 回复和对应原文引证：未提交的追问取消、同一模型状态刷新不再误清空；真实模型切换或断开仍使相关授权失效，避免展示错配证据。
- 发布工具合并累积版本门禁，拒绝未审核版本和漏掉历史指南；新增确定性源码 ZIP 校验器。此前冻结的 0.9.9 运行包与源码 ZIP 均逐字节复现。[发布工程说明](docs/RELEASE-ENGINEERING.zh-CN.md)。

## 0.9.9 candidate — combine reviewed excerpts from personal notes

- TXT / Markdown 纯文字可在浏览器内严格按 UTF-8 读取。交班摘录篮可从多份笔记、Word 或幻灯片保留最多三段，最终核对全文后写入空草稿。不自动上传或覆盖工作，关闭即清空。[个人交班练习](docs/NOTES-HANDOFF.zh-CN.md)

- Linux 启动器现在可合并分段到达的就绪提示（限时、限长）；正常就绪不再因提示拆段而被误判为失败。

## 0.9.8 candidate — choose the model API protocol explicitly

- 文字和识图支持选择 Chat Completions（默认）或 Responses，确认前显示实际协议、服务地址和模型；语音转写仍使用独立接口。不会自动探测或切换协议；本机模拟不是线上验收。[接入说明](docs/PROVIDER-PROTOCOLS.zh-CN.md)

## 0.9.7 candidate — turn a selected presentation into a personal checklist

- 本机文档工具支持选定的 PPTX，按幻灯片顺序提取支持的正文；不放映，不读取备注、隐藏页正文、媒体或外链目标，也不把文档发给模型。
- 「今天的事项」支持核对、确认添加、勾选、编辑和确认导出 TXT。清单不持久化，不自动执行任务或提醒。[练习与限制](docs/PRESENTATION-AND-CHECKLIST.zh-CN.md)。

## 0.9.6 candidate — mask selected pixels, locate exact quotes, and choose DOCX lines

- 已选择的图片可手动框选像素、核对不透明 PNG，再决定是否做本机 OCR 或模型识图；并非自动脱敏，失败不发原图。
- 文字回答可在本轮已提交原文快照中逐字定位引文，区分唯一、重复与未命中；不增加模型请求，也不证明推断正确。[遮盖与引文练习](docs/IMAGE-MASK-AND-QUOTES.zh-CN.md)。
- DOCX 正文增加手填首尾行号的选段方式，两端均包含，最多 8,000 个 UTF-16 单元；核对后才能填草稿，不自动全选或发送。[体验范围](docs/DOCX-HANDOFF.zh-CN.md)。候选版不等于公开发布。

## 0.9.5 candidate — review a selected DOCX locally

- 新增单份 DOCX 正文提取入口，适用于交班纪要、工作说明、简短文档。只在本机处理明确选中的文件，不承诺还原 Word 版式。
- 新增本机文档任务建议；手动核对并选择正文片段后，可填入完全空白的 AI 草稿。保留已有任务或结果，不自动调用模型。
- 设定文件大小、正文、ZIP 和 XML 边界；拒绝不支持的输入，取消或超限不返回部分结果。

## 0.9.4 candidate — dictate locally and check a model with a synthetic note

- 在支持设备端语音识别且已经装好相应语言包的浏览器里，可以选择普通话或英语，主动听写一句待办并手改结果。无语言包、无权限或浏览器不支持时仍可打字；不自动安装，不改走云端。语音听写不使用图片 OCR 的字库。
- 本机图片 OCR 可从本机已有且通过检查的英语、简体、繁体中文字库中选一种。独立合成引擎测试中，两张正向简体卡共 10 行全对；一张繁体卡漏了四字标题，低清和旋转图均失败。不代表任意桌面或图片识别率。
- 原生 TXT 交接要求用户主目录位于经验证的本机持久文件系统；不满足时不创建文件，仍可手动下载。
- 在线模型设置新增「准备一次合成测试（不发送）」：只往空草稿填入虚构提醒，手动核对接收方、模型、实际内容并确认后才请求提供方，可能计费。[操作、失败情形及验收界限](docs/DICTATION-AND-MODEL-CHECK.zh-CN.md)。这是候选版，不是公开发布声明、真实麦克风口述或线上服务验证。

## 0.9.3 candidate — copy printed English text from a selected image

- 在单图预览里明确点击本机 OCR：先检查可用性，确认后才识别当前预览中的印刷英文。可用时调用本机已有的固定 Tesseract 与英文语言数据；不需要模型 Key，不联网、不自动补装组件、不回退到远程服务。
- 适用于「照着交班卡抄日期和待办」等场景，不是图片语义理解、自动翻译或中文识别。[合成交班卡、核对方法和不可用时的处理](docs/LOCAL-OCR.zh-CN.md)。候选版，不代表已公开发布。

## 0.9.2 candidate — hand off a reviewed draft to Mousepad

- Linux 图形模式可在一次核对确认后新建私人 UTF-8 TXT，交给固定 Mousepad。普通启动默认关闭；不支持的设备仍可用浏览器下载。不接收自选命令或现有文件路径。
- 关闭 SkyPilot 不会撤销已创建的文件；打开请求的回执不证明编辑器窗口出现。见[操作说明与独立的真实桌面验收步骤](docs/NATIVE-DRAFT.zh-CN.md)。本条目不是公开发布声明。

## 0.9.1 candidate — switch models and read replies aloud

- 在本机页面设置或断开本次运行的模型服务，不必重启或改配置文件；保存设置不会查询模型列表、验证 Key 或试发请求。发送前核对接收地址和模型，切换配置后旧核对作废。
- 文字、看图结果或已编辑的语音文字可按需使用浏览器标为本机的声音朗读；可停止。没有合适声音时保留文字，不回退到云端配音。
- 原有单窗口静帧与短录音仍是「选取、预览、核对、确认」的独立流程，不持续录屏或常听。[使用手册和验证边界](docs/CORE-WORKFLOWS.zh-CN.md)。这是候选源码；不代表已公开发布、已验证线上模型或已用实体设备实测。

## 0.9.0 candidate — image and voice handoffs

- 新增本机目标入口：从截图、语音、交接文件等日常目标推荐内置工具。由用户逐步打开，不自动操作第三方软件。
- 新增单图识读与短音频转写接口；上传前先在本机预览、核对目的地和具体模型，再单次确认。语音可手改再主动送入文字草稿。远程转写需要单独配置音频模型；没有 Key 可用本机流程或模拟。
- 运行包包含合成交班卡、约五秒合成语音和三份练习附件。[0.9.0 工作流程及验证边界](docs/CORE-WORKFLOWS.zh-CN.md)。这是候选版，不代表已公开发布或已验证任何真实模型供应商。

## 0.8.0 candidate — opt-in AI work assistant

- 新增「AI 工作助手」：手动输入任务与原文，或从文本工具明确送入草稿；逐次核对内容和目标，再请求模型。模型只返回建议，支持复核、复制和导出 TXT；不执行动作或改写源文件。
- 提供三种状态：默认仅本机工具、无需密钥的本地流程模拟，以及由用户配置的 HTTPS 模型服务。模拟不代表线上服务已实测，原公开 0.7.1 运行包不会自动得到新功能。
- [0.8.0 使用与构建说明](docs/AI-ASSISTANT.zh-CN.md)。本条目不表示候选版已发布，不表示支持全系统桌面控制。

## v0.7.1-beta — first public Linux Beta

- Compare two local inventory workbooks. The new **hide unchanged** filter operates on the complete comparison snapshot before pagination, including changed, added, removed and uncertain items.
- Show a CSV/TSV warning when transferring data into the line-oriented text tools: deduplication of physical lines is not deduplication of table records.
- The public Beta packages the tested v0.7.1 application without altering its runtime. It includes the local file manifest, text comparison, PNG cover crop and small-video metadata tools.

首次公开 Beta，程序内的版本号为 `0.7.1`；Beta 指本次公开发布渠道。[验证范围](docs/BETA-VERIFICATION.md)。
