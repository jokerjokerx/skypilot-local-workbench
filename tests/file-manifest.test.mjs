import assert from 'node:assert/strict';
import test from 'node:test';
import {fileManifestRows} from '../web/local-files.mjs';
const record=(path,bytes=0)=>({
  path, file:{size:bytes, get name(){throw Error('unneeded');}, get text(){throw Error('read');}, get slice(){throw Error('read');}}
});
test('one row per ordered match without names from unselected paths or File payloads', ()=>{
  const rows=fileManifestRows([record('合成/细节/"a,b".txt',42),record('同名'),record('同名',1)]);
  assert.deepEqual(rows,[{path:'合成/细节/"a,b".txt',bytes:42},{path:'同名',bytes:0},{path:'同名',bytes:1}]);
  assert.deepEqual(JSON.parse(JSON.stringify(rows)),rows);
});
test('absolute/ambiguous paths, invalid bytes, count and name-budget rejected as a whole',()=>{
  for (const path of ['/private/name','C:/private/name','../name','a//b','a/b/','a\\b','a\u202Etxt','']) {
    assert.throws(()=>fileManifestRows([record('ok'),record(path)]),RangeError);
  }
  for (const size of [-1,NaN,2.1,2**53]) assert.throws(()=>fileManifestRows([record('x',size)]),RangeError);
  assert.throws(()=>fileManifestRows([]),RangeError);
  assert.equal(fileManifestRows(Array(5000).fill(record('x'))).length,5000);
  assert.throws(()=>fileManifestRows(Array(5001).fill(record('x'))),RangeError);
  assert.equal(fileManifestRows(Array(128).fill(record('a'.repeat(2048)))).length,128);
  assert.throws(()=>fileManifestRows([...Array(128).fill(record('a'.repeat(2048))),record('b')]),RangeError);
});
