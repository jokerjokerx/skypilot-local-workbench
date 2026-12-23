import { test } from 'node:test';
import assert from 'node:assert/strict';
import { indexFiles, indexFilesInSlices } from '../web/local-files.mjs';
const fixture = i => ({name:'样例'+i+'.txt',webkitRelativePath:'合成/第'+(i%7)+'区/样例'+i+'.txt',
  size:i%31,lastModified:1750000000000+(i%1999)*1000,
  slice(){throw Error('must not read content')},arrayBuffer(){throw Error('must not read content')}});
test('5,000 selected records: cooperative sort, full metadata, invalid-path exclusions agree with synchronous contract',async()=>{
  const src=Array.from({length:5000},(_,i)=>fixture(4999-i));
  src[23].webkitRelativePath='合成/../'+src[23].name;
  const sync=indexFiles(src,true);let turns=0;
  const async=await indexFilesInSlices(src,true,new AbortController().signal,()=>{},async()=>{turns++});
  assert.deepEqual(async,sync);assert.equal(async.skipped,1);assert.equal(async.records.length,4999);
  assert.ok(turns>=Math.ceil(5000/64),'bounded count per turn');
});
test('5,001 rejected without iteration/metadata or scheduling',async()=>{
  const src=new Proxy({length:5001},{get(target,key){assert.equal(key,'length');return target[key]}});
  await assert.rejects(indexFilesInSlices(src,true,new AbortController().signal,()=>{},()=>assert.fail()),RangeError);
});
test('cancellation between slices prevents further metadata reads and never returns a partial result',async()=>{
  const controller=new AbortController();let turns=0,visited=0;
  const src=Array.from({length:300},(_,i)=>{const f=fixture(i);const p=f.webkitRelativePath;Object.defineProperty(f,'webkitRelativePath',{get(){visited++;return p}});return f;});
  await assert.rejects(indexFilesInSlices(src,true,controller.signal,()=>{},async()=>{
    if(++turns===2) controller.abort();
  }),{name:'AbortError'});
  assert.ok(visited>0 && visited<=64);assert.equal(turns,2);
});
