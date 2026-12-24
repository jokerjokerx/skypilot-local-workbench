import test from 'node:test';
import assert from 'node:assert/strict';
import {routeGoal} from '../web/core-guided.mjs';
const rows=[
  ['这张图上写了啥',['vision']],['把我刚说的那段话记下来',['voice']],
  ['帮我看两版稿子哪里不一样',['compare']],['找到重复附件，不要删除',['duplicates']],
  ['查找文件夹，不删除任何文件',['files']],['截图里的文字是啥',['vision']],
  ['从截图梳理待办',['vision','draft']],['把会议录音整理成纪要',['voice','draft']],
  ['整理重复附件并列交接清单',['duplicates','manifest']],
  ['文件夹里两份草稿逐行比较',['files','compare']],['视频封面裁剪',['cover']],
  ['这条视频的时长和显示尺寸',['video']],['排版我的 JSON',['text']],['查找文件',['files']],
  ['怎么用',['guide']],['COMPARE DRAFTS',['compare']],['ＳＣＲＥＥＮＳＨＯＴ summary',['vision','draft']],
  ['check duplicate files',['duplicates']],['voice transcription + summary',['voice','draft']],
  ['文件夹里有重复附件，还想看视频时长',['duplicates','video']],
  ['打开今天的事项',['checklist']],['整理今日待办清单',['draft','checklist']],['从语音整理今天的事项',['voice','draft','checklist']],
  ['读取 PPTX 演示稿',['document']],['从 PowerPoint 演示文档总结待办',['document','draft']],['读取 pptx 文件并整理成纪要',['document','draft']],
  ['读取 DOCX 文档',['document']], ['从 Word 文档总结待办',['document','draft']],
  ['读取 docx 文件并整理成纪要',['document','draft']], ['summarize docx',['document','draft']],
  ['从截图与 DOCX 梳理待办',['vision','document','draft']],
];
for(const [s,ids] of rows)test(s,()=>assert.deepEqual(routeGoal(s),{kind:'matched',steps:ids}));
for(const s of [undefined,1,'','     ','a'.repeat(241)])test('invalid '+String(s).slice(0,12),()=>assert.deepEqual(routeGoal(s),{kind:'invalid',steps:[]}));
for(const s of ['立即删除所有重复附件','写好并自动发送邮件','执行脚本处理照片','不要删除甲，删除其他重复附件','找到重复附件，不要删除；运行命令','Pay now','读取 DOCX 并发送邮件','读取 DOCX 然后执行脚本'])test(s,()=>assert.deepEqual(routeGoal(s),{kind:'unsupported',steps:[]}));
for(const s of ['__proto__','<i>喂</i>', 'https://example.invalid/unknown'])test(s,()=>assert.deepEqual(routeGoal(s),{kind:'unknown',steps:[]}));
