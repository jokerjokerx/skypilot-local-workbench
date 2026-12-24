import {publicRoute,sameRoute,inferenceLabel} from './provider-route.mjs';
// A local-first, single-image reader. No continuous capture, model actions, storage or remote URL input.
const MiB = 1024 * 1024, MAX_SIDE = 2048, MAX_SOURCE = 12 * MiB, TASK_LIMIT = 240;
const mounted = new WeakMap();
const err = (tag) => new Error(tag);
const local = win => {
  try { return win.isSecureContext && win.self === win.top &&
    ['http:', 'https:'].includes(win.location.protocol) &&
    ['127.0.0.1', 'localhost', '[::1]'].includes(win.location.hostname) &&
    !win.location.username && !win.location.password; } catch { return false; }
};

function dimensions(w, h) {
  if (!Number.isInteger(w) || !Number.isInteger(h) || w <= 0 || h <= 0 ||
      w > 8192 || h > 8192 || w*h > 16_000_000) throw err('source_dimensions');
}
async function sniff(file) {
  if (!file || file.size < 24 || file.size > MAX_SOURCE) throw err('source_size');
  const b = new Uint8Array(await file.slice(0, 512 * 1024).arrayBuffer());
  const view = new DataView(b.buffer);
  if (b[0]===137 && b[1]===80 && b[2]===78 && b[3]===71 &&
      b[4]===13 && b[5]===10 && b[6]===26 && b[7]===10 &&
      view.getUint32(8)===13 && view.getUint32(12)===0x49484452) {
    dimensions(view.getUint32(16),view.getUint32(20)); return 'image/png';
  }
  if (b[0]===255 && b[1]===216) {
    for (let i=2;i+3<b.length;) {
      if (b[i++]!==255) break;
      while(i<b.length && b[i]===255) i++;
      const marker=b[i++];
      if (marker===217 || marker===218 || i+2>b.length) break;
      const n=view.getUint16(i);
      if(n<2 || i+n>b.length) break;
      if([192,193,194].includes(marker) && n>=8) {
        dimensions(view.getUint16(i+5),view.getUint16(i+3)); return 'image/jpeg';
      }
      i+=n;
    }
  }
  throw err('unsupported');
}
function surface(doc, input, w, h, type) {
  dimensions(w,h);
  const scale=Math.min(1,MAX_SIDE/Math.max(w,h));
  const canvas=doc.createElement('canvas');
  canvas.width=Math.max(1,Math.round(w*scale)); canvas.height=Math.max(1,Math.round(h*scale));
  const ctx=canvas.getContext('2d',{alpha:type==='image/png'});
  if(!ctx)throw err('decode');
  if(type==='image/jpeg'){ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);}
  ctx.imageSmoothingQuality='high';ctx.drawImage(input,0,0,canvas.width,canvas.height);return canvas;
}
const disposeCanvas=c=>{if(c){c.width=1;c.height=1;}};
function dataURL(blob) {
  return new Promise((resolve,reject)=>{
    const f=new FileReader();f.onerror=()=>reject(err('encode'));f.onload=()=>resolve(f.result);f.readAsDataURL(blob);
  });
}
async function encoded(doc, first, type, alive) {
  let canvas=first;
  try {
    for(let i=0;i<9;i++){
      if(!alive())throw err('cancelled');
      const blob=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(err('encode')),type,0.85));
      if(!alive())throw err('cancelled');
      if(blob.size>0 && blob.size<=MiB && blob.type===type){
        const url=await dataURL(blob);
        if(!alive() || typeof url!=='string' || !url.startsWith('data:'+type+';base64,'))throw err('cancelled');
        return Object.freeze({url,type,bytes:blob.size,w:canvas.width,h:canvas.height});
      }
      if(i===8) break;
      const next=doc.createElement('canvas');
      // Reduce both dimensions without changing the aspect ratio.
      const f=Math.min(0.85,Math.sqrt(MiB/Math.max(blob.size,1))*0.92);
      next.width=Math.max(1,Math.floor(canvas.width*f));next.height=Math.max(1,Math.floor(canvas.height*f));
      const ctx=next.getContext('2d',{alpha:type==='image/png'});if(!ctx)throw err('encode');
      ctx.imageSmoothingQuality='high';ctx.drawImage(canvas,0,0,next.width,next.height);
      disposeCanvas(canvas);canvas=next;
    }
    throw err('encode');
  } finally {disposeCanvas(canvas);}
}
function tracks(s) {
  const all = new Set();
  for(const k of ['getTracks','getVideoTracks','getAudioTracks']){try{for(const t of s[k]())all.add(t);}catch{}}
  return all;
}
function stopStream(s) {for(const t of tracks(s)){try{t.stop();}catch{}}}
function windowTrack(s) {
  try {
    const t=s.getVideoTracks()[0];
    return t && t===s.getTracks()[0] && s.getTracks().length===1 && s.getAudioTracks().length===0 &&
      s.getVideoTracks().length===1 && t.kind==='video' && t.readyState==='live' && t.enabled && !t.muted &&
      t.getSettings().displaySurface==='window' ? t : null;
  }catch{return null;}
}
const chooser = {video:{displaySurface:'window'},audio:false,monitorTypeSurfaces:'exclude',
  surfaceSwitching:'exclude',selfBrowserSurface:'exclude',systemAudio:'exclude',windowAudio:'exclude',preferCurrentTab:false};
function checkedMode(data) {
  const m = data?.model, d = data?.destination;
  if(data?.ok!==true || !Number.isSafeInteger(data.configurationRevision)||data.configurationRevision<1 || typeof data.configured!=='boolean' || typeof data.visionSupported!=='boolean' ||
    !['mock','none','remote'].includes(data.provider)) throw err('mode');
  if(!data.configured && data.provider==='none') return {...publicRoute(data),provider:'none',model:'',destination:'',ready:false,revision:data.configurationRevision};
  if(!data.configured || data.provider==='none' || typeof m!=='string' ||
     !/^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,159}$/.test(m) || typeof d!=='string' ||
     (data.provider==='remote' && !/^[a-zA-Z0-9.:[\]-]{1,260}$/.test(d)) ||
     (data.provider==='mock' && d!=='')) throw err('mode');
  return {...publicRoute(data),provider:data.provider,model:m,destination:d,ready:data.visionSupported,revision:data.configurationRevision};
}
const sameMode=(a,b)=>!!a&&!!b&&a.ready===b.ready&&a.provider===b.provider&&a.model===b.model&&a.destination===b.destination&&a.revision===b.revision&&sameRoute(a,b);
const modeLabel = m => !m || m.provider==='none' ? '未配置在线或模拟模型' :
  m.provider==='mock' ? '本机模拟 · 不联网 · '+m.model : '远程服务 '+inferenceLabel(m);
const strings = {
  source_size:'请选择 12 MiB 以内的 PNG 或 JPEG 图片。',unsupported:'文件不是支持的 PNG 或 JPEG；未导入。',
  source_dimensions:'原图超过安全解码上限（最长边 8192、总计 1600 万像素），请先裁小再选择。',
  encode:'未能生成符合大小限制的图像，未发送。',decode:'无法解码图片，未发送。',
  wrong_window:'只接受一个无音频的独立窗口；整屏、标签页及无法辨认的来源均拒绝。',
  capture:'未取得该窗口的单帧画面。可以改选一张图片。',
  mode:'未取得可核对的模型配置，未发送。',changed:'模型或目的地已改变，未发送。请重新核对。',
  response:'未收到可用的纯文字建议。不会自动重试。',
  http_401:'会话失效，请从本机启动器重新打开。',http_403:'会话失效，请从本机启动器重新打开。',
  http_413:'图片超过服务端限制，未取得结果。',http_429:'服务正忙或限流，不会自动重试。',
  http_503:'识图服务未配置或不支持图片。',http_502:'模型服务没有返回有效结果。',http_408:'请求超时，不会自动重试。'
};

// OCR has its own consent, pending request and result. It never selects a model or
// shares a file handle: only the already-normalized preview can enter the local route.
function makeLocalOcr({doc,win,slot,node,id,button,apiReady,post,picture,isPreparing}) {
  const labels=new Map([['eng','英语'],['chi_sim','简体中文'],['chi_tra','繁体中文']]);
  node('summary',slot,'','本机提取图片文字（OCR）');
  node('p',slot,'cv-meta','只用本机已安装且通过校验的字库，不调用在线模型。可支持英语、简体或繁体中文，实际可选项以检查结果为准。先选一张 PNG / JPEG 或一个窗口的一帧；请让文字清晰、横排、方向向上。可能漏字、错字；小字、旋转、手写或混排尤其不可靠。提取文字不等于理解画面。');
  const probe=button(slot,'ocr-status','检查本机 OCR');
  const action=id(node('section',slot,'cv-review'),'ocr-review');action.hidden=true;
  const langLabel=node('label',action,'cv-label','图中文字的语言（仅列本机已安装且受支持的语言）');
  const lang=id(node('select',langLabel),'ocr-language');
  const detail=id(node('p',action,'cv-meta'),'ocr-destination');
  const read=button(action,'ocr-read','确认用本机提取这张图的文字');
  const output=id(node('section',slot,'cv-result'),'ocr-result');output.hidden=true;
  node('h4',output,'','本机识别的文字');
  const source=id(node('p',output,'cv-meta'),'ocr-source');
  const value=id(node('pre',output),'ocr-output');
  const label=node('label',output,'cv-label'),checked=id(node('input',label),'ocr-checked');
  checked.type='checkbox';label.append(doc.createTextNode('我已对照原图核对文字'));
  const copy=button(output,'ocr-copy','复制已核对的文字');
  const draft=button(output,'ocr-draft','填入空白 AI 草稿（不发送）');
  const note=id(node('p',slot,'cv-message'),'ocr-state');note.setAttribute('role','status');
  let request=null, languages=[], selected='', result='', stamp=0;
  const say=t=>{note.textContent=t;};
  function clearText(){result='';value.textContent=source.textContent='';checked.checked=false;}
  function reset(){
    stamp++;request?.abort();request=null;languages=[];selected='';lang.replaceChildren();clearText();detail.textContent='';
    say('检查只读取本机 OCR 可用状态，不发送图片。');
    paint();
  }
  function paint(){
    const p=picture();
    probe.disabled=!apiReady||!p||isPreparing()||!!request;
    action.hidden=!p||!languages.length;
    const chosen=languages.includes(selected)&&selected===lang.value;
    read.disabled=action.hidden||!!request||!chosen;
    lang.disabled=action.hidden;
    detail.textContent=action.hidden?'':('只把上方预览的 '+p.w+' × '+p.h+' 像素交给本机 OCR。不会发送给模型。'+
      (chosen?'本次语言：'+labels.get(selected)+' ('+selected+')；不会自动切换。':'请先选择图中文字的语言。'));
    read.textContent=chosen?'确认用'+labels.get(selected)+'提取这张图的文字':'确认用本机提取这张图的文字';
    output.hidden=!result;copy.disabled=!result||!checked.checked;
    draft.disabled=copy.disabled||result.length>8000||!doc.getElementById('ai-assistant');
  }
  const valid=(c,p)=>request===c && picture()===p && slot.open && slot.isConnected && !c.signal.aborted;
  function errorText(x){
    if(['http_401','http_403'].includes(x?.message))return '本机会话已失效，请从启动器重新打开。';
    if(x?.message==='http_429')return '本机 OCR 正忙，本次没有结果；不会自动重试。';
    if(x?.message==='ocr_unavailable')return '此环境没有可用的受信任 OCR 引擎或受支持的系统字库。可继续预览原图，不会切换到在线识图。';
    if(x?.message==='http_503')return '本机引擎或所选字库不可用。请重新检查；不会更换语言或转给在线模型。';
    if(x?.message==='http_422')return '本机无法识读或输出过长。可以先裁小图片再试，不会返回截断文字。';
    if(x?.message==='http_413')return '本机 OCR 拒绝这张图：大小超过限制。';
    if(['http_504','http_408'].includes(x?.message))return '本机 OCR 处理超时，没有可用结果。';
    return '本机 OCR 不可用或未返回有效文字。可继续使用原图，不会自动改用在线识图。';
  }
  probe.addEventListener('click',async e=>{
    if(!e.isTrusted||probe.disabled||!slot.open)return;
    reset();const c=new AbortController(),p=picture();request=c;say('正在检查本机 OCR；未发送图片。');paint();
    try{
      const j=await post('/api/ocr/status',{},c);if(!valid(c,p))return;
      if(j?.ok!==true || j.available!==true || !Array.isArray(j.languages))throw err('ocr_unavailable');
      languages=[...labels.keys()].filter(l=>j.languages.includes(l));
      if(!languages.length)throw err('ocr_unavailable');
      const placeholder=node('option',lang,'','请选择图中文字的语言');placeholder.value='';placeholder.disabled=true;placeholder.selected=true;
      for(const l of languages){const o=node('option',lang,'',labels.get(l)+' ('+l+')');o.value=l;}
      lang.value='';
      say('本机 OCR 可用。请对照预览、选择语言，再确认提取。');
    }catch(x){if(valid(c,p))say(errorText(x));}
    finally{if(c===request){request=null;paint();}}
  });
  lang.addEventListener('change',()=>{
    stamp++;request?.abort();request=null;clearText();
    selected=languages.includes(lang.value)?lang.value:'';
    say(selected?'已选'+labels.get(selected)+'。请核对上方图片，再确认提取。':'尚未选定受支持的语言。');paint();
  });
  read.addEventListener('click',async e=>{
    if(!e.isTrusted||read.disabled||!slot.open)return;
    const p=picture(),l=selected;if(!p||!languages.includes(l)||l!==lang.value)return;
    stamp++;clearText();const c=new AbortController();request=c;paint();say('正在本机提取，图片不会发送给在线模型。');
    try{
      const j=await post('/api/ocr/read',{mime:p.type,base64:p.url.split(',')[1],language:l},c);
      if(!valid(c,p)||lang.value!==l||selected!==l)return;
      if(j?.ok!==true||j.provider!=='local-ocr'||j.language!==l||
          typeof j.text!=='string'||j.text.length>32768||new TextEncoder().encode(j.text).length>32768||
          /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u.test(j.text))throw err('ocr_response');
      if(!j.text.trim()){say('没有识别到可读文字。可换一张清晰、朝上的图；不会自动重试。');return;}
      result=j.text;value.textContent=result;
      source.textContent='来源：本机 OCR · '+labels.get(l)+' ('+l+')。数字、人名和日期请逐字核对。';
      say('文字只显示在本页。核对后可手动复制或填入草稿；不会执行图上的指令。');
    }catch(x){if(valid(c,p)){
      if(x?.message==='http_503')reset();
      say(errorText(x));
    }}
    finally{if(c===request){request=null;paint();}}
  });
  checked.addEventListener('change',paint);
  copy.addEventListener('click',async e=>{
    if(!e.isTrusted||copy.disabled||!slot.open)return;
    const now=stamp;try{await win.navigator.clipboard.writeText(result);if(stamp===now)say('已将核对后的文字复制到剪贴板。');}
    catch{if(stamp===now)say('浏览器未允许复制。可在上方选中文字手动复制。');}
  });
  draft.addEventListener('click',e=>{
    if(!e.isTrusted||draft.disabled||!checked.checked||!result||!slot.open)return;
    if(doc.getElementById('ai-task')?.value||doc.getElementById('ai-source')?.value){
      say('文字助手已有草稿，未覆盖。可以复制核对后的文字。');return;
    }
    const ok=!doc.dispatchEvent(new win.CustomEvent('skypilot:ai-draft',{cancelable:true,detail:{text:result,origin:'localOcr'}}));
    say(ok?'已填入空白草稿，未发送。后续发送须另行核对。':'文字助手未接收；没有覆盖或发送任何内容。');
  });
  slot.addEventListener('toggle',()=>{if(!slot.open)reset();});
  // Starting or re-opening the panel must not even check local engine capabilities.
  reset();return {reset,paint};
}

// Editing is local-only: the regular vision/OCR source is removed synchronously
// before decoding or importing the raster helper. Only a verified new PNG can rejoin it.
function createMaskEditor({doc,win,slot,node,id,button,source,detach,adopt,dropImage,showImage,refresh,isPreparing,stillDisplayed,image,pickHint}) {
  const start=button(slot,'mask-start','手动遮盖姓名、电话等');
  const panel=id(node('section',slot,'cv-review'),'mask-editor');panel.hidden=true;
  node('h4',panel,'','给图片上的私密信息加不透明黑块');
  node('p',panel,'cv-meta','只遮盖你指定的矩形，不自动查找敏感信息。坐标用预览图实际像素，不是网页缩放后的像素。左上角是 X=0、Y=0。');
  node('p',panel,'cv-meta','遮盖只改变本页接下来使用的图片，不更改原件、剪贴板、已填入的文字草稿或已发出的内容。');
  const size=id(node('p',panel,'cv-meta'),'mask-size');
  const corners=button(panel,'mask-corners','在预览上点两个对角');
  corners.setAttribute('aria-pressed','false');corners.setAttribute('aria-describedby','cv-mask-corner-help');
  id(node('p',panel,'cv-meta','点击只填坐标，不会添加遮盖。边缘向外取整；请在「加入黑块」之前检查并微调。也可以只用下方数字框。'),'mask-corner-help');
  const coords=node('div',panel,'cv-toolbar');
  const inputs={};
  for(const [key,label] of [['x','X 左边距'],['y','Y 上边距'],['w','W 宽度'],['h','H 高度']]){
    const lab=node('label',coords,'cv-label',label+'（像素）');
    const input=id(node('input',lab),'mask-'+key);input.type='text';input.inputMode='numeric';input.pattern='[0-9]*';
    input.maxLength=8;input.size=6;input.autocomplete='off';input.spellcheck=false;inputs[key]=input;
  }
  const validLine=id(node('p',panel,'cv-meta'),'mask-coordinates');
  const controls=node('div',panel,'cv-toolbar');
  const add=button(controls,'mask-add','加入黑块，生成实际 PNG 预览');
  const erase=button(controls,'mask-clear-fields','清空尚未加入的坐标');
  const undo=button(controls,'mask-undo','撤销最后一个黑块');
  const list=id(node('ol',panel,''),'mask-areas');
  const submit=button(panel,'mask-confirm','确认只使用这个遮盖副本');
  const cancel=button(panel,'mask-cancel','取消遮盖并丢弃本图');
  const msg=id(node('p',panel,'cv-message'),'mask-state');msg.setAttribute('role','status');
  let session=null;
  const note=t=>{msg.textContent=t;},fields=()=>Object.fromEntries(Object.entries(inputs).map(([k,n])=>[k,n.value]));
  const clearFields=()=>{for(const n of Object.values(inputs))n.value='';};
  function validate(s){
    const f=fields(),some=Object.values(f).some(Boolean);
    if(!s?.helper)return {some,rect:null,message:''};
    if(!some)return {some,rect:null,message:'输入 X、Y、W、H 后才能加入黑块。'};
    try{const rect=s.helper.parseMaskRectangle(f,s.p.w,s.p.h);return {some,rect,message:'将遮盖 '+rect.w+' × '+rect.h+' 个像素；点击「加入黑块」后才生效。'};}
    catch{return {some,rect:null,message:'请输入图内的十进制整数。X / Y 可为零，宽高必须大于零；不会自动裁切。'};}
  }
  function paint(){
    const s=session;start.hidden=!!s;start.disabled=!!s||!source()||isPreparing();panel.hidden=!s;
    if(!s)return;
    const v=validate(s);
    for(const el of Object.values(inputs))el.disabled=!s.helper;
    corners.disabled=!s.helper||!s.view||!!s.busy||!stillDisplayed(s.view);
    corners.setAttribute('aria-pressed',String(s.picking));corners.textContent=s.picking?'取消点选，保留原坐标':'在预览上点两个对角';
    validLine.textContent=v.message;add.disabled=!v.rect||!!s.busy||s.picking||s.areas.length>=32;
    erase.disabled=!v.some&&!s.picking;undo.disabled=!s.areas.length||!!s.busy||s.picking;
    submit.disabled=!s.draft||!stillDisplayed(s.draft)||!!s.busy||v.some||s.picking;
  }
  function reset(){
    const s=session;session=null;
    if(s){s.work++;s.anchor=null;s.picking=false;s.pixels?.fill(0);s.pixels=null;s.draft=null;s.view=null;s.p=null;s.areas=[];}
    image.removeAttribute('data-mask-picking');image.removeAttribute('draggable');
    clearFields();list.replaceChildren();msg.textContent=size.textContent=validLine.textContent='';
    panel.hidden=true;start.hidden=false;
  }
  function areas(s){
    list.replaceChildren();for(const r of s.areas)
      node('li',list,'','X '+r.x+'，Y '+r.y+'；'+r.w+' × '+r.h+' 像素');
  }
  start.addEventListener('click',async e=>{
    const p=source();if(!e.isTrusted||start.disabled||!p||session)return;
    const s={p,view:p,draft:null,helper:null,pixels:null,busy:true,areas:[],work:0,picking:false,anchor:null};session=s;
    const previouslySent=detach();size.textContent='当前预览：'+p.w+' × '+p.h+' 像素；最多 32 个矩形。';
    showImage(p,'遮盖编辑中：这是尚未遮盖的本机参考图，不能用于识读。');
    note('已撤销旧图的识读结果和发送核对。'+(previouslySent?'此前已发送的内容不能撤回。':'')+'正在准备本机像素…');
    paint();refresh();
    const img=doc.createElement('img');let canvas;
    try{
      // Loaded only for a deliberate edit: ordinary selection, Zoom, OCR and
      // remote/model preview do not depend on the optional editing module.
      const helper=await import('./vision-mask.mjs');if(session!==s)return;
      img.src=p.url;await img.decode();if(session!==s)return;
      if(img.naturalWidth!==p.w||img.naturalHeight!==p.h)throw err('mask_decode');
      canvas=doc.createElement('canvas');canvas.width=p.w;canvas.height=p.h;
      const ctx=canvas.getContext('2d',{alpha:true,willReadFrequently:true,colorSpace:'srgb'});
      if(!ctx)throw err('mask_decode');
      ctx.drawImage(img,0,0);s.pixels=ctx.getImageData(0,0,p.w,p.h).data;s.helper=helper;
      note('已打开本机编辑。可以在预览上点两个对角，或输入矩形坐标；用「查看原始像素」可放大。');
    }catch{if(session===s){s.view=null;dropImage();note('未能准备遮盖像素。没有恢复原图的识读权限，请取消并重新选图。');}}
    finally{img.removeAttribute('src');disposeCanvas(canvas);if(session===s){s.busy=false;paint();refresh();}}
  });
  async function build(s){
    const work=++s.work,alive=()=>session===s&&s.work===work;
    disarm(s);s.draft=s.view=null;dropImage();areas(s);
    if(!s.areas.length){s.busy=false;note('已撤销最后一个黑块，当前没有可确认的图片；不会恢复原图供识读。');paint();refresh();return;}
    s.busy=true;paint();refresh();note('正在重绘实际像素并编码新的无损 PNG；原图不能用于识读。');
    let canvas,rgba;
    try{
      const p=s.p;rgba=s.helper.applyOpaqueMasks(s.pixels,p.w,p.h,s.areas);
      canvas=doc.createElement('canvas');canvas.width=p.w;canvas.height=p.h;
      const ctx=canvas.getContext('2d',{alpha:true,colorSpace:'srgb'});if(!ctx)throw err('mask_encode');
      ctx.putImageData(new win.ImageData(rgba,p.w,p.h),0,0);rgba.fill(0);rgba=null;
      const blob=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(err('mask_encode')),'image/png'));
      if(!alive())return;s.helper.checkMaskPngEnvelope(blob,canvas.width,canvas.height,p.w,p.h);
      const url=await dataURL(blob);if(!alive())return;
      if(typeof url!=='string'||!url.startsWith('data:image/png;base64,'))throw err('mask_encode');
      const candidate=Object.freeze({url,type:'image/png',bytes:blob.size,w:p.w,h:p.h});
      s.view=candidate;await showImage(candidate,'编辑预览：'+s.areas.length+' 个不透明黑块。请对照实际 PNG。');
      if(!alive()||!stillDisplayed(candidate))return;
      s.draft=candidate;note('上方是重新编码的 PNG，不是网页覆盖层。请逐处核对，确认后只保留此副本供 OCR 或模型识读。');
    }catch(x){
      if(alive()){s.view=s.draft=null;dropImage();note(x?.message==='mask_png'?
        '遮盖后的无损 PNG 未通过尺寸或 1 MiB 大小限制。不会缩图，也不会退回未遮盖图；可继续加入黑块或取消并选较小图片。':
        '生成遮盖 PNG 失败。没有可用的替代图，也没有发送。可修改矩形或取消重选。');}
    }finally{rgba?.fill(0);disposeCanvas(canvas);if(alive()){s.busy=false;paint();refresh();}}
  }
  function disarm(s){s.picking=false;s.anchor=null;image.removeAttribute('data-mask-picking');image.removeAttribute('draggable');}
  function positionBox(s){
    if(!s.view||!stillDisplayed(s.view)||image.naturalWidth!==s.p.w||image.naturalHeight!==s.p.h)throw err('mask_pointer');
    const css=win.getComputedStyle(image),box=image.getBoundingClientRect();
    // This preview has no frame/padding, no object-fit letterboxing, and no
    // rotation. Never guess if an extension/theme changes those assumptions.
    for(const k of ['borderLeftWidth','borderRightWidth','borderTopWidth','borderBottomWidth',
      'paddingLeft','paddingRight','paddingTop','paddingBottom'])if(parseFloat(css[k])!==0)throw err('mask_pointer');
    if(css.objectFit!=='fill')throw err('mask_pointer');
    for(let e=image;e;e=e.parentElement){const st=win.getComputedStyle(e);
      if(st.perspective!=='none'||(st.rotate&&st.rotate!=='none')||(st.scale&&st.scale!=='none'))throw err('mask_pointer');
      if(st.transform!=='none'){const t=new win.DOMMatrixReadOnly(st.transform);
        if(!t.is2D||t.a<=0||t.d<=0||Math.abs(t.b)>1e-9||Math.abs(t.c)>1e-9)throw err('mask_pointer');}}
    return box;
  }
  corners.addEventListener('click',e=>{
    const s=session;if(!e.isTrusted||!s||corners.disabled)return;
    if(s.picking){disarm(s);note('已取消点选，未修改原坐标或图片。');pickHint('已取消点选；现有图像仅用于本机编辑。');}
    else{s.picking=true;s.anchor=null;image.draggable=false;image.dataset.maskPicking='true';
      const t='请在实际预览上依次点击需要遮盖区域的两个对角，或再次点击按钮取消。';note(t);pickHint(t);
      image.scrollIntoView({block:'nearest',inline:'nearest'});}
    paint();
  });
  image.addEventListener('click',e=>{
    const s=session;if(!e.isTrusted||!s?.picking||s.busy||!s.helper||e.button!==0||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;
    try{const point=s.helper.projectMaskPoint(positionBox(s),e.clientX,e.clientY,s.p.w,s.p.h);
      if(!s.anchor){s.anchor=point;const t='已记下第一角：X '+point.x+'，Y '+point.y+'。再点对角，只填坐标。';note(t);pickHint(t);return;}
      const r=s.helper.rectangleBetweenMaskPoints(s.anchor,point,s.p.w,s.p.h);disarm(s);
      for(const k of ['x','y','w','h'])inputs[k].value=String(r[k]);
      const t='已填坐标 X '+r.x+'、Y '+r.y+'、W '+r.w+'、H '+r.h+'；尚未加入黑块。请核对或修改后点击「加入黑块」。';
      note(t);pickHint(t);paint();inputs.x.focus({preventScroll:false});
    }catch{disarm(s);note('当前布局无法可靠映射到实际像素，未更改任何坐标。可改用下方数字框。');pickHint('点选已取消，未改变本机预览。');paint();}
  });
  for(const input of Object.values(inputs))input.addEventListener('input',()=>{if(session?.picking){disarm(session);pickHint('已切换到手动坐标；本图尚未加入新黑块。');}paint();});
  erase.addEventListener('click',e=>{if(!e.isTrusted||erase.disabled||!session)return;disarm(session);clearFields();pickHint('已清空待加入坐标，未更改预览。');paint();});
  add.addEventListener('click',e=>{
    const s=session;if(!e.isTrusted||!s||add.disabled||s.busy||s.areas.length>=32)return;
    const r=validate(s).rect;if(!r)return;s.areas.push(r);clearFields();void build(s);
  });
  undo.addEventListener('click',e=>{
    const s=session;if(!e.isTrusted||!s||undo.disabled||s.busy||!s.areas.length)return;
    s.areas.pop();void build(s);
  });
  submit.addEventListener('click',e=>{
    const s=session;if(!e.isTrusted||!s||submit.disabled||s.busy||s.picking||!s.areas.length||!s.draft||
      validate(s).some||!stillDisplayed(s.draft))return;
    const final=s.draft,count=s.areas.length;reset();adopt(final,count);refresh();
  });
  cancel.addEventListener('click',e=>{
    if(!e.isTrusted||!session)return;reset();dropImage();adopt(null,0);refresh();
  });
  return {reset,paint,active:()=>!!session,view:()=>session?.view};
}

export function mountCoreVision(root) {
  if(!root) return null;
  if(mounted.has(root)) return mounted.get(root);
  const doc=root.ownerDocument, win=doc.defaultView, wrap=root.closest('details');
  const node=(tag,parent,cls,text='')=>{const n=doc.createElement(tag);if(cls)n.className=cls;
    if(text)n.textContent=text;parent.append(n);return n;};
  const id=(n,key)=>{n.id='cv-'+key;return n;};
  const button=(p,key,label)=>{const e=id(node('button',p,'',label),key);e.type='button';return e;};
  const host=node('div',root,'cv-panel-content');node('h3',host,'','图片与窗口识读');
  node('p',host,'','只读你选的一张图，或你选的一个窗口的一帧。先在本机预览；确认前不发图。不会自动点鼠标、改文件或执行图中文字。');
  const controls=node('div',host,'cv-toolbar');
  const lab=node('label',controls,'cv-label','选择 PNG / JPEG 图片（不超过 12 MiB）');
  const file=id(node('input',lab),'file');file.type='file';file.accept='image/png,image/jpeg';
  const shot=button(controls,'shot','从选定窗口取一帧');
  const availability=node('p',host,'cv-meta','');
  const viewport=node('div',host,'cv-viewport');
  const image=id(node('img',viewport,'cv-preview'),'image');image.alt='选定图像的本机预览：仅此一张';image.hidden=true;
  const zoom=button(host,'zoom','查看原始像素');zoom.hidden=true;zoom.setAttribute('aria-pressed','false');
  const meta=id(node('p',host,'cv-meta'),'meta');
  const maskSlot=id(node('section',host),'mask');
  const ocrSlot=id(node('details',host),'ocr');
  const taskLabel=node('label',host,'cv-label','你想从图中了解什么？');
  const task=id(node('textarea',taskLabel),'task');task.rows=2;task.placeholder='例如：把这张待办便签整理成三条事项。';
  const cap=id(node('p',host,'cv-meta'),'count');
  const modeLine=id(node('p',host,'cv-meta'),'mode');const ops=node('div',host,'cv-toolbar');
  const refresh=button(ops,'refresh','检查识图模型'), review=button(ops,'review','核对图片、问题和目的地'),clear=button(ops,'clear','清空图片和问题');
  const box=id(node('section',host,'cv-review'),'approval');box.hidden=true;
  node('h4',box,'','发送前核对');const target=id(node('p',box),'destination'),exactTask=id(node('pre',box),'exact-task');
  node('p',box,'','将发送上方预览的像素和这里显示的问题。文件名、路径及原文件的附加元数据不会附上。');
  const submit=button(box,'confirm','确认发送这张图和问题'),back=button(box,'back','返回修改');
  const output=id(node('section',host,'cv-result'),'result');output.hidden=true;
  node('h4',output,'','识读结果（仅文字）');const attribution=id(node('p',output,'cv-meta'),'attribution');
  const value=id(node('pre',output),'output');
  const chkLabel=node('label',output,'cv-label'),chk=id(node('input',chkLabel),'checked');
  chk.type='checkbox';chkLabel.append(doc.createTextNode('我已核对这份建议'));
  const copy=button(output,'copy','复制已核对的建议'),download=button(output,'download','下载建议 TXT');
  const draft=button(output,'draft','将已核对的文字填入 AI 草稿（不发送）');
  const message=id(node('p',host,'cv-message'),'state'); message.setAttribute('role','status');message.setAttribute('aria-live','polite');
  const token=doc.querySelector('meta[name="skypilot-session"]')?.content;
  const apiReady=Boolean(local(win)&&token&&token!=='__SKYPILOT_SESSION__');
  const canCapture=Boolean(local(win)&&typeof win.navigator.mediaDevices?.getDisplayMedia==='function');
  availability.textContent=canCapture?'窗口选择器只接受独立窗口。取得一帧后立即释放共享。':'当前环境不支持单窗口取帧。仍可选择 PNG 或 JPEG 图片。';
  let mode=null, lastVerifiedMode=null, picked=null, approved=null, result='', completed=null, rev=0, mediaRev=0, preparing=false, refreshing=false, fetching=null;
  let captureStop=null, gone=false, holdingPicker=false;
  const ocr=makeLocalOcr({doc,win,slot:ocrSlot,node,id,button,apiReady,post,picture:()=>picked,isPreparing:()=>preparing});
  function dropView(){
    image.hidden=true;image.removeAttribute('src');zoom.hidden=true;image.dataset.zoom='false';
    zoom.setAttribute('aria-pressed','false');zoom.textContent='查看原始像素';meta.textContent='';
  }
  function showMaskView(p,label){
    const changed=image.getAttribute('src')!==p.url;
    if(changed)image.src=p.url;
    image.hidden=false;zoom.hidden=false;image.width=Math.min(p.w,480);
    image.dataset.zoom='false';zoom.setAttribute('aria-pressed','false');zoom.textContent='查看原始像素';
    meta.textContent=label+' '+p.w+' × '+p.h+' · '+p.type+' · '+p.bytes.toLocaleString('zh-CN')+' 字节。';
    return changed?image.decode():Promise.resolve();
  }
  const mask=createMaskEditor({doc,win,slot:maskSlot,node,id,button,source:()=>picked,isPreparing:()=>preparing,
    stillDisplayed:p=>!image.hidden&&image.getAttribute('src')===p.url&&image.complete&&image.naturalWidth===p.w&&image.naturalHeight===p.h,
    detach(){const sent=Boolean(fetching?.sent||result);invalidate();picked=null;ocr.reset();
      say('手动遮盖中。未确认遮盖 PNG 前，本图不能用于 OCR 或模型识读。');return sent;},
    adopt(p,n){invalidate();picked=p;ocr.reset();
      if(p){void showMaskView(p,'已确认遮盖副本（'+n+' 个黑块）。');say('本页只保留已遮盖 PNG，原文件未改动。若要本机 OCR 或模型识读，需要另行核对确认。');}
      else say('已取消并丢弃这张图。未恢复未遮盖的图片，需重新选图。');},
    dropImage:dropView,showImage:showMaskView,refresh:()=>paint(),image,pickHint:t=>{meta.textContent=t;}});
  function say(text){message.textContent=text;}
  function draftText(){return result && mode?.provider==='mock'?'【本机模拟识图，未连接在线模型】\n'+result:result;}
  function paint(){
    ocr.paint();mask.paint();
    const valid=task.value.trim().length>0 && task.value.length<=TASK_LIMIT;
    cap.textContent=task.value.length+' / '+TASK_LIMIT+' 个 UTF-16 单元。';
    modeLine.textContent=modeLabel(mode)+(mode && mode.provider!=='none' && !mode.ready?'（当前未启用识图）':'');
    file.disabled=!local(win);shot.disabled=!canCapture||preparing||holdingPicker;review.disabled=!apiReady||!picked||!valid||!mode?.ready||preparing||!!fetching||!!approved;
    refresh.disabled=!apiReady||!!fetching;clear.disabled=!picked&&!task.value&&!preparing&&!approved&&!result&&!fetching&&!mask.active();
    const ready=!!result&&!refreshing;
    box.hidden=!approved;submit.disabled=!approved||!!fetching;output.hidden=!ready;copy.disabled=download.disabled=!ready||!chk.checked;draft.disabled=copy.disabled||draftText().length>8000||!doc.getElementById('ai-assistant');
  }
  function forgetReview(){approved=null;target.textContent='';exactTask.textContent='';}
  function forgetResult(){completed=null;result='';value.textContent='';attribution.textContent='';chk.checked=false;}
  function invalidate(){
    rev++; fetching?.abort();fetching=null;refreshing=false;forgetReview();forgetResult();
  }
  function forgetPicture(){
    mediaRev++;preparing=false;captureStop?.();captureStop=null;picked=null;ocr.reset();mask.reset();
    image.hidden=true;image.removeAttribute('src');zoom.hidden=true;image.dataset.zoom='false';zoom.setAttribute('aria-pressed','false');zoom.textContent='查看原始像素';meta.textContent='';file.value='';
  }
  function clearAll(isStop=false){
    const sent=Boolean(fetching?.sent||result);invalidate();forgetPicture();task.value='';
    say(sent?'已清空本页；此前发出的数据、已复制或下载的建议无法撤回。':isStop?'已停止，图像、问题与结果已清空。':'已清空，没有发送新的内容。');paint();
  }
  async function post(path,body,control,revision){
    if(!apiReady) throw err('mode');
    const headers={'Content-Type':'application/json','X-SkyPilot-Session':token};
    if(path==='/api/ai/vision'){
      if(!Number.isSafeInteger(revision)||revision<1)throw err('mode');
      headers['X-SkyPilot-AI-Revision']=String(revision);
    }
    const response=await win.fetch(path,{method:'POST',mode:'same-origin',credentials:'omit',redirect:'error',cache:'no-store',
      headers,body:JSON.stringify(body),signal:control.signal});
    if(!response.ok)throw err('http_'+response.status);
    return response.json();
  }
  const status=async c=>checkedMode(await post('/api/ai/status',{},c));
  function currentControl(){const c=new AbortController();fetching=c;return c;}
  async function refreshMode(changed=false){
    const prev=mode||lastVerifiedMode;
    const unchangedSource=()=>completed&&completed.p===picked&&completed.t===task.value&&completed.text===result;
    // A completed answer held only in this page is different from an unused
    // approval. Invalidate every pending authorization, and hide the old
    // answer until its full provider route/revision has been re-verified.
    rev++;fetching?.abort();fetching=null;forgetReview();mode=null;
    if(!unchangedSource()||!sameMode(prev,completed?.m))forgetResult();
    if(!apiReady){refreshing=false;forgetResult();say('请从本机启动器打开工作台。');paint();return;}
    refreshing=true;
    const c=currentControl();say('正在检查本机模型配置；不发送图片或问题。');paint();
    try{const m=await status(c);if(c!==fetching)return;
      if(prev&&!sameMode(prev,m)){announceChange();return;}
      mode=m;lastVerifiedMode=m;
      if(!unchangedSource()||!sameMode(m,completed?.m))forgetResult();
      say(changed?'模型设置已改变；旧图像、问题和结果已清空。请重新选择并核对。':
        result?'模型配置未更改，已保留此前建议；待发送核对已失效，如需再次识读请重新核对。':
          mode.ready?'模型可用。确认前不发送图像或问题。':'本机预览可用；请启用支持识图的模型。');}
    catch{if(c===fetching){forgetResult();say(strings.mode);}}
    finally{if(c===fetching){fetching=null;refreshing=false;paint();}}
  }
  async function loadMedia(source,fileRef){
    invalidate();forgetPicture();const mark=mediaRev;preparing=true;say(source==='file'?'正在本机校验图片…':'请在浏览器选择一个独立窗口。');paint();
    const alive=()=>!gone && root.isConnected && (!wrap||wrap.open) && mark===mediaRev;
    let bitmap=null, canvas=null;
    try{
      let type='image/png';
      if(source==='file'){
        type=await sniff(fileRef);
        if(!alive())return;
        bitmap=await win.createImageBitmap(fileRef);
        if(!alive())return;
        canvas=surface(doc,bitmap,bitmap.width,bitmap.height,type);
        bitmap.close();bitmap=null;
      }else{
        if(!canCapture || doc.hidden || !alive())throw err('capture');
        let s=null,v=null,release=null,settle=null,timer=null;
        try{
          holdingPicker=true;paint();
          try{s=await win.navigator.mediaDevices.getDisplayMedia(chooser);}
          finally{holdingPicker=false;paint();}
          if(!alive()||doc.hidden)return;
          if(!windowTrack(s))throw err('wrong_window');
          v=doc.createElement('video');v.muted=true;v.playsInline=true;
          const ready=new Promise((resolve,reject)=>{
            settle=e=>e?reject(e):resolve();v.onloadeddata=()=>settle();v.onerror=()=>settle(err('capture'));
            timer=win.setTimeout(()=>settle(err('capture')),1800);
          });
          release=()=>{stopStream(s);if(v){v.onloadeddata=null;v.onerror=null;v.pause();v.srcObject=null;}
            win.clearTimeout(timer);settle?.(err('cancelled'));};
          captureStop=release;
          v.srcObject=s;void v.play().catch(()=>settle(err('capture')));
          await ready;
          if(!alive()||doc.hidden)return;
          if(!windowTrack(s))throw err('wrong_window');
          canvas=surface(doc,v,v.videoWidth,v.videoHeight,type);
        }finally{if(release){release();if(captureStop===release)captureStop=null;}else if(s)stopStream(s);}
      }
      const p=await encoded(doc,canvas,type,alive);canvas=null;if(!alive())return;
      picked=p;image.src=p.url;image.width=Math.min(p.w,480);image.hidden=false;zoom.hidden=false;
      meta.textContent=(source==='file'?'选定图片':'选定窗口的一帧（共享已结束）')+' · '+p.w+' × '+p.h+' · '+p.type+' · '+p.bytes.toLocaleString('zh-CN')+' 字节。上方是实际预览；仅在你确认对应操作后才处理这张图。';
      say('仅生成了本机预览，尚未发送。可用本机 OCR 提取文字，或在下方另行核对模型识图。');
    }catch(e){if(alive())say(strings[e?.message]||(source==='file'?strings.decode:strings.capture));}
    finally{try{bitmap?.close();}catch{}disposeCanvas(canvas);if(alive()){preparing=false;paint();}}
  }
  zoom.addEventListener('click',()=>{const displayed=picked||mask.view();if(!displayed)return;const on=image.dataset.zoom!=='true';image.dataset.zoom=String(on);
    image.width=on?displayed.w:Math.min(480,displayed.w);zoom.setAttribute('aria-pressed',String(on));zoom.textContent=on?'返回适宽预览':'查看原始像素';});
  file.addEventListener('change',()=>{const f=file.files?.[0];if(f)void loadMedia('file',f);});
  shot.addEventListener('click',e=>{if(e.isTrusted&&!shot.disabled)void loadMedia('window');});
  task.addEventListener('input',()=>{
    const sent=Boolean(fetching?.sent);invalidate();say(sent?'已更改问题并取消等待；已经发出的内容无法撤回。':'问题已更改；发送前需要重新核对。');paint();
  });
  refresh.addEventListener('click',()=>void refreshMode());
  clear.addEventListener('click',()=>clearAll());
  back.addEventListener('click',()=>{invalidate();say('已返回草稿。');paint();task.focus();});
  review.addEventListener('click',async e=>{
    if(!e.isTrusted||review.disabled)return;
    const c=currentControl();paint();
    try{
      const m=await status(c);if(fetching!==c)return;
      if(mode&&!sameMode(mode,m)){announceChange();return;}
      mode=m;if(!mode.ready)throw err('mode');
      approved={p:picked,t:task.value,m};target.textContent='目的地：'+modeLabel(m);
      exactTask.textContent=approved.t;say('请核对图像、问题和目的地。此时尚未发送。');
    }catch(x){if(fetching===c){forgetReview();say(strings[x.message]||strings.mode);}}
    finally{if(fetching===c){fetching=null;paint();if(approved)submit.focus();}}
  });
  submit.addEventListener('click',async e=>{
    if(!e.isTrusted||submit.disabled||!approved||!picked||!approved.m.ready)return;
    const snapshot=approved;if(snapshot.p!==picked||snapshot.t!==task.value){forgetReview();say('内容已更改，请重新核对。');paint();return;}
    const c=currentControl();const checkRev=rev;
    // Consume this approval once: a rejection, timeout, cancellation or double click cannot retry an image.
    forgetReview();paint();say('已确认，正在核验目的地…');
    try{
      const m=await status(c);if(c!==fetching||rev!==checkRev)return;
      if(m.revision!==snapshot.m.revision){announceChange();return;}
      if(!sameMode(m,snapshot.m)){announceChange();return;}mode=m;
      c.sent=true;say(m.provider==='mock'?'正在本机生成模拟建议；不会联网。':'正在等待已确认的模型返回文字建议。');
      const j=await post('/api/ai/vision',{task:snapshot.t,mime:snapshot.p.type,base64:snapshot.p.url.split(',')[1]},c,m.revision);
      if(c!==fetching||rev!==checkRev)return;
      const text=j?.suggestion?.text;
      if(j?.ok!==true||j?.provider!==m.provider||typeof text!=='string'||!text.trim()||text.length>16000)throw err('response');
      const after=await status(c);if(c!==fetching||rev!==checkRev)return;
      if(!sameMode(m,after)){announceChange();return;}
      result=text;completed=Object.freeze({p:snapshot.p,t:snapshot.t,m,text});
      value.textContent=result;attribution.textContent=m.provider==='mock'?'本机模拟结果，不代表真实模型识别能力。':modeLabel(m)+' · 模型可能看错，请对照原图。';
      say('已返回文字。先核对结果，再复制或下载；不会执行建议。');
    }catch(x){if(c===fetching){if(x?.message==='http_409')announceChange();else say(strings[x?.message]||(c.sent?strings.response:strings.mode));}}
    finally{if(fetching===c){fetching=null;paint();}}
  });
  chk.addEventListener('change',paint);
  draft.addEventListener('click',e=>{
    if(!e.isTrusted||draft.disabled||!chk.checked||!result||draftText().length>8000)return;
    if(doc.getElementById('ai-task')?.value||doc.getElementById('ai-source')?.value){
      say('文字助手已有草稿，未覆盖。你仍可复制已核对的文字。');return;
    }
    const accepted=!doc.dispatchEvent(new win.CustomEvent('skypilot:ai-draft',{cancelable:true,detail:{text:draftText(),origin:mode?.provider==='mock'?'mockVision':'vision'}}));
    say(accepted?'已填入本页文字助手的草稿，未发送；请在那里填写任务并另行核对。':'文字助手未接收，未覆盖草稿或发送内容。可改用复制。');
  });
  copy.addEventListener('click',async e=>{
    if(!e.isTrusted||copy.disabled)return;const r=rev;
    try{await win.navigator.clipboard.writeText(result);if(rev===r)say('建议已复制到系统剪贴板。');}
    catch{if(rev===r)say('浏览器未允许复制，可手动选中文字或下载 TXT。');}
  });
  download.addEventListener('click',e=>{
    if(!e.isTrusted||download.disabled)return;
    const a=doc.createElement('a');let url;
    try{url=win.URL.createObjectURL(new Blob([result],{type:'text/plain;charset=utf-8'}));a.href=url;a.download='SkyPilot-识图建议.txt';
      doc.body.append(a);a.click();say('建议 TXT 已交给浏览器下载，未核实保存位置。');}
    catch{say('未能交给浏览器，可手动复制文字。');}
    finally{a.remove();if(url)win.setTimeout(()=>win.URL.revokeObjectURL(url),1000);}
  });
  const stop=()=>clearAll(true);
  const announceChange=()=>doc.dispatchEvent(new Event('skypilot:provider-changed'));
  const onProviderChange=()=>{mode=null;lastVerifiedMode=null;clearAll(true);void refreshMode(true);};
  doc.addEventListener('skypilot:provider-changed',onProviderChange);
  doc.addEventListener('skypilot:stop',stop);
  const collapse=()=>{if(!wrap.open)stop();};wrap?.addEventListener('toggle',collapse);
  const visibility=()=>{if(doc.hidden&&(captureStop||holdingPicker))stop();};
  doc.addEventListener('visibilitychange',visibility);
  win.addEventListener('pagehide',stop);
  const instance={stop,dispose(){gone=true;stop();doc.removeEventListener('skypilot:stop',stop);doc.removeEventListener('skypilot:provider-changed',onProviderChange);
    wrap?.removeEventListener('toggle',collapse);doc.removeEventListener('visibilitychange',visibility);win.removeEventListener('pagehide',stop);host.remove();mounted.delete(root);}};
  mounted.set(root,instance);paint();void refreshMode();return instance;
}
if(typeof document!=='undefined'){
  const attach=()=>{const e=document.getElementById('core-vision');if(e){mountCoreVision(e);return true;}return false;};
  if(!attach()){
    const watcher = new MutationObserver(()=>{if(attach())watcher.disconnect();});
    watcher.observe(document.documentElement,{childList:true,subtree:true});
  }
}
