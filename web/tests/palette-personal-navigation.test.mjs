import assert from 'node:assert/strict';
import {test} from 'node:test';
import {findPaletteTools as find} from '../task-palette.mjs';

test('daily entries are six unique first choices, followed by all six older tools',()=>{
 const opts=find('').options.map(x=>x.target), expected=['ai-assistant','core-checklist','core-document-wrap','core-vision-wrap','core-voice-wrap','model-settings','local-files','local-text','desktop-apps','window-preview','stock-workbench','stock-compare'];
 assert.deepEqual(opts,expected);assert.equal(new Set(opts).size,12);assert.equal(find('').exact,null);
});
test('explicit exact embedded panel shortcuts navigate only to their allowlisted panel',()=>{
 for (const [q,target] of [
 ['AI 工作助手','ai-assistant'],['ＡＩ 草稿','ai-assistant'],['今天的事项','core-checklist'],['恢复昨天的事项','core-checklist'],['备份今日事项','core-checklist'],
 ['读一份工作文档','core-document-wrap'],[' ＭＡＲＫＤＯＷＮ 笔记 ','core-document-wrap'],['摘录篮','core-document-wrap'],
 ['看一张图','core-vision-wrap'],['OCR','core-vision-wrap'],['记一段话','core-voice-wrap'],['语音转写','core-voice-wrap'],
 ['设置模型与 API Key','model-settings'],['模型设置','model-settings']]) {
  const found=find(q);assert.equal(found.options.length,1,q);assert.equal(found.options[0],found.exact);assert.equal(found.exact.target,target);
  assert.equal(found.exact.focus,undefined);assert.equal(found.exact.hint,undefined);
 }
 // Existing Markdown title jump remains available and distinct; a generic
 // prefix may suggest both but cannot make an implicit choice.
 assert.equal(find('Markdown 标题').exact.target,'local-files');
 const mixed=find('markdown ');assert.equal(mixed.exact.target,'local-files');
 for(const t of ['记一段','设','今天','ai 工作','识读截'])assert.equal(find(t).exact,null);
});
test('no command composition, negation, invisible query or action fallback added',()=>{
 for(const q of ['自动发邮件','不识读截图','读一份工作文档后删除原文件','查看窗口后打开应用',
  '打开 AI 工作助手并发送','/home/example.txt','识读截图\u200b','恢复昨天的事项并自动执行','备份今日事项并发给别人','设置模型并连接']) {
  assert.deepEqual(find(q),{options:[],exact:null},q);
 }
});
