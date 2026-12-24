import {test} from 'node:test';
import assert from 'node:assert/strict';
import {emptyChecklist,previewAddition,confirmAddition,setChecked,removeItem,editItem,stopChecklist,
  exportChecklistSnapshot,previewChecklistRestore,confirmChecklistRestore} from '../web/core-checklist-state.mjs';
const ok=r=>{assert.equal(r.ok,true,JSON.stringify(r));return r;};
const bad=(r,code)=>{assert.equal(r.ok,false);assert.equal(r.code,code);assert(!Object.hasOwn(r,'state'));};
const append=(s,text)=>ok(confirmAddition(s,ok(previewAddition(s,text)).preview,text)).state;
const content=s=>s.items.map(({text,checked})=>({text,checked}));
const encoder=new TextEncoder();
const raw=items=>encoder.encode(JSON.stringify({format:'skypilot-checklist',version:1,items},null,2)+'\n');
const rows=[{text:'  下周蓝色🌿  ',checked:true},{text:'重复',checked:false},{text:'重复',checked:true},{text:'\t<a href="https://example.invalid">字面路径 /tmp/test</a>',checked:false}];
test('strict versioned round trip preserves exact text/order/repeats/flags and contains no item IDs, time or metadata',()=>{
 let a=append(emptyChecklist(),rows.map(x=>x.text).join('\n'));
 for(const [i,x] of rows.entries())a=ok(setChecked(a,i+1,x.checked)).state;
 const saved=ok(exportChecklistSnapshot(a));
 assert.equal(saved.filename,'SkyPilot-今日事项.skypilot.json');assert.equal(saved.mediaType,'application/json;charset=utf-8');
 assert.deepEqual(saved.bytes,raw(rows));assert(Object.isFrozen(saved));
 let b=emptyChecklist();const preview=ok(previewChecklistRestore(b,saved.bytes)).preview;
 assert.deepEqual(preview.items,rows);assert.deepEqual(content(b),[]);
 assert(Object.isFrozen(preview)&&Object.isFrozen(preview.items)&&Object.isFrozen(preview.items[0]));
 b=ok(confirmChecklistRestore(b,preview)).state;assert.deepEqual(content(b),rows);assert.deepEqual(content(a),rows);
 assert.deepEqual(ok(exportChecklistSnapshot(b)).bytes,saved.bytes);
});
test('UTF-8 BOM+CRLF wrapping accepted; item characters are still exact',()=>{
 const b=encoder.encode('\ufeff'+new TextDecoder().decode(raw(rows)).replaceAll('\n','\r\n'));
 assert.deepEqual(ok(previewChecklistRestore(emptyChecklist(),b)).preview.items,rows);
});
test('strict schema rejects extra/missing/wrong field keys or stale versions (no model/key/path settings)',()=>{
 const badJson=[
   {format:'other',version:1,items:rows},
   {format:'skypilot-checklist',version:2,items:rows},
   {format:'skypilot-checklist',version:1,items:rows,key:'no'},
   {format:'skypilot-checklist',version:1,items:[{text:'a',checked:true,path:'/tmp/o'}]},
   {format:'skypilot-checklist',version:1,items:[{text:'a'}]},
   {format:'skypilot-checklist',version:1,items:[{text:'a',checked:1}]},
   {format:'skypilot-checklist',version:1,items:null},[],null,'a'
 ];
 for(const obj of badJson)bad(previewChecklistRestore(emptyChecklist(),encoder.encode(JSON.stringify(obj,null,2)+'\n')),'snapshot_schema');
});
test('canonical exported format refuses ambiguous duplicate keys and altered wrapper instead of guessing',()=>{
 const s=new TextDecoder().decode(raw(rows));const e=emptyChecklist();
 bad(previewChecklistRestore(e,encoder.encode(s.replace('"version": 1','"version": 9,\n  "version": 1'))),'snapshot_noncanonical');
 bad(previewChecklistRestore(e,encoder.encode(s.replace('"checked": true','"checked": false,\n      "checked": true'))),'snapshot_noncanonical');
 bad(previewChecklistRestore(e,encoder.encode(JSON.stringify(JSON.parse(s)))),'snapshot_noncanonical');
 bad(previewChecklistRestore(e,encoder.encode('junk')),'snapshot_schema');
});
test('non-UTF8, length, count and blank or malformed text reject entire file',()=>{
 const a=emptyChecklist(),b=[{text:'x',checked:true}];
 bad(previewChecklistRestore(a,Uint8Array.of(0xff,0xfe,0)),'snapshot_encoding');
 bad(previewChecklistRestore(a,new Uint8Array(65537)),'snapshot_size');
 bad(previewChecklistRestore(a,new Uint8Array()),'snapshot_size');
 bad(previewChecklistRestore(a,raw([])),'snapshot_schema');
 bad(previewChecklistRestore(a,raw(Array.from({length:51},()=>b[0]))),'snapshot_schema');
 for(const t of [' ','a\nb','a\rb','a\u0001b','a\u202Eb','\ud800','x'.repeat(241)])
   bad(previewChecklistRestore(a,raw([{text:t,checked:false}])),'snapshot_schema');
 assert.deepEqual(content(a),[]);
});
test('maximum 50 rows of 240 UTF16 units each, 3-byte CJK/tab/quote text fit and restore exactly',()=>{
 for(const c of ['界','\t','"','\\']){
  // Do not make a whitespace-only item from tab characters.
  let text='a'+c.repeat(239),r=Array.from({length:50},()=>({text,checked:true}));const data=raw(r);
  assert(data.length<=65536);const a=emptyChecklist();
  let b=ok(confirmChecklistRestore(a,ok(previewChecklistRestore(a,data)).preview)).state;
  assert.deepEqual(content(b),r);
 }
});
test('restore preview tied to state identity and token, fresh monotonic local IDs, stale/forged previews rejected',()=>{
 let a=append(emptyChecklist(),'already here\nother'),old=a,rev=ok(previewChecklistRestore(a,raw(rows))).preview;
 assert.equal(rev.beforeCount,2);assert.equal(rev.checkedCount,2);assert.equal(rev.afterCount,4);
 bad(confirmChecklistRestore(ok(setChecked(a,1,true)).state,rev),'stale');
 bad(confirmChecklistRestore(ok(editItem(a,1,'changed')).state,rev),'stale');
 bad(confirmChecklistRestore(ok(removeItem(a,1)).state,rev),'stale');
 bad(confirmChecklistRestore(stopChecklist(a),rev),'stale');
 bad(confirmChecklistRestore(a,{...rev}),'invalid_preview');
 let b=ok(confirmChecklistRestore(a,rev)).state;
 assert.deepEqual(b.items.map(x=>x.id),[3,4,5,6]);assert.deepEqual(old.items.map(x=>x.text),['already here','other']);
 bad(confirmChecklistRestore(b,rev),'stale');assert.deepEqual(content(b),rows);
});
test('restoration review copied from input; later file buffer changes cannot alter it',()=>{
 let a=emptyChecklist(),bytes=raw(rows),r=ok(previewChecklistRestore(a,bytes)).preview;bytes.fill(0);
 assert.deepEqual(content(ok(confirmChecklistRestore(a,r)).state),rows);
});
