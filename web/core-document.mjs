// User-selected Word / PowerPoint / UTF-8 note body -> local read-only preview -> user-selected excerpt.
// Nothing is read on selection, and no model or office application is invoked here.
import {localFileLabel} from "./local-file-label.mjs";
import {selectedExcerptDraft} from "./core-checklist-state.mjs";
const MAX_FILE=4*1024*1024, MAX_TEXT=30_000, MAX_DRAFT=8_000, MAX_RESPONSE=256*1024;
const modules=new WeakMap();
const invalid=/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u;
const wellFormed=s=>typeof s.isWellFormed==='function'?s.isWellFormed():!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(s);
// Manual line selection is a keyboard-accessible alternative to a browser's
// readonly-textarea caret. Never infer or select a range automatically.
export function lineExcerpt(raw,start,end){
  const canonical=v=>typeof v==='string'&&/^[1-9][0-9]{0,4}$/u.test(v);
  if(typeof raw!=='string'||raw.length>MAX_TEXT||!wellFormed(raw)||invalid.test(raw)||!canonical(start)||!canonical(end))return null;
  const lines=raw.split('\n'),a=Number(start),b=Number(end);
  if(a>b||b>lines.length)return null;
  const text=lines.slice(a-1,b).join('\n');
  return text.trim()&&text.length<=MAX_DRAFT&&wellFormed(text)?{text,start:a,end:b}:null;
}
function loopback(win){
  try{return win.isSecureContext&&win.self===win.top&&['http:','https:'].includes(win.location.protocol)&&
    ['127.0.0.1','localhost','[::1]'].includes(win.location.hostname)&&!win.location.username&&!win.location.password;
  }catch{return false;}
}
function displayName(f){return localFileLabel(f.name);}
// Office formats use one fixed loopback route each. Plain notes stay entirely
// in the browser; malformed files never fall back to another reader.
const MAX_NOTE_BYTES=128*1024, MAX_CLIPS=3;
const NOTE=Object.freeze({name:'UTF-8 笔记 (.txt/.md/.markdown)'});
export function decodeNote(bytes){
  if(!(bytes instanceof Uint8Array)||!bytes.length||bytes.length>MAX_NOTE_BYTES)throw Error('note_size');
  let t;
  try{t=new TextDecoder('utf-8',{fatal:true}).decode(bytes);}catch{throw Error('note_encoding');}
  // Only a single leading UTF-8 BOM is skipped by the decoder. Never replace
  // bad bytes, silently truncate or render Markdown as HTML.
  if(invalid.test(t)||t.includes('\ufeff'))throw Error('note_controls');
  t=t.replace(/\r\n?/gu,'\n'); // identical offsets to the actual textarea
  if(t.length>MAX_TEXT)throw Error('note_length');
  if(!t.trim())throw Error('note_empty');
  return t;
}
export function assembleExcerpts(list){
  if(!Array.isArray(list)||!list.length||list.length>MAX_CLIPS)return null;
  const parts=[];
  for(const t of list){
    if(typeof t!=='string'||!t.trim()||t.length>MAX_DRAFT||!wellFormed(t)||invalid.test(t))return null;
    parts.push('【摘录 '+(parts.length+1)+'】\n'+t);
  }
  const text=parts.join('\n\n');
  return text.length<=MAX_DRAFT?text:null;
}
// A download is only possible for the current, exactly reviewed whole basket,
// and only when the local text reader would reproduce the exact bytes/text.
export function reviewedHandoverDownload(clips,reviewed){
  const current=assembleExcerpts(clips);
  if(!current||current!==reviewed)return null;
  const bytes=new TextEncoder().encode(current);
  try{if(decodeNote(bytes)!==current)return null;}catch{return null;}
  return Object.freeze({filename:'SkyPilot-交班摘录.txt',mediaType:'text/plain;charset=utf-8',bytes});
}
const DOCX=Object.freeze({name:'Word (.docx)',path:'/api/docx/read',provider:'local-docx',counts:['paragraphs','tableRows']});
const PPTX=Object.freeze({name:'PowerPoint (.pptx)',path:'/api/pptx/read',provider:'local-pptx',counts:['paragraphs','slides','hiddenSlides']});
function kindOf(f){return /\.docx$/iu.test(f.name)?DOCX:/\.pptx$/iu.test(f.name)?PPTX:/\.(?:txt|md|markdown)$/iu.test(f.name)?NOTE:null;}
function validated(j,kind){
  if(kind!==DOCX&&kind!==PPTX)throw Error('response');
  const fields=['ok','text','provider','limitations',...kind.counts];
  if(!j||typeof j!=='object'||Array.isArray(j)||Object.keys(j).length!==fields.length||
      !fields.every(k=>Object.hasOwn(j,k))||j.ok!==true||j.provider!==kind.provider||
      typeof j.text!=='string'||j.text.length>MAX_TEXT||!wellFormed(j.text)||invalid.test(j.text)||
      !kind.counts.every(k=>Number.isSafeInteger(j[k])&&j[k]>=0)||
      (kind===PPTX&&(j.slides+j.hiddenSlides>64||(!j.slides&&(j.paragraphs!==0||j.text!==''))||(j.paragraphs===0)!==(j.text==='')))||
      !Array.isArray(j.limitations)||j.limitations.length<1||j.limitations.length>16||
      !j.limitations.every(s=>typeof s==='string'&&s.trim()&&s.length<=240&&wellFormed(s)&&
        !invalid.test(s)&&!/[\t\r\n]/u.test(s)))throw Error('response');
  return j;
}
async function readReply(res,kind){
  if(!res.ok)throw Error('http_'+res.status);
  if(res.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json'||
      Number(res.headers.get('content-length')||0)>MAX_RESPONSE||!res.body)throw Error('response');
  const reader=res.body.getReader(),decoder=new TextDecoder('utf-8',{fatal:true});
  let size=0,parts=[];
  try{
    for(;;){const {value,done}=await reader.read();if(done)break;size+=value.length;
      if(size>MAX_RESPONSE){await reader.cancel();throw Error('response');}
      parts.push(decoder.decode(value,{stream:true}));
    }
    parts.push(decoder.decode());return validated(JSON.parse(parts.join('')),kind);
  }finally{reader.releaseLock();}
}
const messages={
  note_encoding:'不是有效的 UTF-8 文字。请在编辑器另存 UTF-8 副本；不会猜编码。',
  note_controls:'笔记含不支持的控制字符、方向控制符或内嵌字节序标记，未显示或传递内容。',
  note_size:'笔记须非空且不超过 128 KiB，不会读取缩略或截断版本。',
  note_length:'笔记正文超过 30,000 个 UTF-16 单元，没有截断显示。',
  note_empty:'笔记中没有可选取的非空文字。',
  http_400:'无法解析为受支持的 DOCX 正文。非标准文件、复杂样式或修订可能不受支持；可另存干净副本，或手动复制所需段落。',
  http_413:'文档或解压后的内容超过限制，没有截断显示。请选择更小的文档。',
  http_408:'本机提取已取消或超时，没有结果，也不会自动重试。',
  http_429:'本机正在处理另一份文档。不会自动重试。',
  http_401:'本机会话已失效，请从启动器重新打开。',
  http_403:'本机会话已失效，请从启动器重新打开。'
};

export function mountCoreDocument(root) {
  if(!root)return null;if(modules.has(root))return modules.get(root);
  const doc=root.ownerDocument,win=doc.defaultView,wrap=root.closest('details'),listeners=new AbortController();
  const token=doc.querySelector('meta[name="skypilot-session"]')?.content;
  const available=!!(loopback(win)&&token&&token!=='__SKYPILOT_SESSION__');
  const node=(tag,parent,text='',key='',cls='')=>{const n=doc.createElement(tag);if(key)n.id='cd-'+key;
    if(cls)n.className=cls;if(text)n.textContent=text;parent.append(n);return n;};
  const btn=(parent,key,text)=>{const n=node('button',parent,text,key);n.type='button';return n;};
  const on=(where,event,fn)=>where.addEventListener(event,fn,{signal:listeners.signal});
  const host=node('div',root,'','','cv-panel-content');
  node('h3',host,'从工作文档中选一段');
  node('p',host,'选一份会议纪要、方案或交接稿。TXT / Markdown 以 UTF-8 在浏览器内当作纯文字读取，不渲染、不打开链接，不发送给本机服务。点击「本机提取正文」后，只有这份 DOCX 或 PPTX 的完整副本会交给本机服务；不交给模型，不改原件。PowerPoint 仅提取可见幻灯片支持的正文文字，不放映或渲染，不提取演讲者备注或隐藏页正文，也不访问外部链接。');
  const label=node('label',host,'选择一份文档：DOCX / PPTX ≤ 4 MiB；TXT / MD / Markdown ≤ 128 KiB','','cv-label');
  const file=node('input',label,'','file');file.type='file';file.accept='.txt,.md,.markdown,.docx,.pptx,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation';
  const meta=node('p',host,'尚未选择文档。','file-meta','cv-meta');
  const actions=node('div',host,'','','cv-toolbar');
  const extract=btn(actions,'extract','本机提取正文'),clear=btn(actions,'clear','取消并清空文档');
  const result=node('section',host,'','result','cv-result');result.hidden=true;
  node('h4',result,'正文预览（只读）');const stats=node('p',result,'','stats','cv-meta');
  const bodyLabel=node('label',result,'在正文中选中要交给助手的部分；不会自动选取全文。','','cv-label');
  const body=node('textarea',bodyLabel,'','body');body.rows=8;body.readOnly=true;body.autocomplete='off';body.spellcheck=false;body.dir='auto';
  node('p',result,'这不是原版预览或放映，只显示支持的正文。可见幻灯片数指未标记隐藏的页数，不代表每页都能提取到文字。下面列出对应格式的读取限制。','','cv-meta');
  const warnings=node('ul',result,'','limitations');
  const count=node('p',result,'','selection','cv-meta');
  const stage=btn(result,'stage','核对当前选段');
  const linePanel=node('details',result,'','line-panel','cv-review');
  node('summary',linePanel,'也可以按正文行号选择（不用拖动）');
  node('p',linePanel,'每个正文换行算一行，不是 Word 页码或幻灯片编号。手动填写首、尾行号，核对确切文字后再决定是否填入草稿。','','cv-meta');
  const lineInfo=node('p',linePanel,'','line-info','cv-meta');
  const lineActions=node('div',linePanel,'','','cv-toolbar');
  const startLabel=node('label',lineActions,'从第几行','','cv-label');
  const lineStart=node('input',startLabel,'','line-start');lineStart.type='text';lineStart.inputMode='numeric';lineStart.autocomplete='off';lineStart.size=5;
  const endLabel=node('label',lineActions,'到第几行（含）','','cv-label');
  const lineEnd=node('input',endLabel,'','line-end');lineEnd.type='text';lineEnd.inputMode='numeric';lineEnd.autocomplete='off';lineEnd.size=5;
  const stageLines=btn(linePanel,'stage-lines','按行号核对选段');
  const lineState=node('p',linePanel,'','line-state','cv-meta');lineState.setAttribute('role','status');
  const review=node('section',result,'','review','cv-review');review.hidden=true;
  node('h4',review,'将填入草稿的确切文字');const exact=node('pre',review,'','excerpt');exact.dir='auto';
  node('p',review,'只填入空白草稿，不把源文件或周围段落发给模型。要发给模型，需要另行确认。','','cv-meta');
  const handoff=btn(review,'handoff','确认选段，填入空 AI 草稿（不发送）');
  const add=btn(review,'clip-add','保留这段，再选其他摘录（不发送）');
  const tray=node('section',host,'','clips','cv-result');tray.hidden=true;
  node('h4',tray,'交班摘录篮（仅本页）');
  node('p',tray,'依次保留最多三段；可以来自不同文档。只保留你核对的原话，不带文件名。换文件保留摘录，关闭本面板或停止会清空。','','cv-meta');
  const clipList=node('ol',tray,'','clip-list');
  node('p',tray,'原话本身就是待办？可手动勾选其中一行不超过 240 个 UTF-16 单元的摘录，核对后填入今日事项空输入。多行或更长摘录请先手动整理；不会自动拆成任务。','','cv-meta');
  const taskPreviewButton=btn(tray,'tasks-preview','核对勾选的待办原话');
  const taskReview=node('section',tray,'','tasks-review','cv-review ai-inset');taskReview.hidden=true;
  node('h4',taskReview,'将填入今日事项的文字（尚未添加）');
  const taskExact=node('pre',taskReview,'','tasks-exact');taskExact.dir='auto';
  const taskHandoff=btn(taskReview,'tasks-handoff','确认填入清单输入（不添加）');
  const taskCancel=btn(taskReview,'tasks-cancel','返回选择，不填入');
  const clipPreview=btn(tray,'clips-preview','核对合并后的草稿全文');
  const clipClear=btn(tray,'clips-clear','清空摘录篮');
  const clipReview=node('section',tray,'','clips-review','cv-review');clipReview.hidden=true;
  node('h4',clipReview,'请核对完整文字（含摘录编号）');
  const clipExact=node('pre',clipReview,'','clips-exact');clipExact.dir='auto';
  const clipSend=btn(clipReview,'clips-handoff','确认合并，填入空 AI 草稿（不发送）');
  const clipSave=btn(clipReview,'clips-download','确认下载交班 TXT 副本（不发送）');
  node('p',clipReview,'可直接保存你核对的完整文字，再用本机文档工具打开该 TXT。不依赖模型或空 AI 草稿，不含文件名、未选段或模型设置；不自动保存。','','cv-meta');
  const clipCancel=btn(clipReview,'clips-cancel-review','返回摘录篮，不下载或交接');
  const clipStatus=node('p',tray,'','clips-state','cv-meta');clipStatus.setAttribute('role','status');
  let clips=[],clipSnapshot=null,taskChecks=[],taskSnapshot=null;
  const downloadUrls=new Set();
  function releaseDownload(url){if(downloadUrls.delete(url)){try{win.URL.revokeObjectURL(url);}catch{}}}
  function clearClipReview(){
    clipSnapshot=null;clipExact.textContent='';clipReview.hidden=true;clipSave.disabled=true;
  }
  function clearTaskReview(){
    taskSnapshot=null;taskExact.textContent='';taskReview.hidden=true;taskHandoff.disabled=true;
  }
  function paintTaskControls(){
    const t=selectedExcerptDraft(clips,taskChecks);
    taskPreviewButton.disabled=!t;
    if(taskSnapshot&&(taskSnapshot.text!==t||taskSnapshot.mask!==taskChecks.join(',')))clearTaskReview();
  }
  function repaintClips(){
    clearClipReview();clearTaskReview();taskChecks=clips.map(()=>false);clipList.replaceChildren();paintTaskControls();
    tray.hidden=!clips.length;clipStatus.textContent=clips.length?'已保留 '+clips.length+' / 3 段。':'';
    clips.forEach((t,i)=>{
      const item=node('li',clipList);node('pre',item,t).dir='auto';
      const lab=node('label',item,'','','cv-label');
      const tick=node('input',lab,'','task-check-'+(i+1));tick.type='checkbox';
      tick.disabled=!selectedExcerptDraft([t],[true]);
      node('span',lab,tick.disabled?'此段不能直接作为一条待办（多行、超限或无效文字）':'选为今日事项原话 '+(i+1));
      tick.onchange=e=>{
        if(!e.isTrusted||!tick.isConnected||tick.disabled){tick.checked=!!taskChecks[i];return;}
        taskChecks[i]=tick.checked;clearTaskReview();paintTaskControls();
        clipStatus.textContent='待办选择已更新，尚未填入清单。';
      };

      const del=btn(item,'clip-remove-'+(i+1),'移除摘录 '+(i+1));
      // This button exists only for this render; detached nodes cannot edit a later basket.
      del.onclick=e=>{if(e.isTrusted&&del.isConnected){clips.splice(i,1);repaintClips();paint();
        (clipList.querySelector('button')||(!tray.hidden&&clipPreview)||file).focus();
        say('已移除所选摘录；此前核对的合并草稿已失效。');}};
    });
  }
  const note=node('p',host,'','state','cv-message');note.setAttribute('role','status');note.setAttribute('aria-live','polite');
  let selected=null,rawText='',preview=false,staged=null,active=null,reading=null,generation=0,disposed=false;
  const say=t=>{note.textContent=t;};
  function clearReview(){staged=null;exact.textContent='';review.hidden=true;}
  function clearPreview(){rawText='';preview=false;body.value='';stats.textContent='';warnings.replaceChildren();lineStart.value=lineEnd.value='';lineState.textContent='';linePanel.open=false;clearReview();}
  function reset(message){
    generation++;active?.abort();active=null;
    if(reading?.readyState===1){try{reading.abort();}catch{/* already stopped */}}
    reading=null;selected=null;file.value='';meta.textContent='尚未选择文档。';clearPreview();say(message);paint();
  }
  function selectedRange(){
    if(!preview||body.value!==rawText)return null;const a=body.selectionStart,b=body.selectionEnd;
    if(!Number.isInteger(a)||!Number.isInteger(b)||a<0||b<=a||b>rawText.length)return null;
    return {a,b};
  }
  function paint(){
    file.disabled=!available;extract.disabled=!available||!selected||!!active;
    clear.disabled=!selected&&!active&&!preview&&!file.value;result.hidden=!preview;
    const range=selectedRange(),n=range?range.b-range.a:0;
    const lines=preview?lineExcerpt(rawText,lineStart.value,lineEnd.value):null;
    if(staged&&(staged.g!==generation||(staged.mode==='lines'?
      (!lines||lines.start!==staged.start||lines.end!==staged.end||lines.text!==staged.text):
      (!range||range.a!==staged.a||range.b!==staged.b))))clearReview();
    lineInfo.textContent=preview?'本次文字共 '+rawText.split('\n').length.toLocaleString('zh-CN')+' 行（含空行）。':'';
    stageLines.disabled=!lines;
    count.textContent=n?'已选 '+n.toLocaleString('zh-CN')+' / 8,000 个 UTF-16 单元。':'尚未选择正文片段（最多 8,000 个 UTF-16 单元）。';
    const text=range&&n<=MAX_DRAFT?rawText.slice(range.a,range.b):'';
    if(n>MAX_DRAFT)count.textContent+=' 选段太长，请缩小范围；不会截断。';
    else if(text&&!wellFormed(text))count.textContent+=' 选区截断了一个字符，请重新选择。';
    stage.disabled=!text.trim()||!wellFormed(text);review.hidden=!staged;
    handoff.disabled=!staged||!doc.getElementById('ai-assistant');
    add.disabled=!staged||clips.length>=MAX_CLIPS||!assembleExcerpts([...clips,staged.text]);
    add.title=clips.length>=MAX_CLIPS?'已达三段上限，请先移除一段。':(staged&&add.disabled?'合并后超过 8,000 个 UTF-16 单元（包含编号）。':'');
    if(staged&&add.disabled)say(add.title+' 本段仍可单独填入空草稿。');
  }
  function accept(f){
    reset('');if(!f)return;
    if(!available){say('请从本机启动器打开工作台。');return;}
    const kind=kindOf(f);if(!kind||!(f.size>0&&f.size<=(kind===NOTE?MAX_NOTE_BYTES:MAX_FILE))){
      say('只接受非空的 DOCX/PPTX（最多 4 MiB）或 TXT/MD/Markdown（最多 128 KiB）。文件内容未读取。');return;
    }
    selected={f,kind};meta.textContent='已选「'+displayName(f)+'」 · '+kind.name+' · '+f.size.toLocaleString('zh-CN')+' 字节。尚未读取正文。';
    say(kind===NOTE?'点击「本机提取正文」才会在浏览器内读取；文件不会上传。':'点击「本机提取正文」才会把这份文档交给本机服务。');paint();
  }
  function readFile(f,c,raw=false){
    return new Promise((resolve,reject)=>{
      if(c.signal.aborted){reject(Error('cancelled'));return;}
      const r=new win.FileReader();reading=r;
      const stop=()=>{try{r.abort();}catch{}};
      c.signal.addEventListener('abort',stop,{once:true});
      r.onload=()=>{
        if(raw){const b=r.result;if(b instanceof ArrayBuffer&&b.byteLength===f.size)resolve(new Uint8Array(b));else reject(Error('file'));return;}
        const s=r.result,split=typeof s==='string'?s.indexOf(','):-1;
        if(split<0||!s.slice(0,split).endsWith(';base64')||s.length-split-1!==Math.ceil(f.size/3)*4)reject(Error('file'));
        else resolve(s.slice(split+1));
      };
      r.onerror=()=>reject(Error('file'));r.onabort=()=>reject(Error('cancelled'));
      r.onloadend=()=>{c.signal.removeEventListener('abort',stop);if(reading===r)reading=null;};
      if(raw)r.readAsArrayBuffer(f);else r.readAsDataURL(f);
    });
  }
  const alive=(c,g)=>!disposed&&active===c&&generation===g&&!c.signal.aborted&&root.isConnected&&(!wrap||wrap.open);
  on(file,'click',()=>reset('正在选择文档；旧预览与待核对选段已清空。'));
  on(file,'change',()=>{const set=file.files;accept(set?.length===1?set[0]:null);});
  on(file,'cancel',()=>reset('已取消选择，未读取新文档。'));
  on(clear,'click',()=>reset('已清空本机文档预览和待核对选段。'));
  on(extract,'click',async e=>{
    if(!e.isTrusted||extract.disabled||!selected||!available||(wrap&&!wrap.open))return;
    const {f,kind}=selected,g=++generation,c=new AbortController();active=c;clearPreview();
    meta.textContent='正在本机读取「'+displayName(f)+'」。';say('只在本机提取 '+kind.name+' 正文…');paint();
    const timer=win.setTimeout(()=>{if(alive(c,g))reset(messages.http_408);},22_000);
    try{
      const data=await readFile(f,c,kind===NOTE);if(!alive(c,g))return;
      let j;
      if(kind===NOTE){
        j={text:decodeNote(data),limitations:['UTF-8 纯文字，不展示 Markdown 排版、不执行 HTML、不打开链接。换行统一为 LF；不读取附件或同目录文件。']};
      }else{
      const reply=await win.fetch(kind.path,{method:'POST',mode:'same-origin',credentials:'omit',redirect:'error',cache:'no-store',
        headers:{'Content-Type':'application/json','X-SkyPilot-Session':token},body:JSON.stringify({base64:data}),signal:c.signal});
      if(!alive(c,g))return;
      j=await readReply(reply,kind);if(!alive(c,g))return;
      }
      // HTML textareas normalize CR/CRLF to LF. Excerpts are always taken from the
      // actual visible preview rather than from incompatible offsets into the original.
      body.value=j.text;rawText=body.value;body.setSelectionRange(0,0);preview=true;
      stats.textContent='本机提取 · '+(kind===NOTE?'浏览器内读取 UTF-8 笔记':kind===PPTX?'可见幻灯片 '+j.slides+' · 已跳过隐藏幻灯片 '+j.hiddenSlides+' · 正文段落 '+j.paragraphs:'正文段落 '+j.paragraphs+' · 表格行 '+j.tableRows)+' · '+rawText.length.toLocaleString('zh-CN')+' 个 UTF-16 单元。';
      for(const warning of j.limitations)node('li',warnings,warning);
      selected=null;file.value='';meta.textContent='已释放所选 '+kind.name+'；本页只保留提取结果。';
      say(rawText.trim()?'正文只在本页显示。请选中所需片段，再点击「核对当前选段」。':'未提取到非空正文。请查看限制；没有内容可以交给助手。');
    }catch(x){if(alive(c,g)){clearPreview();meta.textContent='已尝试本机提取「'+displayName(f)+'」，未改动原件。可清空或重新选择。';say(x?.message==='http_400'&&kind===PPTX?'无法解析为受支持的 PPTX 正文。复杂版式、非标准文件或不受支持的结构可能无法读取；可另存干净副本或手动复制段落。':(messages[x?.message]||'未得到可验证的完整正文，未显示或传递内容。'));}}
    finally{win.clearTimeout(timer);if(active===c){active=null;c.abort();paint();}}
  });
  for(const ev of ['select','keyup','pointerup','input','selectionchange'])on(body,ev,paint);
  on(doc,'selectionchange',()=>{if(preview)paint();});
  on(stage,'click',e=>{
    if(!e.isTrusted||stage.disabled)return;const r=selectedRange();if(!r)return;
    const text=rawText.slice(r.a,r.b);if(!text.trim()||text.length>MAX_DRAFT||!wellFormed(text))return;
    staged={...r,text,g:generation,mode:'selection'};exact.textContent=text;say('请核对这段文字。尚未填入草稿，也未发给任何模型。');paint();
  });
  for(const field of [lineStart,lineEnd])on(field,'input',()=>{
    if(staged?.mode==='lines')clearReview();
    const value=preview?lineExcerpt(rawText,lineStart.value,lineEnd.value):null;
    lineState.textContent=value?'所选行号范围有效。点击核对确切文字。':'请输入有效的首尾行号；选段必须非空且最多 8,000 个 UTF-16 单元。';
    paint();
  });
  on(stageLines,'click',e=>{
    if(!e.isTrusted||stageLines.disabled||!preview)return;
    const lines=lineExcerpt(rawText,lineStart.value,lineEnd.value);if(!lines)return;
    staged={...lines,g:generation,mode:'lines'};exact.textContent=lines.text;
    lineState.textContent='已固定你选择的行号范围。仍未填入或发送。';
    say('请核对这段文字。尚未填入草稿，也未发给任何模型。');paint();
  });
  function transfer(text){
    const occupied=(id)=>doc.getElementById(id)?.value;
    if(occupied('ai-task')||occupied('ai-source')||occupied('ai-follow-task')||
        ['ai-review','ai-result','ai-follow-panel','ai-abort'].some(k=>doc.getElementById(k)?.hidden===false)){
      say('AI 助手已有草稿、回复或追问，未覆盖；本机选段仍在。');return false;
    }
    const took=!doc.dispatchEvent(new win.CustomEvent('skypilot:ai-draft',
      {cancelable:true,detail:{origin:'localDocument',text}}));
    say(took?'选段已填入空白 AI 草稿，未发送；文档本身不会交给模型。':'AI 助手未接收选段，没有覆盖或发送内容。');
    return took;
  }
  on(handoff,'click',e=>{
    if(!e.isTrusted||!staged||handoff.disabled)return;paint();if(!staged)return;
    if(transfer(staged.text)){clearReview();paint();}
  });
  on(add,'click',e=>{
    if(!e.isTrusted)return;paint();if(!staged||add.disabled)return;
    const next=[...clips,staged.text];if(!assembleExcerpts(next))return;
    clips=next;clearReview();repaintClips();paint();say('已保留核对的选段。可以选择另一份文档，或核对摘录篮。');clipPreview.focus();
  });
  on(clipClear,'click',e=>{if(!e.isTrusted)return;clips=[];repaintClips();paint();say('摘录篮已清空，当前文档未清空。');file.focus();});
  on(clipPreview,'click',e=>{
    if(!e.isTrusted||tray.hidden)return;
    clipSnapshot=assembleExcerpts(clips);if(!clipSnapshot)return;
    clipExact.textContent=clipSnapshot;clipReview.hidden=false;clipSave.disabled=!reviewedHandoverDownload(clips,clipSnapshot);
    clipStatus.textContent=clipSave.disabled?'此文字包含本机 TXT 不能完整重读的符号；无法下载 TXT 副本。':'请逐字核对；仍未下载、填入草稿或发送。';clipSend.focus();
  });
  on(clipSend,'click',e=>{
    if(!e.isTrusted||!clipSnapshot||clipReview.hidden||clipSnapshot!==assembleExcerpts(clips))return;
    if(transfer(clipSnapshot)){clips=[];repaintClips();paint();}
    else clipStatus.textContent='未写入 AI 草稿；已核对的摘录仍在。';
  });
  on(taskPreviewButton,'click',e=>{
    if(!e.isTrusted||taskPreviewButton.disabled||tray.hidden)return;
    const text=selectedExcerptDraft(clips,taskChecks);if(!text)return;
    taskSnapshot={text,mask:taskChecks.join(',')};taskExact.textContent=text;
    taskReview.hidden=false;taskHandoff.disabled=false;
    clipStatus.textContent='请核对这些原话，不含摘录编号；尚未填入或添加。';taskHandoff.focus();
  });
  on(taskCancel,'click',e=>{
    if(!e.isTrusted)return;clearTaskReview();clipStatus.textContent='已取消核对，摘录与选项仍保留。';taskPreviewButton.focus();
  });
  on(taskHandoff,'click',e=>{
    if(!e.isTrusted||taskHandoff.disabled||taskReview.hidden||!taskSnapshot||disposed||!root.isConnected||(wrap&&!wrap.open))return;
    if(taskSnapshot.text!==selectedExcerptDraft(clips,taskChecks)||taskSnapshot.mask!==taskChecks.join(','))return;
    const taken=!doc.dispatchEvent(new win.CustomEvent('skypilot:checklist-input',
      {cancelable:true,detail:{origin:'localDocument',text:taskSnapshot.text}}));
    if(taken){clearTaskReview();clipStatus.textContent='已填入今日事项输入，尚未添加。摘录篮仍保留。';}
    else clipStatus.textContent='今日事项已有待处理内容、容量不足或未打开；未覆盖或添加，摘录仍在。';
  });
  on(clipCancel,'click',e=>{
    if(!e.isTrusted||clipReview.hidden)return;
    clearClipReview();clipStatus.textContent='已取消合并核对，摘录篮仍在。';clipPreview.focus();
  });
  on(clipSave,'click',e=>{
    if(!e.isTrusted||clipSave.disabled||clipReview.hidden||!clipSnapshot||disposed||!root.isConnected||(wrap&&!wrap.open))return;
    const fileData=reviewedHandoverDownload(clips,clipSnapshot);if(!fileData)return;
    let url,a;
    try{
      url=win.URL.createObjectURL(new win.Blob([fileData.bytes],{type:fileData.mediaType}));downloadUrls.add(url);
      a=doc.createElement('a');a.href=url;a.download=fileData.filename;a.hidden=true;host.append(a);a.click();
      clipStatus.textContent='已交给浏览器下载交班 TXT 副本；未核实保存位置。摘录篮仍在，未发送给模型。';
    }catch{clipStatus.textContent='下载请求失败；摘录篮仍在，可以重新核对。';}
    finally{a?.remove();if(url)win.setTimeout(()=>releaseDownload(url),1000);}
  });
  const stop=()=>{for(const url of downloadUrls)releaseDownload(url);clips=[];repaintClips();reset('已停止，文档、提取结果、摘录篮和待核对选段已清空。');};
  on(doc,'skypilot:stop',stop);on(doc,'skypilot:provider-changed',stop);
  if(wrap)on(wrap,'toggle',()=>{if(!wrap.open)stop();});
  on(win,'pagehide',stop);
  const instance={stop,dispose(){disposed=true;stop();listeners.abort();host.remove();modules.delete(root);}};
  modules.set(root,instance);say(available?'先选择一份 DOCX、PPTX、TXT 或 Markdown。不读取其他文件，也不调用在线模型。':'请从本机启动器打开工作台。');paint();return instance;
}
if(typeof document!=='undefined')mountCoreDocument(document.getElementById('core-document'));
