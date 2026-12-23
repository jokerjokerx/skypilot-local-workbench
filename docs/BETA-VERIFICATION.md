# v0.7.1 Beta: verified Linux scope

**Artifact:** `SkyPilot-Linux-x64-v0.7.1.tar.gz` (50,010,728 bytes); SHA-256: `0a5dfbb243d92a97091171f4388d894c52098ade2a91c7b2a3a79ab88e0213aa`.

| Check | Recorded result |
| --- | --- |
| JavaScript | 117 Node tests passed. |
| Extracted Linux executable | 254 HTTP checks, 9 lifecycle checks and 11 folder-workbook checks passed using synthetic data. |
| Inventory comparison | Chromium 140: among 63 distinct comparison keys, 32 unchanged and 31 needing attention (27 changed, one added, one removed, two for review). The difference view showed 30 then one, without losing entries. A delayed response did not revive a stopped session. |
| File handoff | Selected 65 synthetic files, filtered to 55 and verified the exported list. The manifest includes names/relative paths and byte counts, not content. |
| Delimited text | Verified the warning on CSV/TSV text transfer and demonstrated why deleting repeated physical lines can break a quoted multiline record. |

These are Linux VM and headless Chromium results, not certification of every distribution, browser or physical desktop. Archive integrity is not a digital signature. Native system window-picker interaction, desktop wide actions, live Windows testing and arbitrary application control are not claimed here. Windows is not part of this Linux release.

中文：本版在 Linux 虚拟机上运行了真实解包程序、回环 HTTP 和 Chromium 流程，只用合成文件。没有把浏览器模拟结果算作物理桌面验收。
