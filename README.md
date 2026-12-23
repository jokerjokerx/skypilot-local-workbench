# SkyPilot Local Workbench · 个人工作助手

**Turn a messy Downloads folder into a clean meeting note.** Pick a few files, find the byte-for-byte copies, and turn your rough notes into a short checklist. This Linux personal work assistant opens in a local browser. No account or model API key.

**开完会，下载文件夹里有好几份笔记，哪份重复？** 选中这批文件，找出内容完全一样的副本，再把笔记里的重复待办整理成一份新 TXT。你决定读哪份、导出什么；原文件不改、不删。界面是中文。

[Download Linux x86-64 Beta / 下载运行包](https://github.com/jokerjokerx/skypilot-local-workbench/releases/tag/v0.7.1-beta) · [Try the meeting-note demo / 跟做个人办公演示](docs/DEMO.md) · [实测范围](docs/BETA-VERIFICATION.md) · [中文手册](docs/linux-runtime-guide.zh-CN.md)

## Try the personal assistant / 第一次使用

On glibc Linux x86-64 with a local browser, download the Beta runtime archive (not the GitHub source ZIP). In the download directory, run as your normal user:

```sh
printf '%s  %s\n' 0a5dfbb243d92a97091171f4388d894c52098ade2a91c7b2a3a79ab88e0213aa SkyPilot-Linux-x64-v0.7.1.tar.gz | sha256sum -c - &&
tar -xzf SkyPilot-Linux-x64-v0.7.1.tar.gz &&
cd SkyPilot-Linux-x64 &&
./run-skypilot --open
```

无需安装 .NET 或使用 sudo。如果浏览器没有自动打开，在本机浏览器打开终端打印的回环地址；结束时在同一终端按 **Ctrl+C**。

**Try it with no personal data:** Follow the [three-file demo](docs/DEMO.md). Filter three synthetic files down to two meeting notes. Confirm they are identical, preview just one, and save a clean copy with two tasks: `整理会议记录` and `核对附件`. The two originals stay intact.

**不用真实资料就能试：** [三份演示文件](examples/personal-desk-demo/) → 搜 `meeting` → 检查完全重复 → 预览笔记 → 送到文本工具 → 整理空白并去重 → 确认下载新 TXT。若只下载了运行包，打开「入门指南」即可取到合成便笺；双份文件演示样本另附在此仓库。

## See it in action / 实际界面

These Chromium screenshots use a **separate five-file synthetic example**, not the three-file walkthrough above. 以下是另一组五份合成文件的实测画面，与上面的三文件跟做演示不同。

![Duplicate review finds two identical 47-byte copies of a presentation outline in different folders.](docs/media/personal-assistant/01-find-duplicate-attachments.png)

*同一份提纲放在两个目录：检查后报告一组相同文件，不自动删除。*

![Five lines of meeting notes become four after removing the repeated line about preparing the meeting outline.](docs/media/personal-assistant/02-tidy-meeting-notes.png)

*会议笔记由五行变四行：只去掉重复的「准备会议提纲」，保留原顺序。*

## More ways to use it / 平时还能做什么

- **Find and hand off files / 筛选文件、列交接清单：** Select a folder or files, filter by name/type/date/size and review a JSON manifest before downloading. It lists names or relative paths and sizes, not the files themselves. Duplicate checking never deletes anything.
- **Revise a script / 对比两版口播稿：** Preview two small UTF-8 drafts and send each to a separate text box to compare lines. Clean or deduplicate repeated lines, or format JSON. A CSV/TSV preview is read-only; deleting repeated text lines is not CSV record deduplication.
- **Make a cover / 裁剪封面：** Choose a JPEG or PNG, preview the crop and download a new PNG. For supported small clips, inspect browser-reported duration and dimensions without playback.
- **Optional: check inventory / 可选库存核对：** Compare supported inventory XLSX sheets by warehouse, item and unit. This purpose-built view is not a general Excel editor.

This is a **selection-driven local workbench**, not a system-wide automation agent. It does not take over other apps. Real desktop window-picker and app-launch UX have not been validated on a physical desktop. This release is not for Windows, ARM or musl.

## Development


The release uses .NET SDK 10.0.405, .NET runtime 10.0.16, and a loopback service. See the [runtime guide](docs/linux-runtime-guide.zh-CN.md#开发与复验) for source build prerequisites and offline packaging, and [test instructions](tests/README.md) for isolated synthetic checks. The public source snapshot uses a new README; the exact README bundled with the tested runtime is preserved in `docs/linux-runtime-guide.zh-CN.md`. To use that exact README when rebuilding a copy, replace the root README with this guide **in the build copy only**. Builds based on changed documentation may legitimately have a different archive hash.

The synthetic workbook is not customer data. Third-party licenses and notices are listed in [THIRD-PARTY.md](THIRD-PARTY.md).
