import test from 'node:test';
import assert from 'node:assert/strict';
import {createAiApi,mountAiAssistant} from '../web/ai-assistant.mjs';

class Element extends EventTarget {
  constructor(doc){super(); this.doc=doc;this.dataset={};this.value='';this.textContent=''; }
  contains(){return true;} focus(){this.doc.activeElement=this;}
  click(){if(!this.disabled&&!this.hidden)this.dispatchEvent(Object.defineProperty(new Event('click'),'isTrusted',{value:true}));}
}
const tick=()=>new Promise(r=>setImmediate(r));
const remote={configurationRevision:1,ok:true,configured:true,provider:'remote',model:'synthetic-model',destination:'test-provider.invalid:8443',protocol:'chat-completions',inferenceUrl:'https://test-provider.invalid:8443/v1/chat/completions',audioUrl:''};
async function setup(api) {
  const doc=new EventTarget(),els=new Map();
  const $=key=>{
    if(!els.has(key))els.set(key,new Element(doc));
    return els.get(key);
  };
  const env=new EventTarget();
  doc.getElementById=id=>$(id.replace(/^ai-/,''));
  mountAiAssistant(doc,api,env);await tick();
  const fill=(id,value)=>{$(id).value=value;$(id).dispatchEvent(new Event('input'));};
  const prep=async()=>{fill('task','synthetic summary');fill('source','sample synthetic text');$('preview').click();await tick();};
  return {$,fill,doc,env,prep};
}
test('client only sends a local, authenticated JSON POST; no forwarding redirects or retained credentials', async()=>{
  const calls=[],ctrl=new AbortController();
  const api=createAiApi('fixture-token',async(path,opt)=>{calls.push({path,opt});return {ok:true,json:async()=>({ok:true})};});
  await api.status(ctrl.signal);
  await api.suggest('synthetic','text',ctrl.signal,12);
  assert.equal(calls[0].opt.headers['X-SkyPilot-AI-Revision'],undefined);
  assert.equal(calls[1].opt.headers['X-SkyPilot-AI-Revision'],'12');
  await assert.rejects(()=>api.suggest('synthetic','text',ctrl.signal),/invalid_revision/);
  assert.equal(calls.length,2);
  assert.deepEqual(calls.map(a=>[a.path,JSON.parse(a.opt.body)]),[
    ['/api/ai/status',{}],['/api/ai/suggest',{task:'synthetic',text:'text'}]]);
  for(const {opt} of calls){
    assert.equal(opt.mode,'same-origin');assert.equal(opt.credentials,'omit');assert.equal(opt.redirect,'error');
    assert.equal(opt.headers['X-SkyPilot-Session'],'fixture-token');assert.equal(opt.signal,ctrl.signal);
  }
  assert.throws(()=>createAiApi('__SKYPILOT_SESSION__'));
});
test('shift in source after preview invalidates approval even without an input event',async()=>{
  let sends=0;
  const {prep,$}=await setup({status:async()=>remote,suggest:async()=>{sends++;}});
  await prep();assert.match($('destination').textContent,/test-provider\.invalid:8443/);
  assert.match($('destination').textContent,/synthetic-model/);
  $('source').value+=' changed';$('confirm').click();await tick();
  assert.equal(sends,0);assert.equal($('review').hidden,true);assert.equal($('review-source').textContent,'');
});
test('send uses complete original including whitespace; 408 shows a local timeout and never repeats',async()=>{
  const calls=[];
  const {$,fill}=await setup({status:async()=>remote,suggest:async(task,text)=>{calls.push([task,text]);throw new Error('http_408');}});
  fill('task','  synthetic  ');fill('source',' a\nb\n');$('preview').click();await tick();
  assert.equal($('review-source').textContent,' a\nb\n');
  $('confirm').click();$('confirm').click();await tick();
  assert.deepEqual(calls,[['  synthetic  ',' a\nb\n']]);assert.match($('state').textContent,/超时/);
  assert.equal($('result').hidden,true);
});
test('review is fail-closed when recipient is missing or a URL contains sensitive path or identity',async()=>{
  for(const destination of ['','https://provider.invalid/user','me@example.invalid']){
    const {prep,$}=await setup({status:async()=>({...remote,destination})});
    await prep();assert.equal($('preview').disabled,true);assert.equal($('review').hidden,true);
    assert.equal($('status').textContent,'无法确认模型状态');
  }
});
test('mismatched result origin and invalid output cannot be rendered',async()=>{
  for(const bad of [{provider:'mock',suggestion:{kind:'summary',text:'bad'}},
    {provider:'remote',suggestion:{kind:'run',text:'bad'}},{provider:'remote',suggestion:{kind:'summary',text:'x'.repeat(8001)}}]){
    const {prep,$}=await setup({status:async()=>remote,suggest:async()=>bad});
    await prep();$('confirm').click();await tick();
    assert.equal($('output').textContent,'');assert.equal($('result').hidden,true);
  }
});
test('pagehide aborts an in-flight request and discards the response even if transport ignores abort',async()=>{
  let done,signal;
  const {$,prep,env}=await setup({status:async()=>remote,suggest:(_t,_s,s)=>{signal=s;return new Promise(r=>{done=r;});}});
  await prep();$('confirm').click();await tick();env.dispatchEvent(new Event('pagehide'));assert.equal(signal.aborted,true);
  done({provider:'remote',suggestion:{kind:'summary',text:'late synthetic text'}});await tick();
  assert.equal($('source').value,'');assert.equal($('task').value,'');assert.equal($('output').textContent,'');
});
test('oversize text explicitly prevents sending with no truncation, including supplementary characters',async()=>{
  const {$,fill}=await setup({status:async()=>remote});
  fill('task','x');fill('source','😀'.repeat(4000));assert.equal($('preview').disabled,false);
  fill('source','😀'.repeat(4000)+'!');assert.equal($('preview').disabled,true);
  assert.equal($('source').value.length,8001);assert.match($('state').textContent,/未截断/);
});

test('changed revision with identical host/model never submits prior text; every draft is cleared',async()=>{
  let revision=1,sends=0;
  const {prep,$}=await setup({status:async()=>({...remote,configurationRevision:revision}),suggest:async()=>{sends++;}});
  await prep();assert.equal($('review').hidden,false);revision=2;$('confirm').click();await tick();
  assert.equal(sends,0);assert.equal($('review').hidden,true);assert.equal($('source').value,'');assert.equal($('task').value,'');
});
test('configuration event discards a pending suggestion even when transport ignores abort',async()=>{
  let resolve,signal;
  const {prep,$,doc}=await setup({status:async()=>remote,suggest:(_t,_s,s)=>{signal=s;return new Promise(r=>{resolve=r;});}});
  await prep();$('confirm').click();await tick();doc.dispatchEvent(new Event('skypilot:provider-changed'));
  assert.equal(signal.aborted,true);assert.equal($('source').value,'');
  resolve({provider:'remote',suggestion:{kind:'summary',text:'late'}});await tick();
  assert.equal($('output').textContent,'');assert.equal($('follow-panel').hidden,true);
});
test('missing or nonintegral configuration revision is never eligible for approval',async()=>{
  for(const value of [undefined,null,0,-1,1.5,'2',Number.MAX_SAFE_INTEGER+1]){
    const {$,prep}=await setup({status:async()=>({...remote,configurationRevision:value})});await prep();
    assert.equal($('review').hidden,true);assert.equal($('preview').disabled,true);
  }
});
test('late changed revision after accepted local reply does not display stale output',async()=>{
  let rev=1,calls=0;
  const {$,prep}=await setup({status:async()=>({...remote,configurationRevision:rev}),suggest:async(_t,_s,_signal,approved)=>{calls++;assert.equal(approved,1);rev=2;return {provider:'remote',suggestion:{kind:'summary',text:'stale'}};}});
  await prep();$('confirm').click();await tick();assert.equal(calls,1);assert.equal($('output').textContent,'');
});
test('legacy remote status without explicit protocol or complete exact operation URLs fails closed',async()=>{
  for(const field of ['protocol','inferenceUrl','audioUrl']){
    const incomplete={...remote};delete incomplete[field];
    let sends=0;const {prep,$}=await setup({status:async()=>incomplete,suggest:async()=>{sends++;}});
    await prep();assert.equal($('review').hidden,true);assert.equal($('preview').disabled,true);
    assert.equal(sends,0);
  }
});
