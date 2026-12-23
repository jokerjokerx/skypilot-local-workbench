import { test } from 'node:test';
import assert from 'node:assert/strict';
import { capacityReport, indexFiles, matchFileSize, rankFiles } from '../web/local-files.mjs';
const rec = (name,size,mtime=0)=>({name,size,lastModified:mtime,
  arrayBuffer(){throw new Error('must not read file content')},slice(){throw new Error('must not read file content')}});
const index=(...files)=>indexFiles(files,false).records;
test('exact binary size-band boundaries with zero isolated',()=>{
  const M=1024*1024;
  for(const [size,band] of [[0,'zero'],[1,'small'],[M-1,'small'],[M,'medium'],[100*M-1,'medium'],[100*M,'large']]){
    assert.deepEqual(['zero','small','medium','large'].filter(b=>matchFileSize(size,b)),[band]);
    assert.equal(matchFileSize(size,''),true);
  }
});
test('ranking is deterministic, keeps natural tie order and preserves source',()=>{
  const rows=index(rec('d10.txt',11,8),rec('d2.txt',11,8),rec('z.txt',20,2),rec('u.txt',0,NaN));
  const names=xs=>xs.map(r=>r.path);
  assert.deepEqual(names(rankFiles(rows,'size')),['z.txt','d2.txt','d10.txt','u.txt']);
  assert.deepEqual(names(rankFiles(rows,'recent')),['d2.txt','d10.txt','z.txt','u.txt']);
  assert.deepEqual(names(rows),['d2.txt','d10.txt','u.txt','z.txt']);
});
test('report spans all matches, never emits names or raw extensions, preserves partition totals',()=>{
  const rows=index(...Array.from({length:65},(_,i)=>rec('private'+i+'.txt',1)),
     rec('privateTable.CSV',5),rec('secret.zip',8),rec('untrusted.privateextension',1),
     rec('empty.ts',0),rec('notes.pdf',3),rec('video.mp4',1),rec('sample.svg',2));
  const {headline,text}=capacityReport(rows,80,2);
  assert.match(headline,/72 \/ 80 个文件，合计 85 字节/);
  for(const str of ['文本与代码：65 个，65 字节','电子表格：1 个，5 字节',
    '其他：2 个，1 字节','压缩包：1 个，8 字节','图片：1 个，2 字节','音视频：1 个，1 字节','文档：1 个，3 字节','2 个无效项目未计入']){
    assert.ok(text.includes(str),str);
  }
  assert.doesNotMatch(text,/private|secret|empty|untrusted|notes.pdf|sample|video/);
  assert.match(capacityReport([],72).headline,/0 \/ 72 个文件，合计 0 字节/);
});
test('bounded index sums exceed Number safe integer without rounding the exact byte total',()=>{
  const rows=index(...Array.from({length:5000},(_,i)=>rec('s'+i,Number.MAX_SAFE_INTEGER)));
  const expected=(5000n * BigInt(Number.MAX_SAFE_INTEGER)).toLocaleString('zh-CN');
  assert.ok(capacityReport(rows,5000).headline.includes(expected+' 字节'));
  assert.match(capacityReport(index(rec('note',1536)),1).headline,/1.5 KiB（1,536 字节）/);
});
