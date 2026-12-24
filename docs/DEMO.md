# After a meeting / 会后整理下载文件夹

**Result:** one clean TXT with two action items, without touching the originals. This walkthrough uses three invented files. It does not require an account, a model or your real Downloads folder.

**演示素材：** [meeting-notes.txt](../examples/personal-desk-demo/meeting-notes.txt)、[meeting-notes-copy.txt](../examples/personal-desk-demo/meeting-notes-copy.txt)、[cover-ideas.txt](../examples/personal-desk-demo/cover-ideas.txt)。前两份内容相同但文件名不同；第三份用来验证筛选。素材在**本版源码包和本版 Linux 候选运行包**的 `examples/personal-desk-demo/`，不在旧版 0.7.1 运行包里。也可以分别打开上述链接并下载原始文件。

1. **Select just the demo files / 只选这三份。** Start the Linux runtime using the [quick start](../README.md#try-the-personal-assistant--第一次使用). Open **查找本机文件 → 选择文件** and choose all three. You don't need to select any folder outside the demo.
2. **Find the meeting notes / 找笔记。** In **文件名、路径或扩展名**, type `meeting`. Two names match out of three. This filter matches file metadata, not body text.
3. **Check which copies are identical / 查副本。** Click **检查完全重复**. It checks the **entire selected set of three**, not just the filtered list. Expect one confirmed group containing both meeting-note filenames. It reports that group; it does not delete a file or choose a copy for you.
4. **Clean a note / 整理待办。** In the file results, click `meeting-notes.txt` to preview. With the text inputs empty, click **送到文本工具（原文 A）**. Choose **整理空白并去重**, then click **处理文本**. The blank line and the repeated task disappear; the result is:

   ```text
   整理会议记录
   核对附件
   ```

5. **Save the copy / 导出副本。** Click **下载 TXT 副本…**, review, then **确认下载 TXT**. Check your browser's downloads (suggested name: `skypilot-text-result.txt`). Reopen either source note: the initial spaces, blank line and repeated task are still there. Press **Ctrl+C** in the terminal when finished.

**没有三份素材？这是一条不同的单文件练习。** 在「入门指南」下载 `SkyPilot-练习便笺.txt`。它有三行：「整理会议记录」「核对附件」「整理会议记录」，末尾有换行，没有行首空格或空白行。只选择这份便笺，预览并送到「原文 A」，选「去掉完全重复的行」→「处理文本」；应得到上方两行，再按第 5 步导出。保留的原便笺仍是原来的三行。这个练习不检查文件副本或三文件筛选，不能用三文件演示的统计验收。

**0.8.0 的 AI 交班演示**另见 [AI 工作助手](AI-ASSISTANT.zh-CN.md)。上面的清理是按规则处理文本，不是大模型调用。

**Verified on the released 0.7.1 binary (three-file walkthrough only):** Linux VM, headless Chromium 140.0.7339.16, these three samples. Three chosen → two matching → one byte-identical pair; one 31-byte UTF-8 TXT downloaded with the two lines above. All three inputs matched their original bytes afterward. No external requests or page errors were observed during the demo. This did not test a native desktop file chooser.
