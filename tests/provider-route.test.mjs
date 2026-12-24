import test from 'node:test';
import assert from 'node:assert/strict';
import {DEFAULT_PROTOCOL,proposedRoutes,protocolLabel,publicRoute,sameRoute} from '../web/provider-route.mjs';
const prefix='https://synthetic-fixture.invalid:8443/team/alpha',host='synthetic-fixture.invalid:8443';
const remote=(protocol='responses',audio=true)=>({provider:'remote',model:'synth-text',destination:host,protocol,
  inferenceUrl:prefix+(protocol==='responses'?'/responses':'/chat/completions'),audioUrl:audio?prefix+'/audio/transcriptions':'',
  audioSupported:audio,audioModel:audio?'synth-audio':''});
test('two explicit protocols, exact same per-tenant audio destination',()=>{
 for(const [p,t] of [['chat-completions','/chat/completions'],['responses','/responses']]){
  const r=proposedRoutes(prefix+'/',p),s=remote(p);
  assert.equal(r.inferenceUrl,prefix+t);assert.equal(r.audioUrl,prefix+'/audio/transcriptions');assert.equal(r.host,host);assert.ok(protocolLabel(p));
  assert.deepEqual(publicRoute(s),{protocol:p,inferenceUrl:prefix+t,audioUrl:r.audioUrl});
 }
 assert.equal(DEFAULT_PROTOCOL,'chat-completions');assert.equal(proposedRoutes('https://fixture.invalid').inferenceUrl,'https://fixture.invalid/v1/chat/completions');
});
test('configuration refuses an individual operation or unsupported protocol',()=>{
 for(const p of [null,'','auto','Responses','unknown'])assert.equal(proposedRoutes(prefix,p),null);
 for(const tail of ['/chat/completions','/responses','/audio/transcriptions','/tenant%20name','/old/../new'])assert.equal(proposedRoutes(prefix+tail),null);
});
test('a remote status requires all three explicit endpoints/protocol metadata fields',()=>{
 for(const field of ['protocol','inferenceUrl','audioUrl','destination','model']){
  const s=remote();delete s[field];assert.throws(()=>publicRoute(s));
 }
 for(const wrong of [null,'','auto','Responses'])assert.throws(()=>publicRoute({...remote(),protocol:wrong}));
});
test('wrong operation, origin, prefix or capability cannot be presented as genuine',()=>{
 for(const k of [
  {inferenceUrl:prefix+'/chat/completions'}, {destination:'elsewhere.invalid'},
  {audioUrl:'https://elsewhere.invalid/v1/audio/transcriptions'}, {audioUrl:'https://'+host+'/v1/audio/transcriptions'},
  {audioUrl:prefix+'/responses'}, {audioModel:''}, {inferenceUrl:prefix+'/responses?debug=1'},
  {inferenceUrl:prefix+'/responses#x'}, {inferenceUrl:'http://'+host+'/v1/responses'},
  {inferenceUrl:'https://someone@'+host+'/team/alpha/responses'},
  {model:'model with spaces'}, {audioSupported:false}
 ])assert.throws(()=>publicRoute({...remote(),...k}));
 assert.deepEqual(publicRoute(remote('responses',false)),{protocol:'responses',inferenceUrl:prefix+'/responses',audioUrl:''});
});
test('local-only modes cannot claim an endpoint; parser does not infer remote transport',()=>{
 for(const provider of ['mock','none']){
  assert.deepEqual(publicRoute({provider}),{protocol:'',inferenceUrl:'',audioUrl:''});
  for(const k of ['protocol','inferenceUrl','audioUrl','destination'])assert.throws(()=>publicRoute({provider,[k]:'remote'}));
 }
});
test('review identity changes for a different protocol or route even with identical host/model/revision',()=>{
 const a=publicRoute(remote());assert.equal(sameRoute(a,publicRoute(remote())),true);
 for(const k of ['protocol','inferenceUrl','audioUrl'])assert.equal(sameRoute(a,{...a,[k]:'other'}),false);
});
