import {publicRoute,sameRoute,protocolLabel} from './provider-route.mjs';
// No remote Web Speech fallback, persistent storage or background capture. Only confirmed audio uploads leave the page.
const RATE=16000, SEC=15, BYTES=1048576, MAX=RATE*SEC;
const LOOPBACK=new Set(['127.0.0.1','[::1]','localhost']);
const label=(d,p,n)=>String.fromCharCode(...d.subarray(p,p+n));
function checked(ok){if(!ok)throw new Error('unsupported_audio');}

// The same static, same-origin module is also the AudioWorklet. No blob/data: script or remote import.
if(typeof registerProcessor==='function' && typeof AudioWorkletProcessor==='function'){
  class ShortCapture extends AudioWorkletProcessor {
    constructor(){super();this.left=MAX;}
    process(inputs){
      const x=inputs[0]?.[0];if(!x?.length)return this.left>0;
      const y=x.slice(0,this.left);this.left-=y.length;
      this.port.postMessage(y,[y.buffer]);return this.left>0;
    }
  }
  registerProcessor('skypilot-short-capture',ShortCapture);
}

// Bound input *before* native decoding; only the single short audio track is supported.
function wavInput(d){
  const v=new DataView(d.buffer,d.byteOffset,d.byteLength),u32=p=>v.getUint32(p,true),u16=p=>v.getUint16(p,true);
  checked(d.length>=44 && label(d,0,4)==='RIFF' && label(d,8,4)==='WAVE' && u32(4)+8===d.length);
  let fmt,sz;
  for(let p=12;p<d.length;){checked(p+8<=d.length);const tag=label(d,p,4),n=u32(p+4);p+=8;checked(n<=d.length-p);
    if(tag==='fmt '){checked(!fmt&&n>=16);const type=u16(p),channels=u16(p+2),hz=u32(p+4),align=u16(p+12),bits=u16(p+14);
      checked((type===1&&[8,16,24,32].includes(bits)||type===3&&bits===32)&&channels>=1&&channels<=2&&hz>=8000&&hz<=192000&&align===channels*bits/8&&u32(p+8)===align*hz);
      fmt={hz,align};}
    if(tag==='data'){checked(sz===undefined);sz=n;}p+=n+(n%2);checked(p<=d.length);
  }
  checked(fmt&&sz&&sz%fmt.align===0&&sz/fmt.align<=SEC*fmt.hz);
}
// Audio-only WebM/Opus (common MediaRecorder output), no lacing/video. Reject sparse/stretched
// timestamps and bound actual Opus packet sample counts; do not trust a claimed container duration.
function webmInput(d){
  let seen=0,codec='',trackType=0,trackNo=0,trackCount=0,scale=1000000,framesMs=0,declared=null;
  const blocks=[];const v=(p,id)=>{checked(p<d.length&&d[p]);let n=1,h=128;while(!(d[p]&h)){n++;h>>=1;}checked(n<=(id?4:8)&&p+n<=d.length);
    let x=id?d[p]:(d[p]&(h-1)),unknown=!id&&x===h-1;for(let j=1;j<n;j++){x=x*256+d[p+j];unknown&&=d[p+j]===255;}
    checked(unknown||Number.isSafeInteger(x));return {x,n,unknown};};
  const uint=(p,e)=>{checked(e>p&&e-p<=6);let x=0;while(p<e)x=x*256+d[p++];return x;};
  const group=new Set([0x1a45dfa3,0x18538067,0x1549a966,0x1654ae6b,0xae,0x1f43b675,0xa0]);
  function walk(start,end,depth,cl){checked(depth<=24);for(let p=start;p<end;){checked(++seen<=25000);const a=v(p,true);p+=a.n;const b=v(p,false);p+=b.n;
      const id=a.x;checked(!b.unknown||id===0x18538067||id===0x1f43b675);const e=b.unknown?end:p+b.x;checked(e<=end);
      if(group.has(id)){if(id===0xae)trackCount++;walk(p,e,depth+1,id===0x1f43b675?{time:0}:cl);}
      else if(id===0x86){checked(e-p<=12);codec=label(d,p,e-p);}
      else if(id===0x83)trackType=uint(p,e);else if(id===0xd7)trackNo=uint(p,e);
      else if(id===0x2ad7b1)scale=uint(p,e);
      else if(id===0x4489){checked([4,8].includes(e-p));const dv=new DataView(d.buffer,d.byteOffset+p,e-p);declared=e-p===8?dv.getFloat64(0):dv.getFloat32(0);}
      else if(id===0xe7){checked(cl);cl.time=uint(p,e);}
      else if(id===0xa3||id===0xa1){checked(cl);const t=v(p,false);let q=p+t.n;checked(q+4<=e);const rel=(d[q]<<24|d[q+1]<<16)>>16;checked(!(d[q+2]&6));q+=3;
        const toc=d[q],cfg=toc>>3,mode=toc&3;const per=cfg<12?[10,20,40,60][cfg%4]:cfg<16?[10,20][cfg%2]:[2.5,5,10,20][cfg%4];
        if(mode===3)checked(q+1<e);const count=mode===0?1:mode===3?d[q+1]&63:2,ms=count*per;
        checked(count>0&&ms<=120);framesMs+=ms;checked(framesMs<=SEC*1000);blocks.push([t.x,cl.time+rel,ms]);}
      p=e;
    }}
  checked(d[0]===0x1a&&d[1]===0x45&&d[2]===0xdf&&d[3]===0xa3);walk(0,d.length,0,null);
  checked(trackCount===1&&codec==='A_OPUS'&&trackType===2&&trackNo>0&&scale>0&&blocks.length>0);
  if(declared!==null)checked(Number.isFinite(declared)&&declared>0&&declared*scale/1e9<=SEC);
  for(const [track,t,ms] of blocks){const tick=t*scale/1e6;checked(track===trackNo&&tick>=-80&&tick+ms<=SEC*1000+80);}
}
export function encodeShortWav(samples){
  checked(samples.length>0&&samples.length<=MAX);
  const b=new Uint8Array(44+2*samples.length),v=new DataView(b.buffer),put=(p,s)=>{for(const c of s)b[p++]=c.charCodeAt(0);};
  put(0,'RIFF');v.setUint32(4,b.length-8,true);put(8,'WAVE');put(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,RATE,true);v.setUint32(28,RATE*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);put(36,'data');v.setUint32(40,b.length-44,true);
  for(let i=0;i<samples.length;i++){const x=Math.max(-1,Math.min(1,samples[i]||0));v.setInt16(44+2*i,Math.round(x*(x<0?32768:32767)),true);}return b;
}
async function decodeFile(file,w){
  checked(file&&file.size>0&&file.size<=BYTES);const raw=await file.arrayBuffer(),d=new Uint8Array(raw);
  if(label(d,0,4)==='RIFF')wavInput(d);else webmInput(d);
  const ctx=new w.OfflineAudioContext(1,1,RATE), decoded=await ctx.decodeAudioData(raw);
  checked(decoded.sampleRate===RATE&&decoded.length>0&&decoded.length<=MAX&&decoded.numberOfChannels>=1&&decoded.numberOfChannels<=2);
  const mono=new Float32Array(decoded.length);for(let c=0;c<decoded.numberOfChannels;c++){const x=decoded.getChannelData(c);for(let i=0;i<x.length;i++)mono[i]+=x[i]/decoded.numberOfChannels;}return encodeShortWav(mono);
}
const base64=d=>{let s='';for(let i=0;i<d.length;i+=16384)s+=String.fromCharCode(...d.subarray(i,i+16384));return btoa(s);};
const duration=b=>(b.length-44)/2/RATE;
function approvedMode(m){
  if(m?.ok!==true||!Number.isSafeInteger(m.configurationRevision)||m.configurationRevision<1||m.configured!==true||m?.audioSupported!==true||!['mock','remote'].includes(m.provider)||typeof m.audioModel!=='string'||!m.audioModel.trim()||m.audioModel.length>160||/[\x00-\x1f\x7f]/.test(m.audioModel))return null;
  if(m.provider==='remote'&&(typeof m.destination!=='string'||!m.destination.length||m.destination.length>260||!/^[a-z0-9.:[\]-]+$/i.test(m.destination)))return null;
  let route;try{route=publicRoute(m);}catch{return null;}
  return {...route,provider:m.provider,model:m.audioModel,destination:m.destination,revision:m.configurationRevision};
}
const sameMode=(a,b)=>!!a&&!!b&&a.revision===b.revision&&a.model===b.model&&a.destination===b.destination&&a.provider===b.provider&&sameRoute(a,b);
// A separate on-device-only path: it neither sees provider credentials nor calls a SkyPilot endpoint.
function mountLocalDictation(host,doc,w,allowed,otherBusy,renderVoice){
  const $=id=>host.querySelector('#dict-'+id);
  const langs=new Set(['zh-CN','en-US']);
  let checkedLang='',generation=0,job=null,checking=false,checkTimer=0,hasResult=false;
  const selected=()=>$('lang').value, say=s=>{$('status').textContent=s;};
  const open=()=>host.isConnected&&!doc.hidden&&!host.closest('[hidden],[inert],[aria-hidden="true"],details:not([open])');
  // In Chromium's headless shell (observed 140.0.7339.16), native available() terminates the
  // renderer even though all interface checks succeed. It is not an interactive dictation host.
  const headless=/HeadlessChrome\//i.test(w.navigator.userAgent||'');
  const unsupported=()=>headless?'无头浏览器不支持交互式本机听写；不会查询语音包或开启麦克风。仍可直接打字。':'此浏览器未提供可验证的本机听写。仍可直接打字或使用单独的音频转写。';
  const supported=()=>!headless&&!!allowed&&w.isSecureContext&&typeof w.SpeechRecognition==='function'&&typeof w.SpeechRecognition.available==='function';
  const busy=()=>!!job||checking;
  function readyInstance(lang){
    if(!supported()||!langs.has(lang))throw new Error();
    const r=new w.SpeechRecognition();
    // Assignment to an absent web IDL member would create a JS expando, not force local recognition.
    if(!('processLocally' in r))throw new Error();
    r.processLocally=true;r.lang=lang;r.continuous=false;r.interimResults=false;r.maxAlternatives=1;
    if(r.processLocally!==true||r.lang!==lang||typeof r.start!=='function'||typeof r.abort!=='function'||typeof r.stop!=='function')throw new Error();
    return r;
  }
  function render(){
    const has=$('text').value.length>0, available=supported()&&langs.has(selected());
    $('lang').disabled=busy()||has;
    $('check').disabled=!available||busy()||otherBusy()||has;
    $('start').disabled=!available||checkedLang!==selected()||busy()||otherBusy()||has;
    $('stop').disabled=!job||job.stopping;
    $('cancel').disabled=!busy()&&!has&&!checkedLang;
    $('text').readOnly=busy()||!hasResult;
    $('handoff').disabled=!hasResult||busy()||otherBusy()||!$('text').value.trim()||$('text').value.length>8000;
  }
  function resetActive(){
    ++generation;checking=false;w.clearTimeout(checkTimer);
    const j=job;job=null;
    if(j){w.clearTimeout(j.timer);w.clearTimeout(j.grace);
      j.r.onresult=j.r.onstart=j.r.onerror=j.r.onend=null;
      try{j.r.abort();}catch{}
    }
  }
  function clear(){
    resetActive();checkedLang='';hasResult=false;$('text').value='';
    say(!supported()?unsupported():'未开启麦克风。选择语言并检查已安装的本机语音包，不会下载。');
    renderVoice();
  }
  async function check(){
    if(busy()||otherBusy()||$('text').value||!open()||!supported()||!langs.has(selected()))return;
    checkedLang='';const g=++generation, lang=selected();checking=true;
    say('正在检查所选语言的本机语音包；不会开启麦克风或下载。');renderVoice();
    checkTimer=w.setTimeout(()=>{if(g!==generation)return;resetActive();say('无法确认本机语音包，不会启动听写。');renderVoice();},4000);
    try{
      readyInstance(lang);
      const result=await w.SpeechRecognition.available({langs:[lang],processLocally:true});
      if(g!==generation||selected()!==lang||!open())return;
      if(result==='available'){checkedLang=lang;say('所选语言的本机语音包可用。尚未开启麦克风。');}
      else say('未确认此语言已安装可用的本机语音包。不会下载或切换在线识别；仍可打字。');
    }catch{if(g===generation)say('浏览器无法验证本机听写或语音包；不会启动听写或退回在线识别。');}
    finally{if(g===generation){w.clearTimeout(checkTimer);checking=false;renderVoice();}}
  }
  function start(){
    const lang=selected();
    if(busy()||otherBusy()||$('text').value||!open()||!langs.has(lang)||checkedLang!==lang)return;
    let r;try{r=readyInstance(lang);}catch{checkedLang='';say('无法强制本机识别；不会启动听写。');renderVoice();return;}
    const g=++generation,j={r,timer:0,grace:0,stopping:false,finals:new Map()};job=j;
    const current=()=>job===j&&generation===g&&open();
    function finish(msg,keep){
      if(job!==j||g!==generation)return;
      const transcript=keep?[...j.finals.entries()].sort((a,b)=>a[0]-b[0]).map(x=>x[1]).join(lang==='en-US'?' ':'').trim():'';
      resetActive();hasResult=Boolean(transcript);$('text').value=transcript;
      say(transcript?msg+' 文字只在本页，请先核对；尚未发送。':msg+' 没有保留文字；不会自动重试。');renderVoice();
    }
    r.onstart=()=>{if(current())say('● 正在本机听写，麦克风已开启。最长 15 秒；可随时结束或取消。');};
    r.onresult=e=>{if(!current())return;
      const rows=e.results;if(!rows||!Number.isInteger(rows.length)||rows.length>128||!Number.isInteger(e.resultIndex)||e.resultIndex<0)return;
      for(let n=e.resultIndex;n<rows.length;n++){const x=rows[n];if(x?.isFinal!==true)continue;const t=x[0]?.transcript;
        if(typeof t!=='string'||t.length>8000){finish('结果无效或太长。',false);return;}j.finals.set(n,t);}
      if([...j.finals.values()].reduce((a,t)=>a+t.length,0)+Math.max(0,j.finals.size-1)*(lang==='en-US'?1:0)>8000)finish('结果超过 8,000 字符。',false);
    };
    r.onerror=()=>{if(current())finish('本机听写未完成，已关闭麦克风。',false);};
    r.onend=()=>{if(current())finish('本机听写已结束。',true);};
    j.finish=finish;
    // Wall-clock budget starts before permission/engine preparation; no repeat or background capture.
    j.timer=w.setTimeout(()=>finish('已到 15 秒上限，听写已关闭。',true),SEC*1000);
    say('正在请求本机听写，仅使用已安装语音包；可立即取消。');renderVoice();
    try{if(r.processLocally!==true)throw new Error();r.start();}catch{finish('无法启动本机听写。',false);}
  }
  $('lang').onchange=()=>{if(busy()||$('text').value)return;checkedLang='';say(supported()?'请检查所选语言的本机语音包；尚未开启麦克风。':unsupported());renderVoice();};
  $('check').onclick=e=>{if(e.isTrusted)void check();};$('start').onclick=e=>{if(e.isTrusted)start();};
  $('stop').onclick=()=>{const j=job;if(!j||j.stopping)return;j.stopping=true;
    say('正在结束本机听写，等待最后一条结果。');renderVoice();
    j.grace=w.setTimeout(()=>j.finish('本机听写已结束。',true),1000);try{j.r.stop();}catch{j.finish('本机听写已结束。',true);}
  };
  $('cancel').onclick=clear;$('text').oninput=()=>{if($('text').value.length>8000)say('草稿超过 8,000 个 UTF-16 单元，请缩短后再填入 AI。');renderVoice();};
  $('handoff').onclick=e=>{const text=$('text').value;if(!e.isTrusted||!hasResult||busy()||otherBusy()||!text.trim()||text.length>8000)return;
    const accepted=!doc.dispatchEvent(new w.CustomEvent('skypilot:ai-draft',{bubbles:true,cancelable:true,detail:{text,origin:'localDictation'}}));
    say(accepted?'已填入 AI 原文草稿，尚未发送。':'AI 草稿没有接收；本机听写文字仍保留，可手动复制。');
  };
  say(supported()?'未开启麦克风。请选择语言并检查本机语音包。':unsupported());
  return {busy,clear,render};
}
export function mountVoice(host,doc=host.ownerDocument,w=doc.defaultView){
  if(!host||host.dataset.voiceMounted==='true')return;host.dataset.voiceMounted='true';
  // Static markup only: filenames, service identifiers and transcripts never become HTML.
  host.innerHTML=`<h3>语音输入</h3><p>只在你点「开始录音」后开启麦克风，最长 15 秒。也可以选短音频或直接打字。核对之前不会发送音频。</p>
    <div><button type="button" id="voice-record">开始录音</button> <button type="button" id="voice-stop" disabled>停止录音</button></div>
    <p><label for="voice-file">选取本机短音频（WAV / WebM Opus，不超过 15 秒和 1 MiB）</label><br><input type="file" id="voice-file" accept=".wav,.webm,audio/wav,audio/webm"></p>
    <p id="voice-status" role="status" aria-live="polite">麦克风已关闭。尚未选择音频。</p>
    <p id="voice-clip"></p><audio id="voice-audio" aria-label="试听待转写音频" preload="none" controls hidden></audio>
    <div><button type="button" id="voice-preview" disabled>核对转写</button> <button type="button" id="voice-clear" disabled>取消并清空语音面板</button></div>
    <div id="voice-review" hidden><p id="voice-destination"></p><button type="button" id="voice-confirm">确认转写</button> <button type="button" id="voice-cancel">返回，不发送</button></div>
    <p><label for="voice-transcript">文字草稿（可打字，也可修改转写）</label><br><textarea id="voice-transcript" rows="4" placeholder="你的草稿，只保留在这一页"></textarea></p>
    <div id="voice-pending" hidden><label for="voice-result">新转写（未覆盖现有草稿）</label><br><textarea readonly rows="3" id="voice-result"></textarea><br><button type="button" id="voice-append">追加到文字草稿</button></div>
    <button type="button" id="voice-handoff" disabled>填入 AI 助手原文草稿（不发送）</button>
    <section aria-labelledby="dict-heading">
      <h4 id="dict-heading">本机听写（不发送）</h4>
      <p>仅使用浏览器已安装的语言包，不下载、不退回云识别。点击开始才请求麦克风，每次最多 15 秒。</p>
      <label for="dict-lang">听写语言</label> <select id="dict-lang"><option value="">请选择语言</option><option value="zh-CN">中文（简体）</option><option value="en-US">英语（美国）</option></select>
      <button type="button" id="dict-check">检查本机语音包</button>
      <p><button type="button" id="dict-start" disabled>开始本机听写</button> <button type="button" id="dict-stop" disabled>结束并保留文字</button> <button type="button" id="dict-cancel" disabled>取消并清空本机听写</button></p>
      <p id="dict-status" role="status" aria-live="polite"></p>
      <label for="dict-text">本机听写草稿（可修改）</label><br><textarea rows="3" id="dict-text"></textarea><br>
      <button type="button" id="dict-handoff" disabled>将核对后的听写文字填入 AI 原文草稿（不发送）</button>
    </section>`;
  const $=s=>host.querySelector('#voice-'+s), say=s=>{$('status').textContent=s;};
  let dictation=null;
  let generation=0,phase='idle',clip=null,url='',mode=null,controller=null,hardware=null,posted=false,containsMock=false,pendingMock=false;
  const token=doc.querySelector('meta[name="skypilot-session"]')?.content;
  const local=LOOPBACK.has(w.location.hostname)&&['http:','https:'].includes(w.location.protocol)&&token&&token!=='__SKYPILOT_SESSION__';
  const hasMic=()=>Boolean(w.isSecureContext&&w.navigator.mediaDevices?.getUserMedia&&w.AudioContext&&w.AudioWorkletNode);
  const busy=()=>phase!=='idle'||Boolean(dictation?.busy());
  const hasText=()=>Boolean($('transcript').value.trim())&&$('transcript').value.length<=8000;
  // Disabled/hidden controls can lose native keyboard focus to <body>. Give
  // focus back only for the user's own transition, and never steal it if the
  // user moved elsewhere while a local decode or status request was pending.
  const ownsFocus=name=>doc.activeElement===$(name);
  const recoverFocus=(owned,from,next=from)=>{
    const el=$(next);
    if(owned&&(doc.activeElement===doc.body||doc.activeElement===$(from))&&
       !doc.hidden&&el&&!el.disabled&&!el.closest('[hidden],[inert],details:not([open])'))el.focus();
  };
  const reviewText=()=>clip?`待转写：${duration(clip).toFixed(3)} 秒，${clip.length.toLocaleString('zh-CN')} 字节 · 单声道 16 kHz PCM WAV。`:'';
  function render(){
    dictation?.render();
    $('record').disabled=!hasMic()||busy();$('stop').disabled=!['mic-request','record'].includes(phase);
    $('file').disabled=busy();$('preview').disabled=!clip||busy()||!local||!!mode;
    $('review').hidden=!mode;$('confirm').disabled=!mode||busy();$('clip').textContent=reviewText();
    $('clear').disabled=!clip&&!busy()&&!$('transcript').value&&!$('result').value&&!mode;
    $('pending').hidden=!$('result').value;$('handoff').disabled=!hasText()||busy();
  }
  async function post(path,body,signal,revision){
    if(!local)throw new Error('session');
    const headers={'Content-Type':'application/json','X-SkyPilot-Session':token};
    if(path!=='/api/ai/status'){
      if(!Number.isSafeInteger(revision)||revision<1)throw new Error('session');
      headers['X-SkyPilot-AI-Revision']=String(revision);
    }
    const r=await w.fetch(path,{method:'POST',mode:'same-origin',redirect:'error',cache:'no-store',credentials:'omit',headers,body:JSON.stringify(body),signal});
    if(!r.ok)throw new Error('http_'+r.status);const j=await r.json();if(j?.ok!==true)throw new Error('bad_reply');return j;
  }
  function releaseClip(){
    const player=$('audio');player.pause();if(player.hasAttribute('src')){player.removeAttribute('src');player.load();}player.hidden=true;
    if(url){w.URL.revokeObjectURL(url);url='';}clip=null;
  }
  function setClip(b){checked(b.length>44&&b.length<=BYTES);releaseClip();clip=b;url=w.URL.createObjectURL(new Blob([b],{type:'audio/wav'}));$('audio').src=url;$('audio').hidden=false;}
  function stopHardware(h){if(!h||h.closed)return;h.closed=true;w.clearTimeout(h.timer);
    // Release OS handles before asynchronous context shutdown.
    h.stream?.getTracks().forEach(t=>t.stop());if(h.node){h.node.port.onmessage=null;h.node.port.close();try{h.node.disconnect();}catch{}}
    try{h.source?.disconnect();}catch{}if(h.ctx&&h.ctx.state!=='closed')void h.ctx.close().catch(()=>{});
    h.stream=h.source=h.node=h.ctx=null;
  }
  function reset(clearText=true){++generation;controller?.abort();controller=null;stopHardware(hardware);hardware=null;posted=false;mode=null;phase='idle';releaseClip();$('file').value='';$('destination').textContent='';
    if(clearText){$('transcript').value='';$('result').value='';containsMock=pendingMock=false;}render();}
  function clear(){const sent=posted;dictation?.clear();reset();say(sent?'已清空并取消等待。已发送的音频无法撤回；迟到的回复不会显示。':'麦克风已关闭，音频与本页语音草稿已清空。');}
  function finish(){
    if(!['record','mic-request'].includes(phase))return;const h=hardware;stopHardware(h);hardware=null;phase='idle';++generation;
    if(h?.n){const f=new Float32Array(h.n);let p=0;for(const a of h.parts){f.set(a,p);p+=a.length;}setClip(encodeShortWav(f));say('麦克风已关闭。录音仅在本页，可先试听，再核对转写。');}
    else say('麦克风已关闭；没有录到可用音频。可重新录音、选文件或直接打字。');render();
  }
  async function record(){
    if(busy()||!hasMic())return;reset(false);const g=generation,h={n:0,parts:[],closed:false};hardware=h;phase='mic-request';say('正在请求麦克风；可点「停止录音」取消。');render();
    try{
      // Create/resume the audio context during the click activation, before permission UI delays.
      h.ctx=new w.AudioContext({sampleRate:RATE});const resumed=h.ctx.resume();void resumed.catch(()=>{});
      const stream=await w.navigator.mediaDevices.getUserMedia({audio:{channelCount:1},video:false});
      if(g!==generation||h.closed){stream.getTracks().forEach(t=>t.stop());return;}
      h.stream=stream;h.timer=w.setTimeout(finish,SEC*1000);
      for(const t of stream.getTracks())t.addEventListener('ended',()=>{if(g===generation)finish();},{once:true});
      say('● 麦克风已开启，正在准备录音。');await resumed;if(g!==generation)return;
      checked(h.ctx.sampleRate===RATE&&h.ctx.audioWorklet);await h.ctx.audioWorklet.addModule(import.meta.url);if(g!==generation)return;
      h.source=h.ctx.createMediaStreamSource(stream);h.node=new w.AudioWorkletNode(h.ctx,'skypilot-short-capture',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1],channelCount:1,channelCountMode:'explicit'});
      h.node.port.onmessage=e=>{if(g!==generation||phase!=='record'||!(e.data instanceof Float32Array))return;
        const a=e.data.subarray(0,MAX-h.n);if(a.length){h.parts.push(a);h.n+=a.length;}if(h.n>=MAX)finish();};
      h.node.onprocessorerror=()=>{if(g===generation){reset(false);say('录音组件出错，麦克风已关闭。可选本机短音频或打字。');}};
      h.source.connect(h.node);h.node.connect(h.ctx.destination);phase='record';say('● 正在录音，麦克风已开启。点「停止录音」结束，最长 15 秒。');render();
    }catch{if(g!==generation)return;reset(false);say('无法录音，麦克风已关闭。请检查浏览器权限，或选本机短音频、直接打字。');}
  }
  async function takeFile(){
    const f=$('file').files?.[0];if(!f||busy())return;const owned=ownsFocus('file');reset(false);const g=generation;phase='decode';say('正在本机读取并转换短音频，不会联网。');render();
    try{const b=await decodeFile(f,w);if(g!==generation)return;setClip(b);say('短音频已在本机准备好。可以试听；尚未发送。');}
    catch{if(g!==generation)return;say('未使用这个文件。请选择不超过 15 秒、1 MiB 的普通 WAV 或单轨 WebM Opus 音频，也可直接打字。');}
    finally{if(g===generation){phase='idle';render();recoverFocus(owned,'file');}}
  }
  function begin(p){phase=p;controller=new AbortController();const c=controller,g=++generation;const timer=w.setTimeout(()=>c.abort(),p==='status'?10000:45000);render();return {c,g,timer};}
  function end(job){w.clearTimeout(job.timer);if(job.g===generation){controller=null;phase='idle';posted=false;render();}}
  async function review(){
    if(!clip||busy()||mode||!local)return;const owned=ownsFocus('preview');const job=begin('status');say('正在查本机模型配置；没有发送音频。');
    try{const result=await post('/api/ai/status',{},job.c.signal);if(job.g!==generation)return;mode=approvedMode(result);
      if(!mode){say('当前服务没有可用的语音转写模型。音频未发送；仍可试听或直接打字。');return;}
      const dest=mode.provider==='remote'?`音频转写（独立于文字协议 ${protocolLabel(mode.protocol)}） · ${mode.audioUrl} · 模型 ${mode.model}。确认后会将这段音频交给该服务，无法撤回。`:`本机模拟，模型 ${mode.model}。只返回模拟文字，不是对录音的真实识别。`;
      $('destination').textContent=reviewText()+' 接收方：'+dest;$('confirm').textContent=mode.provider==='remote'?'确认发送音频转写':'确认运行本机模拟';say('请先核对时长、大小和接收方。音频尚未发送。');
    }catch{if(job.g===generation)say('无法确认转写目标，音频没有发送。可直接打字或重新核对。');}
    finally{end(job);if(job.g===generation)recoverFocus(owned,'preview',mode?'confirm':'preview');}
  }
  async function submit(){
    if(busy()||!mode||!clip)return;const owned=ownsFocus('confirm'),m=mode;let next='preview';mode=null;const job=begin('send');$('destination').textContent='';say('正在复核接收方；音频尚未发送。');
    try{
      const fresh=await post('/api/ai/status',{},job.c.signal);if(job.g!==generation)return;
      if(Number.isSafeInteger(fresh.configurationRevision)&&fresh.configurationRevision!==m.revision){announceChange();return;}
      const current=approvedMode(fresh);
      if(!sameMode(m,current)){
        announceChange();return;
      }
      posted=true;say(m.provider==='mock'?'正在本机模拟转写，不会连接在线服务。':'正在等待已确认的服务转写。可取消等待，已发送的音频无法撤回。');
      const j=await post('/api/ai/transcribe',{mime:'audio/wav',base64:base64(clip)},job.c.signal,m.revision);if(job.g!==generation)return;
      checked(j.provider===m.provider&&typeof j.text==='string'&&j.text.trim()&&j.text.length<=8000);
      const after=approvedMode(await post('/api/ai/status',{},job.c.signal));if(job.g!==generation)return;
      if(!sameMode(m,after)){announceChange();return;}
      const target=$('transcript');if(target.value||$('result').value){pendingMock=m.provider==='mock';$('result').value=j.text;next='result';say('新转写已单独显示，没有覆盖现有草稿。可以手动追加。');}
      else{containsMock=m.provider==='mock';target.value=j.text;next='transcript';say(m.provider==='mock'?'已收到本机模拟文字，可编辑；未填入或发送给 AI。':'转写完成，可编辑；未填入或发送给 AI。');}
    }catch(e){if(job.g===generation&&e?.message==='http_409'){announceChange();return;}if(job.g===generation)say(({http_413:'服务拒绝了音频大小。',http_429:'服务繁忙。',http_503:'服务未配置可用的转写模型。'}[e.message]||'未获得有效转写。')+' 不会自动重试，可直接打字。');}
    finally{end(job);if(job.g===generation)recoverFocus(owned,'confirm',next);}
  }
  $('record').onclick=e=>{if(e.isTrusted)void record();};$('stop').onclick=finish;$('file').onchange=takeFile;$('clear').onclick=clear;$('preview').onclick=review;$('confirm').onclick=e=>{if(e.isTrusted)void submit();};
  $('cancel').onclick=()=>{mode=null;$('destination').textContent='';say('已返回，音频没有发送。');render();$('preview').focus();};
  $('transcript').oninput=()=>{if(!$('transcript').value)containsMock=false;render();if($('transcript').value.length>8000)say('草稿超过 8,000 个 UTF-16 单元，请缩短后再填入 AI。没有截断。');};
  $('append').onclick=()=>{const b=$('result');if(!b.value)return;const t=$('transcript');t.value+=(t.value?'\n':'')+b.value;containsMock||=pendingMock;pendingMock=false;b.value='';say('转写已追加到本页文字草稿；尚未发送。');render();t.focus();};
  $('handoff').onclick=e=>{if(!e.isTrusted||!hasText()||busy())return;const accepted=!doc.dispatchEvent(new w.CustomEvent('skypilot:ai-draft',{bubbles:true,cancelable:true,detail:{text:$('transcript').value,origin:containsMock?'mockSpeech':'speech'}}));
    say(accepted?'已填入 AI 助手原文草稿，尚未发送。':'AI 助手没有接收，可能已有内容。原文未替换，可手动复制。');};
  const announceChange=()=>doc.dispatchEvent(new Event('skypilot:provider-changed'));
  doc.addEventListener('skypilot:provider-changed',()=>{clear();say('转写配置已变化；麦克风已关闭，旧音频、草稿和回复已清空。请重新选择并核对。');});
  doc.addEventListener('skypilot:stop',clear);w.addEventListener('pagehide',clear);doc.addEventListener('visibilitychange',()=>{if(doc.hidden)clear();});
  const parents=[];for(let el=host;el;el=el.parentElement)parents.push(el);
  const clearIfClosed=()=>{if(!host.isConnected||host.closest('[hidden],[inert],[aria-hidden="true"],details:not([open])'))clear();};
  const watcher=new w.MutationObserver(clearIfClosed);for(const el of parents)watcher.observe(el,{childList:true,attributes:true,attributeFilter:['hidden','aria-hidden','inert','open']});
  dictation=mountLocalDictation(host,doc,w,local,()=>phase!=='idle'||!!mode,render);
  if(!hasMic())say('此浏览器未提供麦克风录音。仍可选本机短音频或直接打字。');render();
}
if(typeof document!=='undefined'){
  const here=()=>document.getElementById('core-voice');if(here())mountVoice(here());else{const obs=new MutationObserver(()=>{if(here()){obs.disconnect();mountVoice(here());}});obs.observe(document.documentElement,{childList:true,subtree:true});}
}
