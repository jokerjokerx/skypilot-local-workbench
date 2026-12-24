import {test} from 'node:test';
import assert from 'node:assert/strict';
import {limits,emptyChecklist,previewAddition,confirmAddition,setChecked,editItem,removeItem,previewClear,confirmClear,stopChecklist,exportPlainText} from '../web/core-checklist-state.mjs';

const rows=s=>s.items.map(({id,text,checked})=>[id,text,checked]);
const ok=r=>{assert.equal(r.ok,true, JSON.stringify(r)); return r;};
const added=(s,text)=>ok(confirmAddition(s,ok(previewAddition(s,text)).preview,text)).state;
const err=(r,code)=>{assert.equal(r.ok,false);assert.equal(r.code,code);assert.equal(Object.hasOwn(r,'state'),false);};
test('two new boards are empty/immutable, equal-valued but independent',()=>{
  const a=emptyChecklist(),b=emptyChecklist();assert.deepEqual(rows(a),[]);assert.deepEqual(a,b);assert.notEqual(a,b);
  assert.ok(Object.isFrozen(limits)&&Object.isFrozen(a.items)&&Object.isFrozen(a));assert.deepEqual([limits.items,limits.units],[50,240]);
});
test('prepare is pure; commit reviewed buffer only; preserve significant whitespace and repeated lines',()=>{
  const a=emptyChecklist(),text='  早会  \r\n\t\r另做\r\n  早会  \n';
  const d=ok(previewAddition(a,text)).preview;assert.deepEqual(d.lines,['  早会  ','另做','  早会  ']);assert.equal(d.blankLines,2);
  assert.equal(d.beforeCount,0);assert.equal(d.afterCount,3);assert.deepEqual(rows(a),[]);
  assert.ok(Object.isFrozen(d)&&Object.isFrozen(d.lines));
  const b=ok(confirmAddition(a,d,text)).state;assert.deepEqual(rows(b),[[1,'  早会  ',false],[2,'另做',false],[3,'  早会  ',false]]);
  assert.deepEqual(rows(a),[]);assert.ok(Object.isFrozen(b.items[0]));
});
test('no empty actions from blank-only input; exact skipped physical row count',()=>{
  err(previewAddition(emptyChecklist(),''),'empty');
  const res=previewAddition(emptyChecklist(),'\t\n \r\n\n');err(res,'empty');assert.equal(res.blankLines,4);
});
test('capacity counts existing and proposed nonblank items: 50 allowed; 51 rejects whole batch',()=>{
  const s=added(emptyChecklist(),Array(49).fill('甲').join('\n'));const more=ok(previewAddition(s,'乙\n')).preview;
  assert.equal(more.afterCount,50);assert.equal(more.blankLines,1);
  const r=previewAddition(s,'乙\n丙');err(r,'capacity');assert.deepEqual([r.existing,r.incoming],[49,2]);assert.equal(s.items.length,49);
  const full=ok(confirmAddition(s,more,'乙\n')).state;err(previewAddition(full,'新'),'capacity');
});
test('60 emoji pairs plus Unicode and 240-unit boundary; no silent truncation or trimming',()=>{
  const s=emptyChecklist(),max='🦊'.repeat(120);const a=added(s,max);assert.equal(a.items[0].text,max);
  const r=previewAddition(s,'合法\n'+max+'a\n结尾');err(r,'item_too_long');assert.equal(r.line,2);assert.equal(r.units,241);
  err(previewAddition(s,' '.repeat(240)+'a'),'item_too_long');assert.deepEqual(rows(s),[]);
});
test('invalid Unicode, nontext controls and ambiguous extra line separators are refused, not replaced',()=>{
  for(const c of ['\uD800','\uDC00','\0','\x07','\x1b','\u202E','\u2028','\u2029','\u0085']){
    const r=previewAddition(emptyChecklist(),'首\n尾'+c);err(r,'invalid_text');assert.equal(r.line,2);
  }
  assert.equal(added(emptyChecklist(),'\t一 👩‍💻').items[0].text,'\t一 👩‍💻');
  err(previewAddition(emptyChecklist(),{}),'input_type');
  err(previewAddition(emptyChecklist(),' '.repeat(limits.inputUnits+1)),'input_too_large');
});
test('changed material, stale board, wrong board or bogus preview cannot commit',()=>{
  const a=emptyChecklist(),d=ok(previewAddition(a,'甲')).preview;err(confirmAddition(a,d,'甲 '),'draft_changed');
  err(confirmAddition(emptyChecklist(),d,'甲'),'stale');
  const b=ok(confirmAddition(a,d,'甲')).state;err(confirmAddition(b,d,'甲'),'stale');
  err(confirmAddition(a,{raw:'甲',lines:['乙']},'甲'),'invalid_preview');
  assert.deepEqual(rows(b),[[1,'甲',false]]);
});
test('completion is user-set boolean only, invalid IDs and nonboolean rejected; no-op preserves approval',()=>{
  const a=added(emptyChecklist(),'[x] 输入的是字面文本');assert.equal(a.items[0].checked,false);
  assert.equal(ok(setChecked(a,1,false)).state,a);err(setChecked(a,1,1),'invalid_checked');err(setChecked(a,'1',true),'unknown_item');
  const b=ok(setChecked(a,1,true)).state,c=ok(setChecked(b,1,false)).state;assert.equal(a.items[0].checked,false);assert.equal(b.items[0].checked,true);assert.equal(c.items[0].checked,false);
});
test('editing existing item preserves ID/checked, refuses multiline, blank, too long; stale approval invalidated',()=>{
  const a=ok(setChecked(added(emptyChecklist(),'旧'),1,true)).state,d=ok(previewAddition(a,'追加')).preview;
  for(const t of ['\r','\n','x\ny','x\ry'])err(editItem(a,1,t),'multiline');
  err(editItem(a,1,'  '),'empty');err(editItem(a,1,'z'.repeat(241)),'item_too_long');err(editItem(a,55,'x'),'unknown_item');
  const b=ok(editItem(a,1,' 新 ')).state;assert.deepEqual(rows(b),[[1,' 新 ',true]]);err(confirmAddition(b,d,'追加'),'stale');assert.deepEqual(rows(a),[[1,'旧',true]]);
});
test('single removal preserves other same-text items and never reuses an ID within board lifetime',()=>{
  const a=added(emptyChecklist(),'同\n同'),b=ok(removeItem(a,1)).state,c=added(b,'新');
  assert.deepEqual(rows(c),[[2,'同',false],[3,'新',false]]);err(removeItem(c,1),'unknown_item');
});
test('clear needs explicit exact-board approval, can cancel by discarding, stale approvals cannot clear again',()=>{
  const a=added(emptyChecklist(),'甲\n乙'),d=ok(previewClear(a)).preview;
  assert.equal(d.count,2);assert.equal(a.items.length,2);err(confirmClear(a,{}),'invalid_preview');
  err(confirmClear(ok(setChecked(a,1,true)).state,d),'stale');
  const b=ok(confirmClear(a,d)).state;assert.deepEqual(rows(b),[]);err(previewClear(b),'empty');err(confirmClear(b,d),'stale');
  assert.deepEqual(rows(added(b,'新')),[[3,'新',false]]);assert.equal(a.items.length,2);
});
test('Stop resets even empty board epoch: pending adds and clears become stale; no history or external effects',()=>{
  const a=emptyChecklist(),d=ok(previewAddition(a,'甲')).preview,b=stopChecklist(a);
  err(confirmAddition(b,d,'甲'),'stale');const populated=added(b,'1'),clear=ok(previewClear(populated)).preview;
  const stopped=stopChecklist(populated);assert.deepEqual(rows(stopped),[]);err(confirmClear(stopped,clear),'stale');
});
test('UTF-8 TXT only; marks reflect user flags; formula-like and markup are plain text; no BOM, CR or hidden metadata',()=>{
  const a=added(emptyChecklist(),'=1+2\n[x] <b>保留原样</b>');const b=ok(setChecked(a,1,true)).state;
  const r=ok(exportPlainText(b)), expected='[x] =1+2\n[ ] [x] <b>保留原样</b>\n';
  assert.equal(r.filename,'SkyPilot-今日事项.txt');assert.equal(r.mediaType,'text/plain;charset=utf-8');assert.deepEqual(r.bytes,new TextEncoder().encode(expected));
  r.bytes.fill(0);assert.deepEqual(ok(exportPlainText(b)).bytes,new TextEncoder().encode(expected));
  err(exportPlainText(emptyChecklist()),'empty');
});
test('preview kind cannot be used across operations; a plain spread of an addition token is not a reviewed token',()=>{
  const a=added(emptyChecklist(),'已有'),add=ok(previewAddition(a,'新')).preview,clear=ok(previewClear(a)).preview;
  err(confirmAddition(a,clear,'新'),'invalid_preview');err(confirmClear(a,add),'invalid_preview');
  err(confirmAddition(a,{...add,lines:['替代内容']},'新'),'invalid_preview');
});
test('obtaining a preview constructor from a legitimate review cannot mint a replacement addition',()=>{
  const state=emptyChecklist(),d=ok(previewAddition(state,'安全文本')).preview;
  assert.throws(()=>new d.constructor(state,'add',{lines:['未核对'],blankLines:0},'安全文本'));
  assert.deepEqual(rows(state),[]);
});
