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
- `python3 web/tests/task-palette-browser.py http://127.0.0.1:端口 /绝对路径/chromium` 验证六条快捷导航、键盘（含输入法）、焦点及 Esc，不会自动调用工具。请使用本次本机测试实例。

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

