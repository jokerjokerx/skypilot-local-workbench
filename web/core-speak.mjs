// Opt-in playback for four explicitly identified outputs. Never enumerate or send page contents.
const mounted = new WeakMap();
const SOURCES = [
  ['ai-output', 'AI 建议'], ['cv-output', '识图建议'],
  ['voice-transcript', '语音文字草稿'], ['voice-result', '新转写']
];
const LIMIT = 2000;
const RATES = ['0.85','1','1.15'];
const tidy = s => typeof s === 'string' && s.length > 0 && s.length <= 180 && !/[\u0000-\u001f\u007f]/u.test(s);
const idOf = v => JSON.stringify([v.voiceURI, v.lang, v.name]);
function localVoices(synth) {
  try {
    const all = Array.from(synth.getVoices()).filter(v =>
      v?.localService === true && tidy(v.voiceURI) && tidy(v.name) &&
      typeof v.lang === 'string' && /^[a-z]{2,8}(?:-[a-z0-9]{1,8}){0,5}$/i.test(v.lang));
    const counts = new Map();
    for (const v of all) counts.set(idOf(v), (counts.get(idOf(v)) || 0) + 1);
    return all.filter(v => counts.get(idOf(v)) === 1);
  } catch { return []; }
}
// Some engines parse SSML. Fullwidth brackets cannot be interpreted as SSML or remote audio tags.
// Review and speak the SAME plain-text representation; never silently cut the user's text.
const spokenForm = s => s.replace(/</g, '＜').replace(/>/g, '＞');
function textOf(n) { return n.tagName === 'TEXTAREA' ? n.value : n.textContent; }
function shown(n) { return n.isConnected && !n.closest('[hidden],[inert],[aria-hidden="true"],details:not([open])') && n.getClientRects().length > 0; }

export function mountCoreSpeak(doc = document) {
  if (mounted.has(doc)) return mounted.get(doc);
  const w = doc.defaultView;
  const local = w?.isSecureContext && w.top === w.self &&
    ['localhost','127.0.0.1','[::1]'].includes(w.location.hostname) &&
    ['http:','https:'].includes(w.location.protocol);
  const synth = local ? w.speechSynthesis : null;
  const supported = !!(synth && typeof synth.getVoices === 'function' && typeof synth.speak === 'function' &&
    typeof synth.cancel === 'function' && typeof w.SpeechSynthesisUtterance === 'function');
  const registry = new Map();
  const create = (type, txt = '') => { const n=doc.createElement(type);n.textContent=txt;return n; };
  const button = txt => { const n=create('button',txt); n.type='button';n.className='button button-secondary';return n; };
  let active = null;

  // No synthesis queue is used; generation and current source are checked before and after playback.
  function finish(message='', focus=false, cancel=true) {
    if (!active) return;
    const a = active; active = null;
    w.clearInterval(a.timer);
    if (a.utter) {
      a.utter.onend = a.utter.onerror = a.utter.onstart = null;
      if (cancel) { try { synth.cancel(); } catch {} }
      a.utter = null;
    }
    a.original='';a.voices=[];a.key=null;
    a.preview.textContent='';a.body.replaceChildren();a.body.hidden=true;
    a.status.textContent=message;
    a.open.disabled=false;
    if(focus && shown(a.open))a.open.focus();
  }
  function intact(a) {
    return active===a && !doc.hidden && shown(a.source) && doc.getElementById(a.source.id)===a.source &&
      a.source.nextElementSibling===a.box && textOf(a.source)===a.original &&
      (a.source.id!=='cv-output' || doc.getElementById('cv-checked')?.checked===true);
  }
  function guard(a) {
    if (active===a && a.started && w.performance.now()-a.started>300000) {finish('本次朗读已超时并停止。');return false;}
    if (intact(a)) return true;
    if (active===a) finish('来源已变更或已关闭，朗读已取消。');
    return false;
  }
  function fillVoices(a, preserve=false) {
    if(!guard(a))return;
    const old=a.key;
    a.voices=localVoices(synth);
    if(a.utter){
      if(!a.voices.some(v=>idOf(v)===old)) finish('所选本地语音已不可用，朗读已停止。');
      return;
    }
    a.select.replaceChildren();a.key=null;
    a.voices.forEach((v,i)=>{const o=create('option',v.name+' · '+v.lang);o.value=String(i);a.select.append(o);});
    let i=preserve && old ? a.voices.findIndex(v=>idOf(v)===old) : a.voices.findIndex(v=>/^zh(?:-|$)/i.test(v.lang));
    if(i<0 && !(preserve && old)) i=a.voices.length?0:-1;
    a.select.selectedIndex=i;
    if(i>=0) a.key=idOf(a.voices[i]);
    a.select.disabled=!a.voices.length;a.start.disabled=!a.key;
    a.status.textContent=!a.voices.length?'此浏览器没有报告可用的本机语音；不会使用在线声音。':!a.key?'原选语音已变更，请重新选择本机声音。':'请核对下方文字和声音，再开始朗读。声音会从当前设备播放。';
  }
  function review(row) {
    finish();
    const {source,status,open,body}=row;
    if(!shown(source)||doc.hidden)return;
    if(!supported){status.textContent='此浏览器不支持可核验的本机朗读。不会连接在线语音服务。';return;}
    if(source.id==='cv-output' && doc.getElementById('cv-checked')?.checked!==true){
      status.textContent='请先勾选「我已核对这份建议」，再朗读。';return;
    }
    const original=textOf(source);
    if(!original?.trim()){status.textContent='当前没有可朗读的文字。';return;}
    if(original.length>LIMIT){status.textContent='超过 2,000 个 UTF-16 单元；不会截断朗读。请将所需段落复制到语音文字草稿并缩短。';return;}
    const preview=create('pre',spokenForm(original));preview.className='speak-preview';preview.tabIndex=0;preview.setAttribute('aria-label','实际将朗读的文字');
    const headline=create('p','待朗读：'+row.label+'。只使用浏览器标明的本机声音；不会自动播放。'+(preview.textContent!==original?' 尖括号已变为全角，按纯文字朗读。':''));
    const sl=create('label','本机声音 '),select=create('select');sl.append(select);
    const rl=create('label',' 语速 '),rate=create('select');RATES.forEach(r=>{const o=create('option',r+'×');o.value=r;rate.append(o);});rate.value='1';rl.append(rate);
    const start=button('核对无误，开始朗读'),stop=button('取消 / 停止朗读');
    start.dataset.speakStart='';stop.dataset.speakStop='';
    body.replaceChildren(headline,preview,sl,rl,start,stop);body.hidden=false;open.disabled=true;
    const a=active={...row,preview,select,rate,original,start,stop,utter:null,timer:null,voices:[],key:null};
    fillVoices(a);if (active!==a)return;
    select.onchange=()=>{const v=a.voices[select.selectedIndex];a.key=v?idOf(v):null;start.disabled=!a.key;};
    stop.onclick=e=>{if(e.isTrusted && active===a)finish('已停止，本次朗读预览已清除。',true);};
    start.onclick=e=>{
      if(!e.isTrusted || a.utter || !guard(a) || !a.key || !RATES.includes(rate.value))return;
      const voice=localVoices(synth).find(v=>idOf(v)===a.key);
      if(!voice){fillVoices(a,true);return;}
      if(synth.pending||synth.speaking){status.textContent='设备正在朗读其他内容；未加入队列。请稍后再试。';return;}
      let u;
      try{
        u=new w.SpeechSynthesisUtterance(spokenForm(a.original));
        u.voice=voice;u.lang=voice.lang;u.rate=Number(rate.value);u.pitch=1;u.volume=1;
        if(!u.voice||u.voice.localService!==true||idOf(u.voice)!==a.key)throw Error();
        a.utter=u;a.started=w.performance.now();start.disabled=select.disabled=rate.disabled=true;
        u.onstart=()=>{if(guard(a))status.textContent='正在使用所选本机声音朗读，可随时停止。';};
        u.onend=()=>{if(guard(a))finish('本机语音引擎已结束朗读。',true,false);};
        u.onerror=()=>{if(guard(a))finish('本机语音引擎未完成朗读。没有切换到在线声音。',true,false);};
        status.textContent='已交给本机语音引擎，可随时停止。';synth.speak(u);
      }catch{if(active===a)finish('未能使用所选本机声音，不会改用其他服务。',true);}
    };
    a.timer=w.setInterval(()=>guard(a),300);
    preview.focus();
  }
  function install(){
    for(const [id,label] of SOURCES){
      const source=doc.getElementById(id),previous=registry.get(id);
      if(previous && (previous.source!==source||!previous.box.isConnected)){
        if(active?.source===previous.source)finish();previous.box.remove();registry.delete(id);
      }
      if(!source || registry.has(id))continue;
      const box=create('div');box.className='speak-tools';box.dataset.speakFor=id;
      const open=button('朗读这段');open.setAttribute('aria-label','朗读这段：'+label);
      const body=create('div');body.hidden=true;
      const status=create('p');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
      box.append(open,body,status);source.after(box);
      const row={source,box,open,body,status,label};registry.set(id,row);
      open.onclick=e=>{if(e.isTrusted)review(row);};
    }
    if(active)guard(active);
  }
  function reset(){finish();for(const row of registry.values())row.status.textContent='';}
  const observe=new w.MutationObserver(install);
  observe.observe(doc.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['open','hidden','inert','aria-hidden']});
  install();
  const relevant = e=>{if(active && (e.target===active.source || e.target?.id==='cv-checked'))guard(active);};
  const onVoices=()=>{if(active)fillVoices(active,true);};
  const onHidden=()=>{if(doc.hidden)reset();};
  doc.addEventListener('input',relevant);doc.addEventListener('change',relevant);doc.addEventListener('skypilot:stop',reset);doc.addEventListener('skypilot:provider-changed',reset);
  w.addEventListener('pagehide',reset);doc.addEventListener('visibilitychange',onHidden);
  synth?.addEventListener?.('voiceschanged',onVoices);
  const result={reset};mounted.set(doc,result);return result;
}
if(typeof document!=='undefined')mountCoreSpeak(document);
