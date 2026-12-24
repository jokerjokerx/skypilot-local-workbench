import test from 'node:test';
import assert from 'node:assert/strict';
import {assembleExcerpts,decodeNote,reviewedHandoverDownload} from '../web/core-document.mjs';
const clips=['  周五工作 🌿  ','字面 <a href="https://example.invalid/">链接</a>','  周五工作 🌿  '];
const exact='【摘录 1】\n  周五工作 🌿  \n\n【摘录 2】\n字面 <a href="https://example.invalid/">链接</a>\n\n【摘录 3】\n  周五工作 🌿  ';
test('download has exact reviewed UTF-8 numbering, whitespace, line endings, no metadata or BOM',()=>{
 assert.equal(assembleExcerpts(clips),exact);
 const r=reviewedHandoverDownload(clips,exact);
 assert.equal(r.filename,'SkyPilot-交班摘录.txt');
 assert.equal(r.mediaType,'text/plain;charset=utf-8');assert.deepEqual(r.bytes,new TextEncoder().encode(exact));
 assert.equal(decodeNote(r.bytes),exact);
 r.bytes.fill(0);assert.equal(decodeNote(reviewedHandoverDownload(clips,exact).bytes),exact);
});
test('no download data without exact full current review; empty/over-limit/stale/forged text reject',()=>{
 for(const v of [undefined,null,'',exact+' ',exact.slice(1),exact+'\n'])assert.equal(reviewedHandoverDownload(clips,v),null);
 assert.equal(reviewedHandoverDownload([clips[0],clips[2]],exact),null);
 assert.equal(reviewedHandoverDownload(clips.toReversed().slice(1),exact),null);
 assert.equal(reviewedHandoverDownload([],exact),null);
 const tooLarge=['x'.repeat(8000)];assert.equal(reviewedHandoverDownload(tooLarge,'【摘录 1】\n'+tooLarge[0]),null);
});
test('bound includes labels, supplementary chars; UTF8 bytes can reopen without truncation',()=>{
 const prefix=assembleExcerpts(['x']).length-1;
 const rows=['a'.repeat(8000-prefix-2)+'🌿'];
 const s=assembleExcerpts(rows);assert.equal(s.length,8000);assert.equal(decodeNote(reviewedHandoverDownload(rows,s).bytes),s);
});
test('refuse export that could reopen differently or fail local strict decoder',()=>{
 for(const s of ['in\ufeffband','bare\rreturn','bad\u0001control','direction\u202Eoverride','\ud800']){
  const t=[s];assert.equal(reviewedHandoverDownload(t,assembleExcerpts(t)),null);
 }
});
