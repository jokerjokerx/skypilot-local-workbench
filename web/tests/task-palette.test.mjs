import assert from 'node:assert/strict';
import { test } from 'node:test';
import {findPaletteTools as find} from '../task-palette.mjs';

test('all six exact shortcuts route to the intended bounded tools', () => {
  const examples = [['查找照片','local-files'],['清理文本','local-text'],['打开应用','desktop-apps'],
    ['查看窗口','window-preview'],['核对库存','stock-workbench'],['比对两表','stock-compare']];
  for (const [name,id] of examples) assert.equal(find(name).exact?.target,id);
});
test('empty/prefix gives menu options, but no implicit selection', () => {
  assert.equal(find('').options.length,12);
  assert.equal(find('').exact,null);
  assert.deepEqual(find('查找').options.map(x=>x.target),['local-files']);
  assert.equal(find('查找').exact,null);
  assert.deepEqual(find('比').options.map(x=>x.target),['local-text','stock-compare']);
  assert.equal(find('比').exact,null);
});
test('unknown, negated, multi-task and hidden-format inputs do not resolve', () => {
  for (const text of ['删除文件','不打开应用','别查找照片','查看窗口后查找文件','核对库存；清理文本',
    '清理文本之后再复制','查看窗口\u200b','查找 文件','find a file','比对两表\n打开应用','x'.repeat(81)]) {
    assert.deepEqual(find(text),{options:[],exact:null},text);
  }
});
test('normalizes width and harmless spaces/case; does not remove internal terms', () => {
  assert.equal(find('  Ｆｉｌｅｓ　').exact?.target,'local-files');
  assert.equal(find('LOOK UP FILES').exact,null);
});
