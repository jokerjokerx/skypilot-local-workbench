import assert from 'node:assert/strict';
import { test } from 'node:test';
import { DUPLICATE_LIMITS, planDuplicateRead, findExactDuplicates } from '../web/local-files.mjs';
const record = (path,size) => ({ path, file:{path,size} });
const read = bytes => bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength);
test('plan excludes singleton sizes, oversized and ambiguous paths without reading', () => {
  const result=planDuplicateRead([
    record('A/猫.png',2),record('B/猫.png',2),record('A/松.png',3),record('B/皮.png',DUPLICATE_LIMITS.file+1),
    record('A/皮.png',DUPLICATE_LIMITS.file+1),record('B/歧义.txt',9),record('B/歧义.txt',10),
    record('A/可靠.txt',9)
  ]);
  assert.deepEqual(result.candidates.map(x=>x.path),['A/猫.png','B/猫.png']);
  assert.equal(result.bytes,4);
  assert.equal(result.onlySize,2);
  assert.equal(result.large,2);
  assert.equal(result.ambiguous,2);
  assert.equal(result.refused,false);
});
test('count and total budgets refuse before any read', async () => {
  const count=Array.from({length:201},(_,i)=>record(String(i),1));
  assert(planDuplicateRead(count).refused);
  const total=Array.from({length:7},(_,i)=>record(String(i),16*1024*1024));
  assert(planDuplicateRead(total).refused);
  assert(!planDuplicateRead(total.slice(0,6)).refused);
  for (const group of [count,total,[record('large',DUPLICATE_LIMITS.file+1)]]) {
    await assert.rejects(findExactDuplicates(group,new AbortController().signal,()=>assert.fail('unexpected read')),RangeError);
  }
});
test('digest collision never means equal, full length incl. last byte is checked', async () => {
  const cases=[record('root/A',5),record('root/B',5),record('root/C',5),record('root/D',5),record('root/E',5)];
  const samples={'root/A':[2,3,4,5,6],'root/B':[2,3,4,5,7],'root/C':[2,3,4,5,6],'root/D':[2,3,4,5]};
  const found=await findExactDuplicates(cases,new AbortController().signal,
    async f=>read(Uint8Array.from(samples[f.path])),async ()=>'synthetic digest');
  assert.deepEqual(found,{groups:[{size:5,paths:['root/A','root/C']}],readCount:3,failed:2});
});
test('stop between read and digest yields no partial groups and no further reads', async () => {
  const task=new AbortController(), paths=[];
  const promise=findExactDuplicates([record('A',1),record('B',1)],task.signal,
    async f=>{paths.push(f.path);return new ArrayBuffer(1);},async ()=>{
      task.abort(new Error('stopped')); return 'synthetic digest';
    });
  await assert.rejects(promise,/stopped/);
  assert.deepEqual(paths,['A']);
});
