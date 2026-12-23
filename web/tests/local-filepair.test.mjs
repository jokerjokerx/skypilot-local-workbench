import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mountLocalText,handoffLocalText as give} from '../local-text.mjs';

function fixture(){
  const fields=new Map();const doc=new EventTarget();doc.defaultView=new EventTarget();
  const field=k=>{
    if(!fields.has(k)){
      const f=new EventTarget();
      Object.assign(f,{value:'',textContent:'',hidden:false,disabled:false,focus(){doc.focused=k;}});
      fields.set(k,f);
    }
    return fields.get(k);
  };
  const host=new EventTarget();host.ownerDocument=doc;host.open=true;
  host.querySelector=s=>field(s.replace(/^#local-text-/,''));
  mountLocalText(host,null);
  const mode=v=>{field('mode').value=v;field('mode').dispatchEvent(new Event('change'))};
  return {host,doc,field,mode};
}
test('a paired handoff requires a valid explicit slot, chosen comparison mode and upstream A',()=>{
  const {host,field,mode}=fixture();
  for(const slot of ['', 'A', 'constructor', null, {}, [], 0]){
    assert.equal(give(host,'candidate',slot).ok,false);assert.equal(field('a').value,'');
  }
  assert.equal(give(host,'candidate','b').ok,false);
  mode('compare');
  assert.equal(give(host,'candidate','b').ok,false);
  assert.equal(give(host,'first').ok,true);
  assert.equal(field('b').value,'');assert.equal(field('mode').value,'compare');
  for(const text of ['',null,{},'x'.repeat(50001)]){
    assert.equal(give(host,text,'b').ok,false);assert.equal(field('a').value,'first');assert.equal(field('b').value,'');
  }
  assert.equal(give(host,'x'.repeat(49998)+'😀','b').ok,true);
  assert.equal(field('b').value.length,50000);
});
test('occupied B, hidden B, and default A refuse without erasing drafts or derived results',()=>{
  const {host,field,mode,doc}=fixture();mode('ordered');field('a').value='  甲';field('b').value='乙';
  field('run').dispatchEvent(new Event('click'));const old=field('output').value,oldStatus=field('status').textContent;
  for(const slot of ['b','a']){
    assert.equal(give(host,'other',slot).ok,false);
    assert.equal(field('a').value,'  甲');assert.equal(field('b').value,'乙');
    assert.equal(field('output').value,old);assert.equal(field('status').textContent,oldStatus);
  }
  field('a').value='';mode('unique');assert.equal(field('b-wrap').hidden,true);
  assert.equal(give(host,'other').ok,false);assert.equal(give(host,'other','b').ok,false);
  assert.equal(field('a').value,'');assert.equal(field('b').value,'乙');
  doc.dispatchEvent(new Event('skypilot:stop'));assert.equal(field('b').value,'');
});
test('successful B handoff does not diff automatically, and focuses only B',()=>{
  const {host,field,mode,doc}=fixture();mode('ordered');assert.equal(give(host,'A').ok,true);
  field('run').dispatchEvent(new Event('click'));assert.equal(field('result').hidden,false);
  assert.equal(give(host,'<x>','b').ok,true);
  assert.equal(field('mode').value,'ordered');assert.equal(field('a').value,'A');assert.equal(field('b').value,'<x>');
  assert.equal(doc.focused,'b');assert.equal(field('result').hidden,true);
  assert.equal(field('output').value,'');assert.equal(field('copy').disabled,true);
});
