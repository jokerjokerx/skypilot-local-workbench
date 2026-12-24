import { test } from 'node:test';
import assert from 'node:assert/strict';
import {findPaletteTools as find} from '../task-palette.mjs';

const samples = [
  [' JSON 排版 ', 'local-text', '排版 JSON'],
  ['格式化ＪＳＯＮ', 'local-text', '排版 JSON'],
  ['逐行比较','local-text','逐行比较'],
  ['容量概览','local-files','容量概览'],
  ['找大文件','local-files','大文件优先'],
  ['Markdown 标题','local-files','标题'],
  ['图片构图','local-files','构图估算'],
  ['CSV 预览','local-files','只读'],
];
test('new feature names each resolve to one bounded panel and a manual next step', ()=>{
  for(const [query,target,hint] of samples) {
    const x=find(query);
    assert.equal(x.options.length,1,query);
    assert.equal(x.options[0],x.exact);
    assert.equal(x.exact.target,target);
    assert.ok(x.exact.hint.includes(hint),query);
  }
});
test('alias suggestions require explicit selection except an exact match; all original six tools survive',()=>{
  assert.equal(find('').options.length,12);
  for(const q of ['JSON 排','逐行比','markdown 标','查找大文','图片构']) {
    const x=find(q);assert.equal(x.options.length,1);assert.equal(x.exact,null);
  }
  assert.equal(find('图片').exact.label,'查找文件');
  assert.equal(find('text').exact.label,'处理文本');
  assert.equal(find('比').options.length,2);
  assert.ok(find('找').options.map(x=>x.target).length===new Set(find('找').options.map(x=>x.target)).size);
});
test('no file path, compound command, script, negation, output text or invisible match',()=>{
  for(const q of ['自动执行JSON','JSON 排版并复制','不要找大文件','markdown ./note.md','裁剪并覆盖','选择整个桌面','图片构图\u200b','磁盘全盘扫描','CSV\n预览','扫我的文件','foo.csv','x'.repeat(81)]) {
    assert.deepEqual(find(q),{options:[],exact:null},q);
  }
});
