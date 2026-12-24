import {test} from 'node:test';
import assert from 'node:assert/strict';
import {emptyChecklist,previewAddition,confirmAddition,selectedExcerptDraft,previewExcerptInput} from '../web/core-checklist-state.mjs';
const a=['  周五核对封面  🌱','旁边说明不要作为待办','  周五核对封面  🌱'];
test('only manually marked excerpts, no source labels, order/repeats/space preserved',()=>{
 assert.equal(selectedExcerptDraft(a,[true,false,true]),a[0]+'\n'+a[2]);
 assert.equal(selectedExcerptDraft(a,[false,true,false]),a[1]);
 assert.equal(selectedExcerptDraft(a,[false,false,false]),null);
});
test('strict flag types/shape and three-excerpt bound; invalid selections do not coerce',()=>{
 for(const v of [null,[1,false,true],[true],[true,false,true,false],[true,,false],{}])assert.equal(selectedExcerptDraft(a,v),null);
 assert.equal(selectedExcerptDraft([...a,'four'],[true,true,true,true]),null);
 assert.equal(selectedExcerptDraft([,'valid'],[true,false]),null);
});
test('single item eligibility: no ambiguous multi-line excerpt split, no truncation or control replacement',()=>{
 for(const t of ['x\ny','x\ry','a\u202Eb','\uD800','x'.repeat(241),'  '])assert.equal(selectedExcerptDraft([t],[true]),null);
 assert.equal(selectedExcerptDraft(['🌱'.repeat(120)],[true]),'🌱'.repeat(120));
 assert.equal(selectedExcerptDraft(['不选\n这段','原话'],[false,true]),'原话');
});
test('destination validates whole incoming draft; may append when board has capacity but cannot mutate board',()=>{
 const a=emptyChecklist();const proposed=previewExcerptInput(a,' 一 \n 一 ');
 assert.equal(proposed.ok,true);assert.equal(proposed.text,' 一 \n 一 ');assert.equal(a.items.length,0);
 for(const t of ['', '  ', '\nA','A\n','A\n\nB','a\rb','a\nb\nc\nd','x'.repeat(241)])assert.equal(previewExcerptInput(a,t).ok,false);
 const t=Array.from({length:49},()=>'旧事项').join('\n');
 const b=confirmAddition(a,previewAddition(a,t).preview,t).state;
 assert.equal(previewExcerptInput(b,'甲\n乙').ok,false);assert.equal(previewExcerptInput(b,'甲').ok,true);
 assert.equal(b.items.length,49);
});
