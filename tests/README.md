# 独立 Linux 本机 HTTP 验收

只测试自己启动的 SkyPilot，以及脚本生成的虚构 XLSX。不读取业务数据、浏览器账号或正在运行的个人服务。测试通过严格的启动记录锁定 127.0.0.1，并在新建临时目录中启动应用。

```sh
python3 tests/http_integration.py --require-network-isolation --node "$(command -v node)" -- /绝对路径/SkyPilot.LinuxDesk
```

也可传入绝对路径的 dotnet 和 DLL。只要求 Python 标准库；传入 Node 时会对实际服务返回的 JS 做语法检查。默认测试 16 MiB 上传上限、8 KiB JSON 上限、最多 60 条预览。下载内容用 Python ZIP/XML 独立重开，不使用应用的工作簿解析代码；会验证完整筛选结果（默认 79 条匹配，只预览 60 条）、原行号、隐藏行及公式未知值。还测试替换、重复下载、停止之后旧许可失效、请求错误、私有暂存目录及不回显会话值。

如果环境不是仅回环网络，不传 `--require-network-isolation` 可做本机功能检查，但结果会明确写 `NOT_VERIFIED`，不得宣传为断网验收。接口隔离和页面 CSP 不代表已观察到应用发起的每一次系统调用。测试不启动真实浏览器 GUI，也不验证扩展。

## 桌面工作台和工作簿比较
需要 Python Playwright、Chromium（比较测试另需 openpyxl）。准备空目录、已构建的 SkyPilot 和自用回环地址；禁止用这些测试指向其它服务。

- `python3 tests/desktop_workbench.py http://127.0.0.1:端口 /绝对路径/chromium` 验证六个任务入口、文本原样显示、默认禁用桌面启动、不接受自选程序、缺会话拒绝、全局停止。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/local_files_ui.py http://127.0.0.1:端口` 使用临时合成文件，测试实际 Chromium 文件选择接入与本地预览。未验证实体机文件选择器外观。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/local_handoff_ui.py http://127.0.0.1:端口` 验证选文件、预览、送入文本工具、显式分析、不覆盖已有对照、长度上限、关闭及停止，全程用合成数据。
- `node --test tests/*.mjs tests/*.cjs web/tests/*.mjs` 测试本机状态与纯函数，模拟剪贴板、窗口预览的媒体对象不是原生桌面实测。
- 使用 `dotnet run --project tests/compare/SkyPilot.Daily.Compare.Tests.csproj -- /新的绝对目录` 生成比较样本并运行独立引擎测试（先按需使用本地 NuGet 源 restore）。然后 `python3 tests/stock_compare_browser.py - /发行包/app/SkyPilot.LinuxDesk /绝对路径/chromium /合成样本目录 /新的测试目录`；第一参数换成 .NET 路径、第二换成应用 DLL，也可验源码构建。
- `python3 tests/workbook_scale.py --app /发行包/app/SkyPilot.LinuxDesk.dll --chromium /绝对路径/chromium --nominal 10000 12000 --boundary 11000 12001` 只用合成数据测试完整下载、独立 XML 复验和上限。需要运行在只有回环的环境；不会自行修改网络。测试结果不能外推到任意布局或其它电脑。

## v0.5.1 跨工具和任务面板
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/local_handoff_ui.py http://127.0.0.1:端口` 合成文件 → 预览 → 用户点击传递 → 手动分析；验证不重读、不覆盖已有文本、不传截断项。
- `python3 web/tests/task-palette-browser.py http://127.0.0.1:端口 /绝对路径/chromium` 早期六条、0.9.10 起十二条快捷导航；验证键盘（含输入法）、焦点及 Esc，不会自动调用工具。请使用本次本机测试实例。

## v0.5.2 本机入口
- `python3 launcher/tests/test_launcher.py` 使用替身验证启动与图形会话变量、五项固定任务和 GIO 菜单动作（系统须有 GIO 以运行该动作测试；替身不会打开实际浏览器）。
- `python3 launcher/tests/test_menu_registration.py` 只在一次性用户级 XDG 测试目录注册，验证幂等、忽略其他入口，以及危险/外部路径拒绝；不会操作本机已安装的菜单。

- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/exact_duplicates_ui.py http://127.0.0.1:端口` 基于临时目录验证 Finder 的完全重复检查：默认仅读元数据，同名同尺寸不同内容不误报，过大或超预算不读取，取消、关闭、停止后不发布旧结果。无真实数据、删除或外部服务。

- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/session_receipts_ui.py http://127.0.0.1:端口` 验证本次操作只显示有限固定文案、双标签互相无记录和停车后清空，使用实际 Chromium 下载合成文件，桌面启动结果用模拟响应验证语义。

## v0.6 文件阅读和容量

以下两条版本检查需使用与待测程序同一版本的源码。先从源码根目录读取独立的期望版本（不要用待测服务返回的版本代替）：

```sh
EXPECTED_VERSION=$(python3 -c 'import xml.etree.ElementTree as E; print(E.parse("app/SkyPilot.LinuxDesk.csproj").findtext(".//Version") or "")')
```

- `node --test tests/file-capacity.test.mjs web/tests/local-delimited.test.mjs` 统计及分隔文本解析。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/file_capacity_ui.py http://127.0.0.1:端口` 验证合成文件的容量筛选及分页。
- `python3 web/tests/local-delimited-browser.py /发行包/run-skypilot /绝对路径/chromium` 验证 CSV/TSV 分列与只读原文交接。
- `python3 web/tests/markdown-outline-browser.py /发行包/run-skypilot /绝对路径/chromium` 验证 Markdown 标题跳转与原文保留。
- `python3 web/tests/local-text-sprint-browser.py http://127.0.0.1:端口/ /绝对路径/chromium` 验证逐行差异、JSON 排版、草稿保留。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/desktop/quickstart_browser.py http://127.0.0.1:端口 "$EXPECTED_VERSION"` 验证独立帮助标签和合成便笺。
- `python3 tests/workbench_navigation_ui.py http://127.0.0.1:端口 /绝对路径/chromium` 验证同页导航、真实组合输入法 Escape 与显式 Stop、触控目标和键盘。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/photo_crop_ui.py http://127.0.0.1:端口` 验证图片尺寸构图估算、原文件不修改。
- `python3 tests/desktop/check_draft_scope.py /发行包 /绝对路径/chromium`：三个标签、两个隔离浏览环境，确认服务停止与本地草稿通知范围不同。
- `python3 tests/file_preview_jump_ui.py http://127.0.0.1:端口 /绝对路径/chromium`：长文件列表的键盘预览焦点。
- `python3 web/tests/local-text-access-browser.py http://127.0.0.1:端口/ /绝对路径/chromium`：移交换行说明和辅助状态。
- `python3 web/tests/palette-discovery-browser.py http://127.0.0.1:端口 /绝对路径/chromium` 验证七类新工具导航与草稿保持。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/photo_guidance_ui.py http://127.0.0.1:端口`（测试环境需 Pillow）合成手机尺寸样本，验证现有预览限制及错误说明。
- `python3 web/tests/local-filepair-browser.py http://127.0.0.1:端口 /绝对路径/chromium`：两份合成稿件明确预览后分别交给 A/B，保护既有草稿。
- `python3 tests/file_filter_reset_ui.py http://127.0.0.1:端口 /绝对路径/chromium` 和 `python3 web/tests/palette-preview-focus.py http://127.0.0.1:端口 /绝对路径/chromium`：重置筛选保留范围，焦点直达已有可用控件。
- `python3 tests/desktop/accepted-merged-docs-paired.py /发行包/run-skypilot /绝对路径/chromium --expected-version "$EXPECTED_VERSION"`：CSV/Markdown 合成跨工具交接。
- `python3 tests/desktop/check_csv_oracle.py /发行包/app/web/local-files.mjs`：Python 标准库独立 CSV/TSV 合成数据校验。
- `python3 tests/workbench_color_scheme_ui.py http://127.0.0.1:端口 /绝对路径/chromium`：浅深色实时切换、键盘和对比度，保留数据与焦点，并验证打印/强制色不覆盖。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/file_index_cancel_ui.py http://127.0.0.1:端口`：真实 5,000/5,001 选择与取消/替换边界。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/file_index_perf.py http://127.0.0.1:端口`：同环境多轮正常操作响应测量，只用合成文件；不可外推到所有设备。
- `python3 web/tests/local-text-export-browser.py http://127.0.0.1:端口 /绝对路径/chromium`：明确确认下载文本结果，核对UTF-8字节、拒绝过期/取消/错误，不读取剪贴板。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/photo_cover_ui.py http://127.0.0.1:端口`：八种合成 JPEG 显示朝向与透明 PNG 的真实下载、独立重开像素对照和取消失效（测试需 Pillow）。
- `python3 tests/photo_cover_focus_ui.py http://127.0.0.1:端口 /绝对路径/chromium`：320/430px 明暗两套键盘取消焦点和控制大小。
- `python3 web/tests/photo-download-receipt-browser.py http://127.0.0.1:端口 /绝对路径/chromium`：两标签 PNG 固定回执、停止和迟到结果失效。
- `python3 web/tests/tidy-unique-browser.py http://127.0.0.1:端口 /绝对路径/chromium`：固定清理去重组合、手动下载、原文和对照草稿。
- `SKYPILOT_CHROMIUM=/绝对路径/chromium python3 tests/video_metadata_ui.py http://127.0.0.1:端口`：真实本地短片浏览器元数据、文件上限、错误/超时和取消；测试素材使用 FFmpeg 构造，正式程序不依赖 FFmpeg。

- `node --test tests/file-manifest.test.mjs`、`python3 tests/file_manifest_ui.py http://127.0.0.1:端口 /绝对路径/chromium`：用 65 个合成原件测试全文不读取，55 项匹配逐页核对并主动下载 JSON；用独立预期顺序及字节数重开，取消、换范围及停止不下载。


## 0.9.0: per-release packaging and launcher checks

From the **0.9.0 source root**, no provider credentials or business data are needed:

```bash
python3 -B dist-tools/tests/test_core_distribution.py
python3 -B launcher/tests/test_core_provider_launch.py
python3 -B launcher/tests/test_launcher.py
python3 -B launcher/tests/test_menu_registration.py
# Optional: the legacy deep-link harness is a standalone fixture, NOT a discoverable unittest.
python3 -B launcher/tests/test_deep_link_browser.py web /absolute/path/to/chromium
```

The packaging checks require 15, 17 and 21 distinct browser assets respectively for 0.7.1, 0.8.0 and 0.9.0; reject missing core UI, wrong demo bytes and unsuitable local dependency feeds. The launcher matrix tries both shipped scripts, default/mock/remote/unknown and no optional audio model; it substitutes a local stand-in app and, only in the wrapper test copy, a stand-in browser opener. It checks that an exact synthetic key reaches only the opted-in app environment, not app arguments, the opened URL, the opener process environment or script output. This does not attest to third-party providers, real model quality, arbitrary OS-level credential secrecy or browser-install security.

The two `examples/assistant-demo/` files are authored synthetic fixtures. From a source checkout, contributors with Pillow, DejaVu Sans and FFmpeg/flite can regenerate them using `python3 -B tools/make-assistant-demo.py /new/empty/fixture-directory` and compare SHA-256. End users need none of these development dependencies. The PNG intentionally leaves the owner and release date unspecified; the WAV speaks the reference text in the workflow guide. Mock text/image/audio responses are demonstrations, not semantic correctness checks.

See [0.9.0 work and package steps](../docs/CORE-WORKFLOWS.zh-CN.md) for the extracted-artifact checks. In reporting, keep four things separate: mocked provider responses, captured synthetic protocol requests, actual Linux loopback application tests, and external provider or physical device tests.

## 0.9.2 native draft handoff (Linux candidate)

Keep packager asset/HTML tests, actual extracted-app **disabled** checks, synthetic storage/dispatch tests and real graphical Mousepad acceptance separate. The last category is **not** established by mock, loopback or headless Chromium. Use [the scoped synthetic and real-GUI acceptance guide](../docs/NATIVE-DRAFT.zh-CN.md). No provider calls or real user notes are necessary.

## 0.9.3 optional offline OCR (Linux candidate)

The distribution checks the status route on the extracted app, with and without its session, from disposable loopback-only launches. A machine may correctly report unavailable: do not bypass system ownership checks to get a green test. No image is submitted by this packaging check. Distinguish (1) status, (2) mock/UI control flow, (3) actual standalone OCR on a known synthetic image and (4) extracting text through the exact packaged program on a host it trusts. Only the last proves end-to-end delivery on that host. See the [local English OCR exercise](../docs/LOCAL-OCR.zh-CN.md).

## 0.9.4 optional local dictation and first-run model check (Linux candidate)

The distribution keeps exactly the same 24 web asset names as 0.9.3 and requires a new independent digest manifest for the changed bytes. Runtime smoke checks the final response headers: only the main workbench can request microphones, display capture, or on-device speech recognition for its own origin. Checking those headers does not open any device. A simulated recognizer exercises control flow only; on-device recognition quality requires a physical microphone, compatible browser and installed language pack. Preparing the synthetic provider sample is not authentication. Only a separately confirmed remote submission can reach its configured service and may consume quota. No real provider call forms part of the package checks. For the 0.9.4 local OCR status, any nonempty unique subset of separately verified `eng`, `chi_sim`, and `chi_tra` may be available; unavailable must report an empty list. The 0.9.3 gate remains English-only. The fixed-model Chinese synthetic engine data is not part of the archive; see the [OCR scope and counterexamples](../docs/LOCAL-OCR.zh-CN.md). See [first-use scenarios and manual acceptance](../docs/DICTATION-AND-MODEL-CHECK.zh-CN.md).

## 0.9.6 package additions

The previous 25 web names remain, with exactly two new local helpers: `vision-mask.mjs` and `quote-locator.mjs`. The mask editor's optional dynamic import and the answer panel's quote import must both point to the packaged helpers. The packager checks both imports and the answer-quote panel, then executes both pure helper suites and the DOCX line-range tests against the re-extracted JavaScript bytes in Node. Report pixel/Unicode assertions separately from the browser preview/OCR/provider-byte agreement, actual desktop reading, and real online inference. DOCX route tests still exercise the hash-pinned fictional four-paragraph document in the actual loopback service. Line-selector pure tests are not evidence of a full keyboard handoff or TXT download. [Mask and quote guide](../docs/IMAGE-MASK-AND-QUOTES.zh-CN.md).

## 0.9.7 release gates

Require all 27 frozen legacy asset names plus `core-checklist.mjs` and `core-checklist-state.mjs`, one linked checklist panel, a local mounted module and its state import. In the re-extracted JS runner keep the 11 pixel, 5 coordinate, 21 quote and 8 document-range tests separate from the 15 checklist state tests. A checklist tick attests only to page state. Do not claim Office rendering, real reminders, persistence or remote inference. See the [PPTX / checklist workflow](../docs/PRESENTATION-AND-CHECKLIST.zh-CN.md).

The shipped weekly-deck fixture is deterministic, authored XML with 15 internal-only parts and no thumbnail, printer settings, author metadata or template assets. Regenerate it into a new path using `python3 -B tools/make-presentation-demo.py /new/temp-output.pptx`. The independently generated stock python-pptx input is an optional local-only interoperability fixture and must not be redistributed.

## 0.9.8 provider protocols

Pin the 29 previous web names plus `provider-route.mjs`. Check protocol and full destination locally; use only synthetic values and do not contact a model. Run `python3 -B launcher/tests/test_core_provider_launch.py` to exercise both launchers against disposable stand-in processes; the opener and app argv must never contain the test token. An unknown or explicitly empty protocol disables remote mode. Send no request for status inspection; an agreed API shape is not proof of a real provider or retention guarantee. [Protocol guide](../docs/PROVIDER-PROTOCOLS.zh-CN.md).


## 0.9.9 交班摘录和 Linux 启动器

运行 `node --test tests/note-excerpts.test.mjs` 验证 UTF-8、保留顺序、格式/容量和路由。打包器会重新解包并针对交付字节重跑这个测试，另核对[交班练习](../docs/NOTES-HANDOFF.zh-CN.md)与源文件相同。用 `python3 -B launcher/tests/test_launcher.py` 验证分段就绪行、无换行、超长及错误地址。启动器只在完整、有效的回环地址到达后向用户显示；超时并不会放行半行。

## 发布工程维护（0.9.10 起）

[精确版本与依赖门禁](../docs/RELEASE-ENGINEERING.zh-CN.md)。本地门禁拒绝未知版本、错的独立 pin、缺失/多余/字节不符文件以及省略历史指南；未授权线上模型与业务数据不属于构建输入。

## 清单备份与恢复（0.9.10）

- `node --test tests/checklist-snapshot.test.mjs`：检查精确 UTF-8/勾选/次序/重复项备份、确定格式、上限和陈旧确认；打包器重解实际网页模块后再执行。
- `SKYPILOT_CHROMIUM=/path/to/chromium python3 -B tests/checklist_resume_browser.py /path/to/SkyPilot.LinuxDesk`：使用合成清单验证实际编译服务 UI；备份不联网、不自动恢复、不执行事项。
- `python3 -B dist-tools/tests/test_source_bundle.py`：精确源码 ZIP 内容和可重建性；测试拒绝错 pin、改动/缺失/非普通文件以及覆盖已有备份。

- `node --test web/tests/task-palette.test.mjs web/tests/task-palette-discovery.test.mjs web/tests/palette-personal-navigation.test.mjs`：12 个固定快捷面板、旧别名、歧义/操作不直接执行；作为重解 UI 资产的门禁。
- `python3 -B web/tests/palette-personal-navigation.py`（按脚本内测试环境变量设置）：真实 Chromium 导航、短窗口滚动和仅导航行为。

- `tests/draft_lifecycle.py`、`tests/status_refresh_guard.py`（脚本 `--exe`、`--tests`、`--browser` 参数）验证实际 Chromium 中 AI 回复/引用保留、授权作废和状态失败恢复，使用虚构本机模拟，未调用线上模型。

## 0.9.11 交班 TXT 下载

- `node --test tests/handover-download.test.mjs`：精确 UTF-8、空白/Unicode/编号、无追加信息、无过时核对、重读等 4 项；在重解的实际包字节再次测试。
- `tests/handover_txt_browser.py`：真实本机 Chromium 下载并重开合成交班稿，AI 草稿/摘录篮不覆盖、取消/停止撤销待确认下载。

- `tests/guided-focus.py`（使用 SKYPILOT_TEST_HELPERS、SKYPILOT_TEST_BIN、SKYPILOT_CHROMIUM）：五种窄屏/桌面视口下的 25 条真实浏览器焦点可见性和无自动执行回归。

跨标签配置/朗读回归仍核对完整 POST 字段，现包含 0.9.8 起的显式默认 `protocol: chat-completions`，只修正测试期望，不改变应用约定。


## 0.9.12 摘录到清单、配对核验

- `node --test tests/checklist-excerpt-handoff.test.mjs`：手工选择原话、严格单行输入、次序重复/不截断、容量不够拒绝及不自动修改清单（重解包也重跑）。
- `tests/excerpt_to_checklist_browser.py`：真实本机 Chromium 新流程、重复、未提交输入与恢复阻塞、无外部调用。
- `python3 -B dist-tools/tests/test_verify_release_pair.py`：12 项仅合成归档的静态验证成功/拒绝测试。实际配对命令见[发布门禁](../docs/RELEASE-ENGINEERING.zh-CN.md)；不运行实际二进制。

- `tests/media-keyboard-recovery.py`：在本机合成 WAV/PNG 验证焦点延迟恢复、不抢用户焦点、同配置保留已完成建议与授权作废、真实配置变化清除；不打开实体麦克风，不调用线上模型。

- `node --test tests/ai-draft-backup.test.mjs`：5 项备份格式、精确 UTF-8 与严格范围测试（重解后再跑）；`tests/ai_draft_backup_browser.py --exe ... --tests ... --browser ...`：实际浏览器核对下载、恢复、已存在草稿/回复保护、陈旧确认作废和停止等 23 项合成流程。

## 0.9.13 构建前置诊断

`python3 -B dist-tools/tests/test_build_preflight.py` 验证无 SDK/feed/Node/readelf、错版本、错误的隔离条件/回环不可用、空间不足与实际构建前失败均不会开始构建；合成元数据，不下载依赖。实际 `linux_dist.py preflight` 验证已存在精确输入，单独报告 PREREQUISITES_ONLY。见[构建输入说明](../docs/BUILD-INPUTS.zh-CN.md)。

- `node --test tests/local-file-label.test.mjs`：8 项真实 Unicode 文件名边界和可读性测试（重新解包后的实际 JS 同样验证）；`tests/file_label_browser.py` 和 `tests/ai_draft_user_visible.py`：完整选择、核对、恢复和窄屏真实页面的虚构长文件名。
- `tests/ai_draft_cross_tab_stop.py`：两标签中未完成的本机备份读取与全局 Stop，不串内容。

## 0.9.14 项目主页与交付件一致性

README 与 CONTRIBUTING、明确旧版实测来源的三张合成截图均由发行门禁按精确源码字节/摘要打包并重解校验；GitHub 两个反馈模板只在源码，不进入运行包。静态配对工具再次检查这些资源、相对文档链接和版本。截图不是本版新运行验收或外部模型测试。
