const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const modulePath='../web/window-preview.js';
const load=()=>import(modulePath);

class Target {
  listeners=new Map();
  addEventListener(name,cb){if(!this.listeners.has(name))this.listeners.set(name,new Set());this.listeners.get(name).add(cb);}
  removeEventListener(name,cb){this.listeners.get(name)?.delete(cb);}
  emit(name,event={}){return Promise.all([...this.listeners.get(name)??[]].map(cb=>cb(event)));}
  listenerCount(name){return this.listeners.get(name)?.size??0;}
}
class Track extends Target {
  readyState='live';enabled=true;muted=false;released=0;
  constructor(surface='window',kind='video'){super();this.surface=surface;this.kind=kind;}
  getSettings(){return {displaySurface:this.surface};}
  stop(){this.released++;this.readyState='ended';}
}
class Stream extends Target {
  constructor(...tracks){super();this.tracks=tracks;}
  getTracks(){return this.tracks.slice();}
  getVideoTracks(){return this.tracks.filter(t=>t.kind==='video');}
  getAudioTracks(){return this.tracks.filter(t=>t.kind==='audio');}
}
class Video extends Target {
  hidden=true;#src=null;history=[];played=0;paused=0;isConnected=true;
  get srcObject(){return this.#src;}
  set srcObject(s){this.history.push(s);this.#src=s;}
  play(){this.played++;return this.playPromise??Promise.resolve();}
  pause(){this.paused++;}
}
class Clock {
  plan=new Map();n=0;ms=0;
  after(fn,delta,every=0){const id=++this.n;this.plan.set(id,{fn,at:this.ms+delta,every});return id;}
  remove=id=>this.plan.delete(id);
  tick(delta){
    const until=this.ms+delta;
    while(true){
      const e=[...this.plan].filter(([,v])=>v.at<=until).sort((a,b)=>a[1].at-b[1].at||a[0]-b[0])[0];
      if(!e)break;
      const [id,task]=e;this.ms=task.at;
      if(task.every)task.at+=task.every;else this.plan.delete(id);
      task.fn();
    }
    this.ms=until;
  }
}
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
async function create({chooser=true,secure=true,hostname='127.0.0.1',top=true}={}){
  const {mountWindowPreview,MAX_WINDOW_PREVIEW_MS}=await load();
  const doc=new Target(),env=new Target(),clock=new Clock(),video=new Video(),status={};
  const startButton=new Target(),stopButton=new Target(),picked=[];
  doc.visibilityState='visible';
  Object.assign(env,{document:doc,navigator:{userActivation:{isActive:true},mediaDevices:chooser?{
    getDisplayMedia(options){const req=deferred();picked.push({options,...req});return req.promise;}
  }:{}},location:{hostname,protocol:'http:'},isSecureContext:secure,
  performance:{now:()=>clock.ms},setTimeout:(fn,x)=>clock.after(fn,x),setInterval:(fn,x)=>clock.after(fn,x,x),
  clearTimeout:clock.remove,clearInterval:clock.remove});
  env.self=env;env.top=top?env:{};
  const api=mountWindowPreview({startButton,stopButton,video,status},env);
  return {api,doc,env,clock,video,status,picked,startButton,stopButton,ttl:MAX_WINDOW_PREVIEW_MS,
    click:()=>startButton.emit('click',{isTrusted:true}), stop:()=>stopButton.emit('click',{isTrusted:true})};
}
function neverAttached(f){assert.equal(f.video.srcObject,null);assert.equal(f.video.hidden,true);assert.equal(f.video.history.filter(Boolean).length,0);assert.equal(f.video.played,0);}
function request(f){const active=f.click();assert.ok(f.picked.length);return active;}
async function grant(f,stream){const done=request(f);f.picked.at(-1).resolve(stream);await done;}

test('unsupported capability/insecure/unrelated hostname/non-top frame are disabled and never call a picker',async()=>{
  for(const variant of [{chooser:false},{secure:false},{hostname:'0.0.0.0'},{hostname:'127.0.0.1.example.test'},{top:false}]){
    const f=await create(variant);assert.equal(f.startButton.disabled,true);assert.equal(f.stopButton.disabled,true);
    await f.click();neverAttached(f);assert.equal(f.picked.length,0);
  }
});
test('without a trusted click, transient activation, and visible document, there is no capture',async()=>{
  const f=await create();
  await f.startButton.emit('click',{isTrusted:false});
  f.env.navigator.userActivation.isActive=false;await f.click();
  f.env.navigator.userActivation.isActive=true;f.doc.visibilityState='hidden';await f.click();
  assert.equal(f.picked.length,0);neverAttached(f);
});
test('only explicit picker, exact window preference, audio false, setup without pixel extraction',async()=>{
  const f=await create();assert.equal(f.picked.length,0);
  const done=request(f);
  const {options}=f.picked[0];
  neverAttached(f);
  assert.deepEqual(options,{video:{displaySurface:'window'},audio:false,monitorTypeSurfaces:'exclude',surfaceSwitching:'exclude',
    selfBrowserSurface:'exclude',systemAudio:'exclude',windowAudio:'exclude',preferCurrentTab:false});
  const t=new Track(),stream=new Stream(t);f.picked[0].resolve(stream);await done;
  assert.equal(f.video.srcObject,stream);assert.equal(f.video.hidden,false);assert.equal(f.video.controls,false);
  assert.equal(f.video.disablePictureInPicture,true);assert.equal(f.video.disableRemotePlayback,true);assert.equal(f.video.muted,true);
  assert.equal(f.startButton.disabled,true);assert.equal(f.stopButton.disabled,false);
  await f.stop();assert.equal(t.released,1);assert.equal(f.video.srcObject,null);assert.equal(f.video.hidden,true);
  assert.equal(f.clock.plan.size,0);assert.equal(f.startButton.disabled,false);assert.equal(f.stopButton.disabled,true);
  assert.equal(t.listenerCount('ended'),0);assert.equal(stream.listenerCount('addtrack'),0);
});
for(const surface of ['monitor','browser','unknown','',null,undefined]){
 test('strictly refuse and release display surface '+String(surface),async()=>{
   const f=await create(),t=new Track();t.surface=surface;
   await grant(f,new Stream(t));neverAttached(f);assert.equal(t.released,1);assert.equal(f.clock.plan.size,0);
 });
}
test('audio, multiple videos and track disagreement all disqualify before any attachment',async()=>{
  const variants=[
    [new Track(),new Track('window','audio')],[new Track(),new Track()],[],
    [new Track('window','audio')]
  ];
  for(const tracks of variants){
    const f=await create();await grant(f,new Stream(...tracks));neverAttached(f);
    assert.ok(tracks.every(t=>t.released===1));
  }
  const only=new Track(),fake=new Track(),bad=new Stream(only);bad.getVideoTracks=()=>[fake];
  const f=await create();await grant(f,bad);neverAttached(f);assert.equal(only.released,1);assert.equal(fake.released,1);
});
test('settings exception, ended or disabled candidate fail before attachment',async()=>{
  const denials=[t=>{t.getSettings=()=>{throw Error('settings unavailable');}},t=>{t.readyState='ended';},t=>{t.enabled=false;},t=>{t.muted=true;}];
  for(const damage of denials){const f=await create(),t=new Track();damage(t);await grant(f,new Stream(t));neverAttached(f);assert.equal(t.released,1);}
});
test('late grant after Stop never attaches; cannot replace the next generation',async()=>{
  const f=await create(),old=new Track(),fresh=new Track(),audio=new Track('window','audio');
  const late=request(f);await f.stop();
  const good=request(f);f.picked[1].resolve(new Stream(fresh));await good;
  f.picked[0].resolve(new Stream(old,audio));await late;
  assert.equal(f.video.srcObject.getTracks()[0],fresh);assert.equal(old.released,1);assert.equal(audio.released,1);
  assert.equal(fresh.released,0);assert.equal(f.video.history.filter(Boolean).length,1);
});
test('a late chooser grant on hidden, pagehide, dispose, or chooser timer never attaches',async()=>{
  for(const cancel of [async f=>{f.doc.visibilityState='hidden';await f.doc.emit('visibilitychange');f.doc.visibilityState='visible';},
    async f=>f.env.emit('pagehide'),async f=>f.api.dispose(),async f=>f.clock.tick(f.ttl)]){
    const f=await create(),t=new Track(),pending=request(f);await cancel(f);f.picked[0].resolve(new Stream(t));
    await pending;neverAttached(f);assert.equal(t.released,1);assert.equal(f.clock.plan.size,0);
  }
});
test('eligible shared video stops at 20 seconds or earlier, without reconnecting',async()=>{
  const f=await create(),t=new Track();
  await grant(f,new Stream(t));assert.ok(f.ttl<=20_000);
  f.clock.tick(f.ttl-1);assert.equal(f.video.hidden,false);f.clock.tick(1);
  assert.equal(f.video.hidden,true);assert.equal(f.video.srcObject,null);assert.equal(t.released,1);assert.equal(f.picked.length,1);
});
test('hidden/pagehide/track-ended/mute immediately revoke active visibility and release',async()=>{
  for(const stop of [
    async f=>{f.doc.visibilityState='hidden';await f.doc.emit('visibilitychange');},
    async f=>f.env.emit('pagehide'), async (_,t)=>t.emit('ended'), async(_,t)=>t.emit('mute')
  ]){
    const f=await create(),t=new Track();await grant(f,new Stream(t));
    await stop(f,t);assert.equal(f.video.srcObject,null);assert.equal(f.video.hidden,true);assert.equal(t.released,1);assert.equal(f.clock.plan.size,0);
  }
});
test('surface or stream changes fail closed; even a removed active track is stopped',async()=>{
  let f=await create(),t=new Track(),s=new Stream(t);
  await grant(f,s);t.surface='monitor';f.clock.tick(200);
  assert.equal(f.video.srcObject,null);assert.equal(t.released,1);
  f=await create();t=new Track();s=new Stream(t);await grant(f,s);s.tracks=[];
  await s.emit('removetrack');assert.equal(t.released,1);assert.equal(f.video.srcObject,null);
  f=await create();t=new Track();s=new Stream(t);await grant(f,s);const newAudio=new Track('window','audio');s.tracks.push(newAudio);
  await s.emit('addtrack');assert.equal(t.released,1);assert.equal(newAudio.released,1);
});
test('source change at video resize detaches even before the sampling timer',async()=>{
  const f=await create(),t=new Track();await grant(f,new Stream(t));
  t.surface='browser';await f.video.emit('resize');assert.equal(t.released,1);assert.equal(f.video.srcObject,null);
});
test('a late play promise cannot unhide after Stop; play rejection also releases',async()=>{
  const f=await create(),t=new Track(),wait=deferred();f.video.playPromise=wait.promise;
  const running=request(f);f.picked[0].resolve(new Stream(t));await Promise.resolve();
  assert.equal(f.video.hidden,true);assert.equal(f.video.srcObject.getTracks()[0],t);
  await f.stop();wait.resolve();await running;assert.equal(f.video.hidden,true);assert.equal(f.video.srcObject,null);assert.equal(t.released,1);
  const g=await create(),x=new Track(),reject=deferred();g.video.playPromise=reject.promise;
  const begin=request(g);g.picked[0].resolve(new Stream(x));await Promise.resolve();
  reject.reject(Error('synthetic policy failure'));await begin;assert.equal(x.released,1);assert.equal(g.video.srcObject,null);assert.equal(g.video.hidden,true);
});
test('chooser rejection is safe and one explicit new click is needed',async()=>{
  const f=await create(),pending=request(f);
  f.picked[0].reject(Error('synthetic denied'));await pending;
  neverAttached(f);assert.equal(f.startButton.disabled,false);assert.equal(f.clock.plan.size,0);
  assert.equal(f.picked.length,1);await grant(f,new Stream(new Track()));assert.equal(f.picked.length,2);
});
test('dispose detaches active video and unregisters all lifecycle hooks without restart exposure',async()=>{
  const f=await create(),t=new Track();await grant(f,new Stream(t));
  assert.deepEqual(Object.keys(f.api).sort(),['dispose','stop']);f.api.dispose();f.api.dispose();
  assert.equal(t.released,1);assert.equal(f.startButton.listenerCount('click'),0);assert.equal(f.env.listenerCount('pagehide'),0);
  assert.equal(f.doc.listenerCount('visibilitychange'),0);assert.equal(f.video.srcObject,null);
  assert(f.startButton.disabled&&f.stopButton.disabled);await f.click();assert.equal(f.picked.length,1);
});
test('implementation has no export, remote, snapshot, browser fallback or non-display capture APIs',()=>{
  const src=fs.readFileSync(path.join(__dirname,modulePath),'utf8');
  assert.doesNotMatch(src,/\b(?:fetch|XMLHttpRequest|WebSocket|MediaRecorder|RTCPeerConnection|createObjectURL|getUserMedia|drawImage|MediaStreamTrackProcessor|showSaveFilePicker)\s*\(/);
  assert.doesNotMatch(src,/\.innerHTML|clipboard|localStorage/);
});
