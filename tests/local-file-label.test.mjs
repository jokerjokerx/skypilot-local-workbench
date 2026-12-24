import test from 'node:test';
import assert from 'node:assert/strict';
import {localFileLabel} from '../web/local-file-label.mjs';
const mark='（名称已缩短）';
test('short Unicode filenames unchanged, including combining sequence, ZWJ and non-Latin letters',()=>{
 for(const name of ['计划.md','Cafe\u0301 👩‍💻.txt','ملف.json','日本語🌿.docx','予備ファイル.pptx'])
   assert.equal(localFileLabel(name),name);
});
test('only basename displayed: never drive, directory, slash or backslash',()=>{
 assert.equal(localFileLabel('C:\\private\\folder\\meeting.docx'),'meeting.docx');
 assert.equal(localFileLabel('/private/folder/备份.json'),'备份.json');
 assert.equal(localFileLabel(''),'选定文件');assert.equal(localFileLabel(null),'选定文件');
});
test('long names with same prefix but different suffix visibly distinguished, with explicit shortening',()=>{
 const a='backup-'+'x'.repeat(100)+'-OLD.json',b=a.replace('-OLD.json','-NEW.json');
 const x=localFileLabel(a),y=localFileLabel(b);
 assert.notEqual(x,y);assert(x.endsWith('-OLD.json'+mark));assert(y.endsWith('-NEW.json'+mark));
 assert(x.startsWith(a.slice(0,47)+'…'));assert(!x.includes('private'));
});
test('preserve grapheme boundary on both ends: no split surrogate pair, combining cluster, ZWJ emoji',()=>{
 const g='👩‍💻',m='e\u0301',name=(g+m).repeat(35)+'-终版.txt';
 const label=localFileLabel(name),[head,tailWithMark]=label.split('…'),tail=tailWithMark.slice(0,-mark.length);
 assert(label.isWellFormed());assert(name.startsWith(head)&&name.endsWith(tail));assert(label.endsWith('-终版.txt'+mark));
 const seg=x=>Array.from(new Intl.Segmenter(undefined,{granularity:'grapheme'}).segment(x),v=>v.segment);
 const all=seg(name);assert.deepEqual(seg(head),all.slice(0,seg(head).length));assert.deepEqual(seg(tail),all.slice(-seg(tail).length));
});
test('very large single grapheme not split to fake text or exceed label budget',()=>{
 const n='a'+('\u0301'.repeat(300))+'-tail.json';const label=localFileLabel(n);
 assert(label.endsWith('-tail.json'+mark));assert(!label.includes('\u0301'));assert(Array.from(label).length<=88);
});
test('sanitize unsafe control/directional metadata and lone surrogate but not the legitimate emoji joiner',()=>{
 const f='abc\u202E\x1b\u200b\uFEFF\ud800👩‍💻.json';
 const label=localFileLabel(f);
 assert.equal(label,'abc�����👩‍💻.json');assert(label.isWellFormed());
});
test('ordinary threshold is bounded; never imply shortened name is actual full identity',()=>{
 for(const n of ['a'.repeat(88),'🌿'.repeat(88)])assert.equal(localFileLabel(n),n);
 for(const n of ['a'.repeat(89),'🌿'.repeat(89)]){const v=localFileLabel(n);assert(v.endsWith(mark));assert(Array.from(v).length<=88)}
});
test('without Intl.Segmenter, conservative ASCII edges never split surrogate or grapheme and clearly mark shortening',()=>{
 const old=Intl.Segmenter;
 try{
  Object.defineProperty(Intl,'Segmenter',{configurable:true,writable:true,value:undefined});
  const n='a'.repeat(20)+'👩‍💻e\u0301'.repeat(32)+'-NEW.json';
  const s=localFileLabel(n);
  assert(s.isWellFormed());assert(s.endsWith('NEW.json'+mark));assert(!s.includes('\u0301')&&!s.includes('\u200d'));
  assert(localFileLabel('👩‍💻.json')==='👩‍💻.json');assert(Array.from(s).length<=88);
 }finally{Object.defineProperty(Intl,'Segmenter',{value:old,configurable:true,writable:true})}
});
