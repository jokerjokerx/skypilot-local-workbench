import {publicRoute,sameRoute,inferenceLabel} from './provider-route.mjs';
import {locateQuote} from './quote-locator.mjs';
import {localFileLabel} from './local-file-label.mjs';
// Text-only inbox. No storage, file handles, navigation commands, or model-provided markup.
const limits = Object.freeze({task:240, text:8000});
const kinds = new Map([['summary','摘要'], ['rewrite','改写'], ['checklist','清单'], ['dedupe','去重建议']]);
// Controlled fixture: no pasted content, files or credentials can enter it.
const setupSample=Object.freeze({
  task:'把这条虚构提醒改写成一句待办，保留时间和物品。',
  text:'【合成测试】周五上午十点，把蓝色笔记本放到书架上。'
});
const fixedName = 'SkyPilot-AI-建议.txt';
const note = '填写任务和原文后先核对，不会自动发送。';
const sessions = new Set(['127.0.0.1','[::1]','::1','localhost']);
const isCompleteText=s=>typeof s.isWellFormed==='function'?s.isWellFormed():!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(s);
const textIsValid = (s,n) => typeof s === 'string' && s.length <= n && Boolean(s.trim());
function problem(task, source) {
  if (task.length > limits.task) return '任务超过 240 个 UTF-16 单元，请缩短。内容未截断，也未发送。';
  if (source.length > limits.text) return '原文超过 8,000 个 UTF-16 单元，请选择更短的片段。内容未截断，也未发送。';
  return '';
}

// Explicit, hand-carried main draft. No provider metadata, answer, history,
// account, key field, browser storage, file path or inference belongs here.
export const draftBackupMaxBytes=32*1024;
const draftFormat='skypilot-ai-draft',draftVersion=1;
const backupName='SkyPilot-AI-草稿.skypilot.json';
const badDraft=code=>Object.freeze({ok:false,code});
const backupCanonical=({task,source})=>JSON.stringify({format:draftFormat,version:draftVersion,task,source},null,2)+'\n';
const forbiddenBackup=/[\r\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]/u;
export function prepareDraftBackup(task,source){
  if(typeof task!=='string'||typeof source!=='string'||(!task.trim()&&!source.trim()))return badDraft('empty');
  if(task.length>limits.task||source.length>limits.text)return badDraft('size');
  if(forbiddenBackup.test(task)||forbiddenBackup.test(source)||!isCompleteText(task)||!isCompleteText(source))return badDraft('text');
  const draft=Object.freeze({task,source}),bytes=new TextEncoder().encode(backupCanonical(draft));
  if(bytes.length>draftBackupMaxBytes)return badDraft('size');
  return Object.freeze({ok:true,draft,bytes,filename:backupName});
}
export function readDraftBackup(bytes){
  if(!(bytes instanceof Uint8Array)||bytes.length<1||bytes.length>draftBackupMaxBytes)return badDraft('file_size');
  let raw,data;try{raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes).replace(/\r\n/gu,'\n');}
  catch{return badDraft('encoding');}
  try{data=JSON.parse(raw);}catch{return badDraft('schema');}
  const keys=['format','version','task','source'];
  if(!data||typeof data!=='object'||Array.isArray(data)||Object.keys(data).length!==keys.length||
    keys.some(k=>!Object.hasOwn(data,k))||data.format!==draftFormat||data.version!==draftVersion||
    typeof data.task!=='string'||typeof data.source!=='string')return badDraft('schema');
  const prepared=prepareDraftBackup(data.task,data.source);if(!prepared.ok)return prepared;
  // Compare the full canonical envelope, rejecting duplicate keys, extra
  // metadata or nonstandard formats rather than silently reinterpreting them.
  return raw===backupCanonical(prepared.draft)?prepared:badDraft('canonical');
}
const sameDraft=(a,b)=>a.task===b.task&&a.source===b.source;
const backupWarning=code=>({
  empty:'任务与原文不能同时为空白。可以只备份其中一栏。',
  size:'任务或原文超出草稿上限。没有截断、没有保存或恢复。',
  text:'含不完整字符、不支持的控制符或换行。请先修正；没有保存或恢复。',
  file_size:'只接受非空且不超过 32 KiB 的 JSON 文件。没有读取或恢复。',
  encoding:'文件不是有效的 UTF-8。没有恢复。',
  schema:'不是本工具的 v1 草稿备份，或含额外字段。没有恢复。',
  canonical:'备份不是本工具原样导出的明确格式。请使用原始 JSON 文件；没有恢复。'
})[code]||'未得到可用草稿，没有恢复。';
function installDraftBackup(doc,panel,win,{snapshot,restore}){
  const noop={sync(){},invalidate(){}};
  // Existing pure module tests use a small EventTarget DOM stub. Do not mount a
  // browser-only file interface in environments without the actual DOM.
  if(!doc.createElement||!panel.querySelector||!win.FileReader)return noop;
  const mountPoint=panel.querySelector('#ai-state');if(!mountPoint||!mountPoint.parentElement)return noop;
  const root=doc.createElement('details');root.id='adb-panel';root.className='ai-inset';mountPoint.insertAdjacentElement('afterend',root);
  const el=(p,tag,id='',text='')=>{const x=doc.createElement(tag);if(id)x.id='adb-'+id;if(text)x.textContent=text;p.append(x);return x;};
  const btn=(p,id,label,handler)=>{const x=el(p,'button',id,label);x.type='button';x.className='button button-secondary';x.addEventListener('click',e=>{if(e.isTrusted)handler();});return x;};
  const region=(id,label)=>{const box=el(root,'section',id);box.className='ai-inset';box.hidden=true;const title=el(box,'h4',id+'-title',label);title.tabIndex=-1;box.setAttribute('aria-labelledby',title.id);return {box,title};};
  const fields=box=>{
    const caption=el(box,'p','','任务（本轮文本）');caption.className='ai-caption';
    const task=el(box,'pre');task.style.whiteSpace='pre-wrap';task.style.overflowWrap='anywhere';task.setAttribute('aria-label','任务完整文字');
    el(box,'p','','原文（本轮文本）').className='ai-caption';
    const source=el(box,'pre');source.style.whiteSpace='pre-wrap';source.style.overflowWrap='anywhere';source.setAttribute('aria-label','原文完整文字');
    return {task,source};
  };
  el(root,'summary','','草稿备份与重开（可选）');
  el(root,'p','','只保存上方任务与原文两栏。不保存 AI 建议、追问、模型设置、账号或密钥输入框；不自动恢复或发送。可保存只有一栏的未完成草稿。若有独立追问或待发送核对，请先处理。请先移除你自己放入这两栏的敏感信息；下载文件是不加密的普通 JSON。');
  const save=btn(root,'save','核对草稿备份',prepare);
  const sr=region('save-review','确认下载当前草稿备份'),sf=fields(sr.box);
  sf.task.id='adb-save-task';sf.source.id='adb-save-source';
  el(sr.box,'p','','下面完整文字会写入新 JSON 副本，不包含回答。核对后由浏览器下载，不改动原件。');
  const saveExact=el(sr.box,'details');el(saveExact,'summary','','查看将写入的 JSON 全文');const saveJson=el(saveExact,'pre','save-json');saveJson.style.whiteSpace='pre-wrap';saveJson.style.overflowWrap='anywhere';
  const sa=el(sr.box,'div');sa.className='ai-actions';const download=btn(sa,'download','确认下载草稿 JSON',commitSave);
  btn(sa,'save-cancel','取消备份',()=>{saving=null;paint();say('未下载，当前草稿保留。');save.focus();});
  el(root,'h4','','从以前的备份重开');
  const label=el(root,'label','','选择草稿 JSON（≤32 KiB）');label.htmlFor='adb-file';label.style.display='block';
  const file=el(root,'input','file');file.type='file';file.accept='.json,application/json';
  const meta=el(root,'p','file-info');meta.style.overflowWrap='anywhere';meta.dir='auto';
  const ra=el(root,'div');ra.className='ai-actions';const read=btn(ra,'read','在本机读取并核对草稿',readSelected);
  const cancel=btn(ra,'restore-cancel','取消选择与恢复',()=>{clearImport();paint();say('已取消，没有改变当前草稿。');file.focus();});
  const rr=region('restore-review','核对将填入空白草稿的完整文字'),rf=fields(rr.box);
  rf.task.id='adb-restore-task';rf.source.id='adb-restore-source';
  el(rr.box,'p','','只填入这两栏，来源为已核对的本机草稿备份。不会加载旧模型设置、附带历史或发送给任何模型。');
  const accept=btn(rr.box,'restore-confirm','确认填入空白草稿（不发送）',commitRestore);
  const note=el(root,'p','state');note.setAttribute('role','status');note.setAttribute('aria-live','polite');
  let saving=null,selected=null,reading=null,prepared=null,epoch=0,timer=null;
  const urls=new Set();
  function say(text){note.textContent=text;}
  function basename(f){return localFileLabel(f.name);}
  function paint(){
    const s=snapshot();save.disabled=!s.canBackup;
    const a=saving?.draft,b=prepared?.backup.draft;
    sr.box.hidden=!a;sf.task.textContent=a?.task??'';sf.source.textContent=a?.source??'';saveJson.textContent=a?backupCanonical(a):'';download.disabled=!a||!s.canBackup;
    if(!a)saveExact.open=false;
    file.disabled=!s.canRestore;read.disabled=!s.canRestore||!selected||!!reading;cancel.disabled=!selected&&!reading&&!prepared;
    meta.textContent=selected?'已选「'+selected.name+'」 · '+selected.size+' 字节。'+(reading?'本机读取中。':'尚未读取内容。'):prepared?'已读取「'+prepared.name+'」，内容尚未写入草稿。':!s.canRestore?'只有完全空白的 AI 草稿可以恢复；已有文字、结果或待处理内容时不会读取文件。':'尚未选择草稿备份。';
    rr.box.hidden=!b;rf.task.textContent=b?.task??'';rf.source.textContent=b?.source??'';accept.disabled=!b||!s.canRestore;
  }
  function clearImport(){
    epoch++;if(timer!==null){win.clearTimeout(timer);timer=null;}
    const old=reading;reading=null;selected=null;prepared=null;file.value='';
    if(old&&old.readyState===1){try{old.abort();}catch{}}
  }
  function release(u){if(urls.delete(u)){try{win.URL.revokeObjectURL(u);}catch{}}}
  function invalidate(clearDownloads=false){
    const had=!!(saving||selected||reading||prepared);saving=null;clearImport();
    if(clearDownloads)for(const u of urls)release(u);
    paint();if(had)say('草稿状态已变化；此前备份或恢复核对已作废。没有发送。');
  }
  function sync(){
    const s=snapshot(),expired=!!saving&&(!s.canBackup||!sameDraft(s,saving.draft));
    const blocked=!!(selected||reading||prepared)&&!s.canRestore;
    if(expired)saving=null;if(blocked)clearImport();paint();
    if(expired||blocked)say('当前草稿状态已变化；请重新核对，旧操作未执行。');
  }
  function prepare(){
    const s=snapshot();if(!s.canBackup)return;
    clearImport();const backup=prepareDraftBackup(s.task,s.source);
    if(!backup.ok){saving=null;paint();say(backupWarning(backup.code));return;}
    saving=backup;paint();say('已准备完整备份，尚未下载。');sr.title.focus();
  }
  function commitSave(){
    const s=snapshot(),data=saving;
    if(!data||!s.canBackup||!sameDraft(s,data.draft)){invalidate();return;}
    saving=null;paint();let url,anchor;
    try{url=win.URL.createObjectURL(new Blob([data.bytes],{type:'application/json;charset=utf-8'}));urls.add(url);
      anchor=el(root,'a');anchor.href=url;anchor.download=data.filename;anchor.hidden=true;anchor.click();
      say('JSON 草稿副本已交给浏览器下载，未核实保存位置。当前草稿未改变。');}
    catch{say('下载未完成，当前草稿保留；可重新核对。');}
    finally{anchor?.remove();if(url)win.setTimeout(()=>release(url),1000);}
    save.focus();
  }
  function choose(){
    const f=file.files?.length===1?file.files[0]:null;clearImport();saving=null;
    if(!snapshot().canRestore){paint();say('已有任务、原文、追问或建议。没有读取文件。');return;}
    if(!f){paint();say('尚未选择文件。');return;}
    if(!/\.json$/iu.test(f.name)||f.size<1||f.size>draftBackupMaxBytes){paint();say(backupWarning('file_size'));return;}
    selected={f,name:basename(f),size:f.size};paint();say('已选择文件；点击本机读取才会核对内容。');
  }
  function readSelected(){
    if(!selected||reading||!snapshot().canRestore)return;
    const item=selected,gen=++epoch,r=new win.FileReader(),startedAtRead=doc.activeElement===read;reading=r;
    // Disabling the read button can move focus to the body. Recover keyboard
    // position only if the user has not moved to a different control meanwhile.
    const recoverFocus=target=>{if(startedAtRead&&(doc.activeElement===read||doc.activeElement===doc.body))target.focus();};
    const alive=()=>gen===epoch&&selected===item&&reading===r&&snapshot().canRestore&&root.open&&root.isConnected;
    const fail=msg=>{if(!alive())return;clearImport();paint();say(msg);recoverFocus(file);};
    r.onload=()=>{
      if(!alive())return;
      if(!(r.result instanceof ArrayBuffer)||r.result.byteLength!==item.size){fail('没有读取到完整文件；当前草稿保留。');return;}
      const result=readDraftBackup(new Uint8Array(r.result));
      if(!result.ok){fail(backupWarning(result.code));return;}
      if(timer!==null){win.clearTimeout(timer);timer=null;}
      reading=null;selected=null;prepared={backup:result,name:item.name};paint();say('已核对预览，未填入草稿或发送。');recoverFocus(rr.title);
    };
    r.onerror=()=>fail('无法读取此文件；没有改变当前草稿。');r.onabort=()=>fail('已取消读取。');
    timer=win.setTimeout(()=>fail('读取超时；没有自动重试或恢复。'),10000);
    paint();try{r.readAsArrayBuffer(item.f);}catch{fail('无法读取此文件。');}
  }
  function commitRestore(){
    const r=prepared;if(!r||!snapshot().canRestore){invalidate();return;}
    const draft=r.backup.draft;clearImport();paint();
    if(!restore(draft)){say('当前已有草稿或状态变化；没有恢复。');return;}
    paint();say('仅恢复任务与原文两栏。尚未发送；请另行核对本次接收方。');
  }
  file.addEventListener('click',()=>{clearImport();paint();});
  file.addEventListener('change',choose);
  file.addEventListener('cancel',()=>{clearImport();paint();say('已取消选择，没有读取文件。');});
  root.addEventListener('toggle',()=>{if(!root.open)invalidate();});
  paint();say('备份完全由你手动选择、核对和保存。');
  return {sync,invalidate};
}


export function createAiApi(token, fetcher = fetch) {
  if (!token || token === '__SKYPILOT_SESSION__') throw new Error('no_session');
  async function post(path, body, signal, revision) {
    const headers={'Content-Type':'application/json','X-SkyPilot-Session':token};
    if(path!=='/api/ai/status'){
      if(!Number.isSafeInteger(revision)||revision<1)throw new Error('invalid_revision');
      headers['X-SkyPilot-AI-Revision']=String(revision);
    }
    const res = await fetcher(path, {method:'POST',body:JSON.stringify(body),signal,
      mode:'same-origin',credentials:'omit',redirect:'error',cache:'no-store',
      headers});
    if (!res.ok) throw new Error('http_' + res.status);
    const json = await res.json();
    if (json?.ok !== true) throw new Error('invalid');
    return json;
  }
  return {
    status:signal=>post('/api/ai/status',{},signal),
    suggest:(task,text,signal,revision)=>post('/api/ai/suggest',{task,text},signal,revision)
  };
}

function checkedMode(data) {
  if(!Number.isSafeInteger(data?.configurationRevision)||data.configurationRevision<1||
     !['remote','mock','none'].includes(data.provider)||typeof data.configured!=='boolean'||
     (data.configured && (data.provider==='none'||!textIsValid(data.model,160)))||
     (!data.configured && data.provider!=='none')||
     (data.provider==='remote' && (typeof data.destination!=='string'||!data.destination.length||
       data.destination.length>260||!/^[a-z0-9.:[\]-]+$/i.test(data.destination))))throw new Error('invalid');
  return Object.freeze({...publicRoute(data),provider:data.provider,model:data.model||'',destination:data.destination||'',configured:data.configured,
    revision:data.configurationRevision});
}
const sameMode=(a,b)=>!!a&&!!b&&a.provider===b.provider&&a.model===b.model&&a.destination===b.destination&&a.revision===b.revision&&a.configured===b.configured&&sameRoute(a,b);

// A locator, not a verifier of claims: only show the exact string that accompanied
// the current completed request. No file handles, clipboard reads, storage, or API.
function installQuoteVerifier(doc,$,env) {
  const elem=name=>$('evidence'+(name?'-'+name:''));
  const [box,origin,query,selection,check,state,options,source]=
    ['', 'origin','query','selection','check','state','options','source'].map(elem);
  if([box,origin,query,selection,check,state,options,source].some(x=>!x)){
    if(box)box.hidden=true;
    return {reset(){},commit(){}};
  }
  let snapshot=null;
  const clearMatch=()=>{options.textContent='';source.textContent=box.open&&snapshot?snapshot.text:'';state.textContent='';};
  const reset=()=>{snapshot=null;box.open=false;box.hidden=true;origin.textContent='';query.value='';clearMatch();};
  const commit=(text,from,turn)=>{
    reset();
    snapshot=Object.freeze({text});
    origin.textContent='第 '+turn+' 轮实际提交的原文：'+from+'。只核对原话是否出现在这段文字中，不证明回答或推断正确。';
    box.hidden=false;
  };
  function showRange(snap,range) {
    const [a,b]=range, mark=doc.createElement('mark');
    mark.textContent=snap.text.slice(a,b);
    source.replaceChildren(doc.createTextNode(snap.text.slice(0,a)),mark,doc.createTextNode(snap.text.slice(b)));
    mark.scrollIntoView?.({block:'nearest'});
  }
  box.addEventListener('toggle',()=>{
    clearMatch();
    if(!box.open)query.value='';
  });
  query.addEventListener('input',clearMatch);
  selection.addEventListener('click',e=>{
    if(!e.isTrusted||!snapshot||!box.open)return;
    const selected=env.getSelection?.(),output=$('output');
    if(!selected||selected.isCollapsed||selected.rangeCount!==1||
       !output.contains(selected.anchorNode)||!output.contains(selected.focusNode)){
      clearMatch();state.textContent='请先在这份回答中划选一句原话，或手动输入要核对的文字。';return;
    }
    const literal=selected.getRangeAt(0).toString();
    if(!textIsValid(literal,400)||!isCompleteText(literal)||literal.includes('\r')){
      clearMatch();state.textContent='选区为空、超过 400 个 UTF-16 单元，或无法无损放入文本框。请另选一段完整原话。';return;
    }
    query.value=literal;clearMatch();selected.removeAllRanges();state.textContent='已带入选中文字。请点击定位。';check.focus();
  });
  check.addEventListener('click',e=>{
    if(!e.isTrusted||!snapshot||!box.open)return;
    const snap=snapshot, literal=query.value, hit=locateQuote(snap.text,literal);
    clearMatch();
    if(hit.status==='invalid'){state.textContent='请输入 1 到 400 个 UTF-16 单元的完整可见文字，不会截断。';return;}
    if(hit.status==='missing'){state.textContent='在本轮选段中未找到逐字出处。改写、大小写和标点变化均不会被视为原话。';return;}
    if(hit.status==='unique'){state.textContent='在本轮原文中只找到 1 处相同文字，已标出。不代表结论正确。';showRange(snap,hit.ranges[0]);return;}
    state.textContent='原文中有 '+hit.matchCount+' 处相同文字，不能自动认定所指位置。'+(hit.matchCount>hit.ranges.length?'仅列前 '+hit.ranges.length+' 处。':'请选择要查看的一处。');
    hit.ranges.forEach((range,i)=>{
      const item=doc.createElement('button');item.type='button';item.className='button button-secondary';
      item.textContent='查看第 '+(i+1)+' 处';
      item.setAttribute('aria-label',item.textContent+'，选段中起始偏移 '+range[0]+'（UTF-16，从 0 计）');
      item.addEventListener('click',ev=>{
        if(!ev.isTrusted||snapshot!==snap||query.value!==literal||!box.open)return;
        showRange(snap,range);state.textContent='正在查看第 '+(i+1)+' 处，共 '+hit.matchCount+' 处；位置由你选择。';
      });options.append(item);
    });
  });
  reset();return {reset,commit};
}

export function mountAiAssistant(doc, api, env = window) {
  const $ = id=>doc.getElementById('ai-'+id);
  const panel=$('assistant'), input=$('task'), source=$('source');
  if (!panel || panel.dataset.aiMounted) return;
  panel.dataset.aiMounted='true';
  const verifier=installQuoteVerifier(doc,$,env);
  let mode=null, lastVerifiedMode=null, reviewing=null, result='', clock=0, request=null, modeRequest=null, posted=false;
  let turn=0, resultMode=null, follow=null, sourceOrigin='本轮输入';
  const p=(key,text)=>{$(key).textContent=text;};
  const message=s=>p('state',s);
  const canUse=()=>Boolean(mode?.configured && ['remote','mock'].includes(mode.provider));
  const here = ()=>panel.contains(doc.activeElement);
  const focus = id=>$(id).focus({preventScroll:false});
  const occupied=()=>Boolean(input.value||source.value||reviewing||result||request||follow||$('follow-task').value);
  const backupUi=installDraftBackup(doc,panel,env,{
    snapshot:()=>({
      task:input.value,source:source.value,
      canBackup:Boolean((input.value.trim()||source.value.trim())&&!request&&!modeRequest&&!reviewing&&!follow&&!$('follow-task').value),
      canRestore:!occupied()&&!modeRequest
    }),
    restore:draft=>{
      if(occupied()||modeRequest)return false;
      const checked=prepareDraftBackup(draft.task,draft.source);if(!checked.ok)return false;
      input.value=checked.draft.task;source.value=checked.draft.source;
      sourceOrigin='已核对的本机草稿备份';changed();message('已恢复任务与原文；没有发送。请先核对本次接收方。');focus('task');return true;
    }
  });
  function render() {
    const have=textIsValid(input.value,limits.task)&&textIsValid(source.value,limits.text);
    $('preview').disabled=!have||!canUse()||Boolean(request)||Boolean(reviewing);
    $('sample').disabled=occupied();
    $('follow-panel').hidden=!follow;
    const resultReady=Boolean(result&&!modeRequest);
    $('follow-stage').disabled=!resultReady||Boolean(request)||Boolean(reviewing)||Boolean(follow)||Boolean($('follow-task').value);
    $('follow-preview').disabled=!follow||!textIsValid($('follow-task').value,limits.task)||!canUse()||Boolean(request)||Boolean(reviewing);
    $('clear').disabled=!input.value&&!source.value&&!result&&!reviewing&&!request&&!follow;
    $('review').hidden=!reviewing;
    $('confirm').disabled=!reviewing;
    $('refresh').disabled=Boolean(request)||Boolean(modeRequest);
    $('abort').hidden=!request;
    // While verifying a refreshed configuration, make old output unavailable to
    // copy/download/selection/native handoff. If the revision and every route
    // field match, the same completed result and quote snapshot can return.
    $('result').hidden=!resultReady;
    $('copy').disabled=!resultReady;
    $('download').disabled=!resultReady;
    p('task-limit',input.value.length+' / 240 个 UTF-16 单元');
    p('source-limit',source.value.length.toLocaleString('zh-CN')+' / 8,000 个 UTF-16 单元，不会自动截断。草稿只在当前页面保留；需要继续时可手动备份。');
    backupUi.sync();
  }
  function clearReview(){
    reviewing=null;
    for(const id of ['review-task','review-source','destination'])p(id,'');
  }
  function clearResult(){
    verifier.reset();result='';resultMode=null;p('output','');p('attribution','');
  }
  function invalidate() {
    ++clock; request?.abort(); request=null;posted=false;clearReview(); clearResult();
  }
  function changed() {
    const wasSending=Boolean(request);
    invalidate();backupUi.invalidate();
    message(problem(input.value,source.value) || (wasSending?'已取消等待；先前发出的内容无法撤回。请重新核对新草稿。':note));
    render();
  }
  function clearFollow(){follow=null;$('follow-task').value='';p('follow-origin','');p('follow-source','');}
  function clearAll(stopped) {
    const sent=Boolean(posted||result);
    invalidate();clearFollow();turn=0;sourceOrigin='本轮输入';input.value=''; source.value='';backupUi.invalidate(stopped);
    if(stopped && modeRequest) {
      modeRequest.abort(); modeRequest=null; p('status','模式检查已取消，请刷新模式。');
    }
    message(stopped||sent?'AI 面板已清空；已发出的内容、复制或下载不能撤回。':'AI 草稿已清空。');
    render();
  }
  function showMode() {
    const label=mode?.provider==='remote'?'在线模型 · '+inferenceLabel(mode):mode?.provider==='mock'?'本机模拟（mock） · 未连接在线模型':'未配置在线模型';
    p('status',label); $('setup').hidden=canUse();
  }
  function announceChange(){doc.dispatchEvent(new Event('skypilot:provider-changed'));}
  async function checkMode() {
    if(!api||request||modeRequest)return;
    // Even after an unavailable status response, compare the next success against
    // the last verified identity. Otherwise stale drafts could survive a provider
    // revision change that occurred while mode was temporarily unknown.
    const previous=mode||lastVerifiedMode,hadReview=Boolean(reviewing);
    // A mode refresh always invalidates pending authorization. A completed
    // answer is not a pending authorization: keep it locally until status is
    // verified, without rendering or exposing it to handoff during the check.
    ++clock;posted=false;clearReview();
    const control=new AbortController();modeRequest=control;mode=null;
    p('status','正在检查模型配置…'); message('只检查配置，不会发送任务或原文。'); render();
    try {
      const current=checkedMode(await api.status(control.signal));
      if(control!==modeRequest)return;
      if(previous&&!sameMode(previous,current)){announceChange();return;}
      mode=current;lastVerifiedMode=current;showMode();
      const retained=result&&previous&&sameMode(previous,current);
      message(problem(input.value,source.value)||(retained?
        '模型配置未更改，已保留上一轮建议和原文出处。'+(hadReview?'待发送核对已失效，请重新核对。':''):
        canUse()?note:'线上模型未连接。其他本机工具仍可使用。'));
    } catch {
      if(control!==modeRequest)return;
      clearResult();mode=null; p('status','无法确认模型状态'); $('setup').hidden=false;
      message('未发送原文。请从当前运行的本机启动器重新打开工作台，或刷新模式重试。');
    } finally { if(control===modeRequest){modeRequest=null;render();} }
  }
  function originOf(kind){return kind==='follow' ? follow?.origin : sourceOrigin;}
  function fields(kind){return kind==='follow'?{task:$('follow-task').value,text:follow?.text}:{task:input.value,text:source.value};}
  function matchesFields(r){const f=fields(r.kind);return r.task===f.task&&r.text===f.text&&r.origin===originOf(r.kind);}
  async function preview(kind='main') {
    if(!canUse()||request||reviewing)return;
    const f=fields(kind);if(!textIsValid(f.task,limits.task)||!textIsValid(f.text,limits.text))return;
    // Previewing (including a possible cancel) does not change which answer is
    // displayed. The verifier remains tied to that completed round only.
    // confirm() clears it before any new submission and provider change/Stop
    // still discard it entirely.
    const initial=mode,id=++clock,control=new AbortController();request=control;posted=false;
    const r=Object.freeze({...f,kind,origin:originOf(kind),mode:initial});
    message('正在核对接收方；没有发送任务或原文。'); render();
    try{
      const current=checkedMode(await api.status(control.signal));
      if(clock!==id||control!==request)return;
      if(!sameMode(initial,current)){announceChange();return;}
      if(!matchesFields(r)){message('草稿已更改，请重新核对。');return;}
      reviewing=r;p('review-task',r.task);p('review-source',r.text);
      const remote=initial.provider==='remote';
      p('destination',(remote?
        '接收方：在线模型服务 '+inferenceLabel(initial)+'（配置版本 '+initial.revision+'）。本次仅发送以下任务与原文。在线调用可能计费；发送后无法撤回。':
        '接收方：本机演示器（模型：'+initial.model+'）。以下任务和原文只交给本机，产生规则示例；不调用在线模型。')+
        ' 原文来源：'+r.origin+'。不附带其他历史。');
      p('confirm',remote?'确认发送给在线模型':'确认运行本机演示');message('尚未发送，请核对以下全文。');
    }catch{if(clock===id&&control===request)message('无法核对接收方；没有发送内容，请刷新模式。');}
    finally{if(clock===id&&control===request){request=null;render();if(reviewing)focus('review-title');}}
  }
  async function confirm() {
    const reviewed=reviewing;if(!reviewed||request)return;
    if(!sameMode(reviewed.mode,mode)||!matchesFields(reviewed)||!canUse()){clearReview();message('草稿已更改，请重新核对。');render();return;}
    const callerHere=here(),id=++clock,control=new AbortController();request=control;posted=false;
    clearReview();clearResult();message('正在复核接收方；任务与原文尚未发送。');render();if(callerHere)focus('abort');
    try {
      const current=checkedMode(await api.status(control.signal));
      if(clock!==id||control!==request)return;
      if(!sameMode(reviewed.mode,current)){announceChange();return;}
      if(!matchesFields(reviewed)){message('草稿已更改，本次没有发送。');return;}
      posted=true;message(current.provider==='remote'?'已提交在线模型请求，正在等待建议…':'正在运行本机演示，不连接在线模型…');
      const data=await api.suggest(reviewed.task,reviewed.text,control.signal,current.revision);
      if(clock!==id||control!==request)return;
      if(data.provider!==current.provider||!kinds.has(data.suggestion?.kind)||!textIsValid(data.suggestion?.text,limits.text))
        throw new Error('invalid');
      const after=checkedMode(await api.status(control.signal));
      if(clock!==id||control!==request)return;
      if(!sameMode(current,after)){announceChange();return;}
      turn++;result=data.suggestion.text;resultMode=current;p('output',result);
      verifier.commit(reviewed.text,reviewed.origin,turn);
      p('attribution',('第 '+turn+' 轮 · ')+(data.provider==='remote'?'在线服务返回 · '+inferenceLabel(current):'本机规则演示 · 不是在线模型回复')+' · '+kinds.get(data.suggestion.kind)+' · 原文来源：'+reviewed.origin);
      if(reviewed.kind==='follow')clearFollow();
      message('建议已生成。可核对后复制、下载，或选择这份回复另开一轮追问。');
    } catch(e) {
      if(clock!==id||control!==request)return;
      if(e?.message==='http_409'){announceChange();return;}
      clearResult();
      // Never render upstream errors, URLs, runtime secrets, or provider-supplied markup.
      const help = {http_408:'模型请求超时，请稍后重试。',http_413:'内容太长，请缩短后重新核对。',http_429:'请求过于频繁，请稍后重新核对。',
        http_403:'本机会话无效，请从启动器重新打开。',http_503:'服务未就绪，请检查模型配置。',http_502:'模型服务没有返回可用建议，请检查服务配置。',http_504:'模型请求超时，请稍后重试。'};
      message((help[e?.message]||'未取得有效建议，请检查配置或稍后重试。')+' 不会自动重发。');
    } finally{
      if(clock===id&&control===request){
        const move=doc.activeElement===$('abort');request=null;posted=false;render();
        if(move)focus(result?'result-title':reviewed.kind==='follow'?'follow-preview':'preview');
      }
    }
  }
  function cancelRequest(){
    if(!request)return;
    // Before the user confirms a new request, a cancelled status check should
    // not discard a different, already completed answer. A started submission
    // still takes the normal invalidation path.
    if(!posted&&result){++clock;request.abort();request=null;clearReview();
      message('已取消核对，本次没有发送；已保留上一轮建议和原文出处。');}
    else {const sent=posted;invalidate();
      message(sent?'已取消等待，之后的回复不会显示；已发送的内容不可撤回。':'已取消核对，本次没有发送。');}
    render();focus('preview');
  }
  input.addEventListener('input',changed);source.addEventListener('input',()=>{sourceOrigin='本轮输入';changed();});
  $('follow-stage').addEventListener('click',e=>{
    if(!e.isTrusted||!result||!resultMode||follow||$('follow-task').value||request||reviewing||modeRequest)return;
    // Capture only a selection wholly inside this answer; a stray document selection is never included.
    const selected=env.getSelection?.();let text=result;
    if(selected&&!selected.isCollapsed&&selected.rangeCount){
      if(selected.rangeCount!==1||!$('output').contains(selected.anchorNode)||!$('output').contains(selected.focusNode)){
        message('选区不完全在本轮回复内。请重新选取，或取消选区后使用整份回复。');return;}
      text=selected.getRangeAt(0).toString();
    }
    if(!textIsValid(text,limits.text)||!isCompleteText(text)){message('请选择完整且非空的文字。追问草稿未修改。');return;}
    const origin='第 '+turn+' 轮'+(resultMode.provider==='mock'?'本机模拟回复（非在线模型）':'在线模型回复')+(text===result?'全文':'选段');
    // Release the consumed output selection before focusing an empty textarea; otherwise
    // some Chromium configurations route its first edit to the old document selection.
    if(selected&&!selected.isCollapsed)selected.removeAllRanges();
    follow=Object.freeze({origin,text});p('follow-origin',origin+'。上面的原任务和原文不会被覆盖。');p('follow-source',text);
    render();message('已放入独立的追问草稿，未发送。只会使用这里显示的文字。');focus('follow-task');
  });
  $('follow-task').addEventListener('input',()=>{++clock;request?.abort();request=null;posted=false;clearReview();render();message(problem($('follow-task').value,'')||'追问已编辑，尚未发送。');});
  $('follow-preview').addEventListener('click',e=>{if(e.isTrusted)void preview('follow');});
  $('follow-clear').addEventListener('click',()=>{++clock;request?.abort();request=null;posted=false;clearReview();clearFollow();render();message('追问已清空，原任务和原文已保留。');focus(result?'follow-stage':'task');});
  $('sample').addEventListener('click',()=>{
    if(occupied())return;
    sourceOrigin='虚构交班示例';input.value='把下面的交班记录整理成待办清单，注明负责人和时间，缺失的写「待确认」。';
    source.value='【虚构交班示例】小林明早核对展台灯具。小周负责更新平面图，截止时间待定。周五前要提交物料清单，负责人尚未确定。';
    changed();message('已填入虚构示例；尚未发送。可以先修改。');focus('preview');
  });
  $('preview').addEventListener('click',e=>{if(e.isTrusted)void preview();});$('confirm').addEventListener('click',e=>{if(e.isTrusted)void confirm();});
  $('cancel').addEventListener('click',()=>{const followUp=reviewing?.kind==='follow';clearReview();message('已返回草稿；没有发送。');render();focus(followUp?'follow-task':'task');});
  $('abort').addEventListener('click',cancelRequest);$('clear').addEventListener('click',()=>{clearAll(false);focus('task');});
  $('refresh').addEventListener('click',checkMode);
  $('copy').addEventListener('click',async()=>{
    if(!result||modeRequest)return; const id=clock;
    try {await env.navigator.clipboard.writeText(result);if(id===clock)message('建议已复制到系统剪贴板。');}
    catch{if(id===clock)message('未能复制。可以选中建议全文手动复制，或下载 TXT。');}
  });
  $('download').addEventListener('click',()=>{
    if(!result||modeRequest)return;
    const anchor=doc.createElement('a');
    let url;
    try{
      url=env.URL.createObjectURL(new Blob([result],{type:'text/plain;charset=utf-8'}));
      anchor.href=url;anchor.download=fixedName;anchor.hidden=true;doc.body.append(anchor);anchor.click();
      message('新的 TXT 已交给浏览器下载，未核实保存位置。未改动原文。');
    }catch{message('下载未完成，可以选中建议全文手动复制。');}
    finally{anchor.remove(); if(url)env.setTimeout(()=>env.URL.revokeObjectURL(url),1000);}
  });
  doc.addEventListener('skypilot:stop',()=>clearAll(true));
  doc.addEventListener('skypilot:provider-changed',()=>{
    clearAll(true);mode=null;lastVerifiedMode=null;showMode();p('status','连接设置已更改，正在刷新模式…');
    if(api)void checkMode();message('连接设置已更改。旧草稿、核对和回复已清空，请重新选择并核对。');
  });
  doc.addEventListener('skypilot:prepare-synthetic-check',event=>{
    // Reject an occupied draft/result, local mock, missing/stale revision, or
    // concurrent status check without altering anything already on screen.
    if(!event.cancelable||!mode?.configured||mode.provider!=='remote'||modeRequest||
       event.detail?.revision!==mode.revision||occupied())return;
    input.value=setupSample.task;source.value=setupSample.text;sourceOrigin='内置合成测试样例';
    changed();message('这是虚构样例，未发送。先核对服务、模型和全文；确认后才会调用在线服务，可能计费。');
    event.preventDefault();focus('preview');
  });
  doc.addEventListener('skypilot:ai-draft',event=>{
    const t=event.detail?.text;
    if(!textIsValid(t,limits.text)||source.value||request||reviewing||
       (['localDictation','localDocument'].includes(event.detail?.origin) && occupied()))return;
    source.value=t;sourceOrigin=({vision:'已核对的识图文字',speech:'已选择的语音草稿',mockSpeech:'含本机模拟转写的已选语音草稿',mockVision:'本机模拟识图结果',localOcr:'已人工核对的本机 OCR 文字',localDictation:'已核对的本机离线转写文字',localDocument:'已核对的本机文档选段'})[event.detail?.origin]||'手动选取的文字'; changed();message('已接收你选定的文字，只填入草稿，尚未发送。');
    event.preventDefault();focus('source');
  });
  env.addEventListener('pagehide',()=>clearAll(true));
  env.addEventListener('pageshow',e=>{if(e.persisted){clearAll(true);void checkMode();}});
  render();
  if(api)void checkMode();
  else{showMode();p('status','本机会话不可用');message('请从本机启动器打开工作台。');$('refresh').disabled=true;}
}

if(typeof document!=='undefined'){
  let api=null;
  if(['http:','https:'].includes(location.protocol)&&sessions.has(location.hostname)) {
    try{api=createAiApi(document.querySelector('meta[name="skypilot-session"]')?.content);}catch{/* no local session */}
  }
  mountAiAssistant(document,api);
}
