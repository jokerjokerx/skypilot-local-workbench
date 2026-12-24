# SkyPilot Local Workbench

**Finish your handoff today. Pick up tomorrow with the notes you chose.**

A Chinese-language Linux personal work assistant for selected notes, documents, screenshots and daily tasks. Its local tools work without an account or model. Use an optional provider with your own API key only when you choose to send reviewed content.

**把几份笔记变成交班稿，把今天的事项带到明天。** 只处理你选中的内容，原件不改、不删，无需让 AI 代替你操控整个电脑。

> This is the **0.9.14 Beta source**. Check [Releases](https://github.com/jokerjokerx/skypilot-local-workbench/releases) for the actual availability of versioned downloads and checksums. [v0.7.1 Beta](https://github.com/jokerjokerx/skypilot-local-workbench/releases/tag/v0.7.1-beta) is an earlier release. The 0.9.14 iteration prepares the project page and versioned release packaging; its screenshots below are individually attributed to the earlier real runs.

## A small personal workday

1. **Start with a goal.** Use the goal list or Ctrl+K to find an existing tool. Panel navigation is not automatic execution.
2. **Review the passages that matter.** Select one note/document at a time. Keep a few excerpts, review the exact combined text, and download a new TXT directly. If a line is already a task, select it, explicitly fill the checklist input, then separately preview and confirm adding it. No model is required.
3. **Pick it up again tomorrow.** Save a reviewed checklist JSON yourself; the next day select the file, inspect its actual content, and confirm restoration. A separate manual main AI-draft backup can preserve the task/source text for later, without saving configuration or response history.

![Two fictional note excerpts and the actual confirmed handoff options in the earlier 0.9.12 candidate.](docs/media/personal-work/03-reviewed-excerpts-v0.9.12.png)

*Earlier exact 0.9.12 synthetic browser screenshot: direct handoff TXT and literal selection into checklist. The workflow remains in this candidate; this image is deliberately attributed to the prior version, not a capture of the current 0.9.14 candidate.*

### What's improved in 0.9.13: know which backup you're opening

Two long filenames with a common prefix can be confusing in a narrow window. The shared local label now preserves a readable head and tail with a visible shortening mark where possible, without cutting Unicode grapheme boundaries. Always verify the actual selected contents: a shortened label, identical basename, or recognizable suffix is not proof of identity or authenticity.

![0.9.13 actual narrow preview for the fictional long-name OLD backup.](docs/media/personal-work/04-old-filename.png)
![0.9.13 actual narrow preview for the fictional long-name NEW backup.](docs/media/personal-work/04-new-filename.png)

*Actual 0.9.13 local Chromium narrow-window capture: two invented JSON filenames share a long beginning but end differently. The reviewed task contents match the two manually chosen files; the existing list is not replaced during review. No horizontal overflow or external requests occurred in this run.*

## Try the personal assistant / 第一次使用

Look for the **0.9.14 Beta Linux runtime** and its checksums on the [Releases page](https://github.com/jokerjokerx/skypilot-local-workbench/releases). The earlier v0.7.1 Beta has a smaller offline feature set.

If you have the exact 0.9.14 runtime and its independent, runtime-only SHA256SUMS-Linux.txt (one entry for this specific TAR), use a fresh directory on compatible glibc Linux x86-64:

```sh
sha256sum -c SHA256SUMS-Linux.txt &&
tar -xzf SkyPilot-Linux-x64-v0.9.14.tar.gz &&
cd SkyPilot-Linux-x64 &&
sha256sum --quiet -c SHA256SUMS.txt &&
./run-skypilot --open
```

The runtime includes pinned .NET components; the host still needs compatible glibc, ICU and OpenSSL and a suitable local browser. If there is no graphics session, open the printed loopback address on that same local machine when a browser is available. End the service using Ctrl+C. To try illustrative mock results, use `SKYPILOT_AI_MODE=mock ./run-skypilot --open`; no account or API purchase needed.

For online use, explicitly configure a compatible provider's HTTPS base URL, protocol, model ID(s) and own Key. The mock is not real provider inference. Before any remote submission, review content and actual recipient. A temporary provider-mode refresh failure conservatively clears an unsaved prior suggestion; clearing the AI draft also clears its suggestion, source-locator and follow-up. Do not treat an on-screen suggestion as persistent storage.

## Other tools & limits

Selected-file filtering and exact duplicate detection; text comparison; local DOCX/PPTX/TXT/Markdown review; single image/screenshot masking and optional OCR/AI; short audio and conditional on-device dictation/read-aloud; exact quotation lookup; fixed editor handoff where supported.

The separate window-view tool can preview an explicitly selected window locally in the current page until stopped; the AI vision workflow uses one still image/frame. No background capture, continuous screen feed to a model, automated messaging, arbitrary OS input, desktop takeover or background sync. The checked status is the user's mark, not proof of completed work. JSON backups are plaintext and may include private values you typed. Optional system/voice/OCR capabilities are conditional. Not a verified Skydive equivalent or affiliated product; no real provider/physical desktop/all-platform claims from local-only tests.

## Development

- [Select notes](docs/NOTES-HANDOFF.zh-CN.md) · [TXT handoff](docs/HANDOVER-TXT.zh-CN.md) · [Excerpt to checklist](docs/EXCERPT-TO-CHECKLIST.zh-CN.md) · [Checklist resume](docs/CHECKLIST-RESUME.zh-CN.md) · [AI draft resume](docs/AI-DRAFT-RESUME.zh-CN.md)
- [Prerequisites and actual offline build preflight](docs/BUILD-INPUTS.zh-CN.md) · [Build and usage](docs/CORE-WORKFLOWS.zh-CN.md#从源码构建) · [Provider protocols](docs/PROVIDER-PROTOCOLS.zh-CN.md)
- [Release engineering](docs/RELEASE-ENGINEERING.zh-CN.md) · Tests (source tree: tests/README.md) · [Contribution process](CONTRIBUTING.md) · [Third-party notices](THIRD-PARTY.md)

The new preflight checks local SDK, pinned packages, tools, isolation and storage prerequisites before constructing a release. Passing it is not a built application, browser verification, or provider test. Build and run the real regression/acceptance checks separately.

The owner has not selected SkyPilot's overall license. Existing third-party notices remain separate. Do not interpret those notices as granting rights to the entire project. No OSS license badge is used.

---
The versioned tested archives retain their build-day candidate documentation. This GitHub landing page updates release-status wording only; application code and included synthetic assets are unchanged.
