import { test } from 'node:test';
import assert from 'node:assert/strict';
import { LIMITS, indexFiles, filterFiles, rasterMime, decodeText } from '../web/local-files.mjs';
const date = (day) => +new Date(2026,11,day,12);
const file = (path, day = 21, data = {}) => ({
  name: path.split('/').at(-1), webkitRelativePath:path, lastModified:date(day), size:22, ...data
});
test('metadata, full relative path, Unicode folding, exact day and kind; no content read', () => {
  const {records, skipped} = indexFiles([
    file('练习/位置甲/Ａ1.TXT'), file('练习/位置乙/Ａ1.TXT',22), file('练习/甲.jpeg'),
    file('练习/表.xlsx'), file('练习/../../避开.txt'), file('练习/伪\u202egnp.txt'),
    file('练习/不同路径.txt', 22, {name:'不同名称.txt'})
  ], true);
  assert.equal(skipped, 3);
  assert.deepEqual(filterFiles(records,{query:'位置甲/A1.txt'}).map(r=>r.path), ['练习/位置甲/Ａ1.TXT']);
  assert.deepEqual(filterFiles(records,{kind:'text',from:'2026-12-22',to:'2026-12-22'}).map(r=>r.path), ['练习/位置乙/Ａ1.TXT']);
  assert.equal(filterFiles(records,{kind:'image'}).length, 1);
  assert.equal(filterFiles(records,{kind:'other'}).length, 1);
  assert.equal(indexFiles([file('A/B.txt')],false).records[0].path,'B.txt');
});
test('reject oversized selection before opening or iterating an entry', () => {
  assert.throws(()=>indexFiles({length:LIMITS.items+1,[Symbol.iterator](){ throw new Error('must not iterate'); }}, true),RangeError);
});
test('UTF-8 plain decoding handles split boundary without replacement and rejects invalid/control bytes', () => {
  const encode = s => new TextEncoder().encode(s);
  const b = encode('a中');
  assert.equal(decodeText(b.slice(0,2),true), 'a');
  assert.throws(()=>decodeText(b.slice(0,2),false),TypeError);
  assert.throws(()=>decodeText(Uint8Array.from([0]),true),TypeError);
  assert.equal(decodeText(encode('<script>unsafe</script>'),false),'<script>unsafe</script>');
});
test('raster parser requires signature, matching type, bounded dimensions and no APNG', () => {
  const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLttAAAAABJRU5ErkJggg==','base64');
  assert.equal(rasterMime(png,'png'),'image/png');
  assert.equal(rasterMime(png,'jpg'),'');
  const tall=Buffer.from(png); tall.writeUInt32BE(LIMITS.side+1,20);
  assert.equal(rasterMime(tall,'png'),'');
  const apng=Buffer.from(png); apng.write('acTL',37);
  assert.equal(rasterMime(apng,'png'),'');
  assert.equal(rasterMime(Buffer.concat([png,Buffer.from([1])]),'png'),'');
  assert.equal(rasterMime(Buffer.from('<svg onload=alert(1)>'),'png'),'');
});
