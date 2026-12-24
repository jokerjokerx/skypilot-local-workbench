// Optional local page tool. Hand-carried snapshot only: no provider, background persistence, clipboard read or external action.
import {localFileLabel} from "./local-file-label.mjs";
import {limits,emptyChecklist,previewAddition,confirmAddition,setChecked,editItem,removeItem,
        previewClear,confirmClear,stopChecklist,exportPlainText,snapshotMaxBytes,exportChecklistSnapshot,previewChecklistRestore,confirmChecklistRestore,previewExcerptInput} from './core-checklist-state.mjs';
const mounted=new WeakMap();
const messages={
  empty:'没有非空事项。',input_type:'输入必须是文字。',multiline:'一条事项不能包含换行。',
  invalid_text:'有不支持的控制符、分隔符或不完整字符。',draft_changed:'输入已变化，请重新预览。',
  snapshot_size:'只接受非空且不超过 64 KiB 的清单备份。未恢复任何事项。',
  snapshot_encoding:'不是有效的 UTF-8 备份。未恢复任何事项。',
  snapshot_schema:'不是受支持的 SkyPilot 清单 v1 备份，或事项不合规定。未恢复任何事项。',
  snapshot_noncanonical:'备份格式已改动或存在不明确的字段。请使用工作台原样导出的 JSON。未恢复任何事项。',
  stale:'清单已变化。请重新核对。',invalid_preview:'没有可确认的核对内容。',
  unknown_item:'这项已不存在。',invalid_checked:'状态无效。',ids_exhausted:'本页已达序号边界，请导出后开启新会话。'
};
function warning(r){
  if(r.code==='capacity')return '已有 '+r.existing+' 项，本次 '+r.incoming+' 项，合计超过 50 项。没有添加任何一项。';
  if(r.code==='item_too_long')return '第 '+r.line+' 行有 '+r.units+' 个 UTF-16 单元，最多 240 个。未截断、未添加。';
  if(r.code==='input_too_large')return '输入超过 '+limits.inputUnits.toLocaleString('zh-CN')+' 个 UTF-16 单元。整批未添加，没有截断。';
  return (r.code==='invalid_text'&&r.line?'第 '+r.line+' 行：':'')+(messages[r.code]||'本次没有变更。')+
         (r.code==='empty'&&Number.isInteger(r.blankLines)?'空行 '+r.blankLines+' 行。':'');
}
export function mountChecklist(root,win=root?.ownerDocument.defaultView){
  if(!root)return null;if(mounted.has(root))return mounted.get(root);
  const doc=root.ownerDocument,listen=new AbortController(),urlHandles=new Set();
  const on=(node,name,cb)=>node.addEventListener(name,cb,{signal:listen.signal});
  const el=(parent,tag,id='',text='')=>{const e=doc.createElement(tag);if(id)e.id='dc-'+id;if(text)e.textContent=text;parent.append(e);return e;};
  const b=(p,id,text,fn)=>{const e=el(p,'button',id,text);e.type='button';e.className='button button-secondary';
    if(fn)on(e,'click',ev=>{if(ev.isTrusted)fn();});return e;};
  const group=(p,id)=>{const e=el(p,'div',id);e.className='ai-actions';return e;};
  const inset=(p,id)=>{const e=el(p,'section',id);e.className='ai-inset';e.hidden=true;return e;};
  const titled=(parent,id,label)=>{const e=el(parent,'label','',label);e.htmlFor='dc-'+id;return e;};
  const focus=e=>e?.focus();
  const container=el(root,'div','panel');el(container,'h2','title','今天的事项');
  el(container,'p','','把已核对的文字变成自己的清单。只记在本页；刷新、关闭或停止会清空。需要明天继续时，可主动下载 JSON 备份，再手动恢复。不会代办、提醒或修改别处的任务。');
  titled(container,'input','每行一件事项');const input=el(container,'textarea','input');input.rows=4;input.autocomplete='off';input.spellcheck=false;
  input.placeholder='例如：核对交班材料\n更新拍摄清单';
  const help=el(container,'p','help','整份清单最多 50 项，每项最多 240 个 UTF-16 单元。保留重复项和原有空格；空白行不添加，核对时显示行数。');
  help.className='subtle';input.setAttribute('aria-describedby',help.id);
  const controls=group(container,'compose-actions');
  const previewButton=b(controls,'preview','预览要添加的事项',prepare);
  b(controls,'from-answer','填入已选 AI 回复（不添加）',fromAnswer);
  el(container,'p','','可直接键入或粘贴。也可先在已显示的 AI 回复里选中你核对过的几行，再点上方按钮；不会读取别处选区或覆盖已有输入。').className='subtle';
  const confirmBox=inset(container,'add-review');const rTitle=el(confirmBox,'h3','add-title','核对本次新增事项');rTitle.tabIndex=-1;
  const summary=el(confirmBox,'p','add-summary'),previewList=el(confirmBox,'ol','add-rows');
  const ac=group(confirmBox,'add-actions'),addButton=b(ac,'add','确认添加到本页清单',commit);
  b(ac,'add-cancel','返回修改',()=>{adding=null;render();say('未添加，输入已保留。');focus(input);});
  el(container,'h3','','当前清单');const count=el(container,'p','count'),items=el(container,'ol','items');items.setAttribute('aria-label','当前事项');
  const editBox=inset(container,'edit-panel');titled(editBox,'edit-input','编辑这件事（只改本页文字）');
  const editInput=el(editBox,'textarea','edit-input');editInput.rows=2;editInput.autocomplete='off';editInput.spellcheck=false;
  const ea=group(editBox,'edit-actions');b(ea,'edit-save','保存这条修改',saveEdit);b(ea,'edit-cancel','取消修改',()=>{const id=editing;closeEdit();render();say('未改动事项。');focus(doc.getElementById('dc-edit-'+id));});
  const bottom=group(container,'board-actions');
  const exportButton=b(bottom,'export','预览 TXT 导出内容',prepareExport);
  const saveSnapshotButton=b(bottom,'snapshot-save','备份今日事项（JSON）…',prepareSnapshot);
  const clearButton=b(bottom,'clear','清空本页事项…',prepareClear);
  const outBox=inset(container,'export-panel');const outTitle=el(outBox,'h3','export-title','核对 TXT 导出内容');outTitle.tabIndex=-1;
  const outHelp=el(outBox,'p','export-help','只导出已经确认加入的事项，不含未提交输入。[ ] / [x] 仅记录你在本页的勾选，不证明工作已经完成。格式为 UTF-8 纯文本。');
  const output=el(outBox,'pre','export-preview');const oa=group(outBox,'export-actions');
  const download=b(oa,'download','确认下载 TXT 副本',saveExport);
  b(oa,'export-cancel','取消导出',()=>{const from=exp?.kind;exp=null;render();say('没有下载。');focus(from==='snapshot'?saveSnapshotButton:exportButton);});
  const recovery=el(container,'section','snapshot-recovery');el(recovery,'h3','','恢复之前备份的事项');
  const restoreHelp=el(recovery,'p','restore-help','只接受本工作台原样导出的 JSON 备份。只有你选的这一个文件会在浏览器内读取；预览和确认之后才替换本页清单。文件不上传、不执行；没有自动恢复、浏览器存储或模型设置。');
  restoreHelp.className='subtle';
  titled(recovery,'restore-file','选择清单 JSON 备份（≤64 KiB）');
  const restoreFile=el(recovery,'input','restore-file');restoreFile.type='file';restoreFile.accept='.json,application/json';
  restoreFile.setAttribute('aria-describedby',restoreHelp.id);
  const restoreMeta=el(recovery,'p','restore-meta');restoreMeta.className='subtle';restoreMeta.dir='auto';restoreMeta.style.overflowWrap='anywhere';
  const ra=group(recovery,'restore-actions');
  const readRestoreButton=b(ra,'restore-read','在本机读取并核对备份',readRestore);
  const resetRestoreButton=b(ra,'restore-cancel','取消选择和恢复',()=>{cancelImport();render();say('已取消恢复，原清单和输入保留。');focus(restoreFile);});
  const restoreBox=inset(recovery,'restore-panel');const restoreTitle=el(restoreBox,'h3','restore-title','核对将恢复的事项');restoreTitle.tabIndex=-1;
  const restoreSummary=el(restoreBox,'p','restore-summary');
  const restoreRows=el(restoreBox,'ol','restore-items');restoreRows.setAttribute('aria-label','备份中的事项与勾选状态');
  const restoreConfirm=b(restoreBox,'restore-confirm','确认恢复本页事项',commitRestore);
  const clearBox=inset(container,'clear-panel'),clearSummary=el(clearBox,'p','clear-summary');
  const ca=group(clearBox,'clear-actions');b(ca,'clear-confirm','确认清空本页事项和输入',commitClear);
  const keep=b(ca,'clear-cancel','保留，不清空',()=>{clearing=null;render();say('已保留清单和输入。');focus(clearButton);});
  const note=el(container,'p','status');note.setAttribute('role','status');note.setAttribute('aria-live','polite');note.setAttribute('aria-atomic','true');
  let state=emptyChecklist(),painted=null,adding=null,editing=null,exp=null,clearing=null;
  let selected=null,reading=null,restoring=null,epoch=0,readTimer=null;
  const busyDraft=()=>input.value!==''||editing!==null||!!adding||!!clearing||!!exp;
  function cancelImport(){
    epoch++;if(readTimer!==null){win.clearTimeout(readTimer);readTimer=null;}const r=reading;reading=null;selected=null;restoring=null;
    restoreFile.value='';if(r&&r.readyState===1){try{r.abort();}catch{}}
  }
  // No local path is retained or transferred. Only display a bounded basename
  // from the user-selected File object while it is the active source.
  const basename=f=>localFileLabel(f.name);
  
  function say(s){note.textContent=s;}
  function closeEdit(){editing=null;editInput.value='';}
  function cancelReviews(){adding=null;exp=null;clearing=null;cancelImport();}
  function render(){
    if(painted!==state){
      items.replaceChildren();
      for(const item of state.items){
        const li=el(items,'li','item-'+item.id);li.dataset.id=String(item.id);
        const label=el(li,'label'),mark=el(label,'input','check-'+item.id);mark.type='checkbox';mark.checked=item.checked;
        const text=el(label,'span','text-'+item.id,item.text);text.style.whiteSpace='pre-wrap';text.dir='auto';
        mark.setAttribute('aria-label','勾选状态：'+item.text);
        mark.addEventListener('change',e=>{
          if(!e.isTrusted){mark.checked=item.checked;return;}
          const r=setChecked(state,item.id,mark.checked);if(!r.ok){say(warning(r));return;}
          state=r.state;cancelReviews();render();say('已更新本页勾选状态，没有执行外部任务。');focus(doc.getElementById('dc-check-'+item.id));
        });
        const a=group(li,'row-actions-'+item.id);
        const edit=el(a,'button','edit-'+item.id,'编辑');edit.type='button';edit.className='button button-secondary';edit.setAttribute('aria-label','编辑第 '+item.id+' 项');
        edit.addEventListener('click',e=>{if(e.isTrusted)openEdit(item.id);});
        const remove=el(a,'button','remove-'+item.id,'移除此项');remove.type='button';remove.className='button button-secondary';remove.setAttribute('aria-label','从本页移除第 '+item.id+' 项');
        remove.addEventListener('click',e=>{if(e.isTrusted)removeOne(item.id);});
      }
      painted=state;
    }
    count.textContent=state.items.length+' / 50 项，手工勾选 '+state.items.filter(x=>x.checked).length+' 项。';
    previewButton.disabled=!input.value||Boolean(adding)||Boolean(editing);
    addButton.disabled=!adding;confirmBox.hidden=!adding;previewList.replaceChildren();summary.textContent='';
    if(adding){summary.textContent='本次新增 '+adding.lines.length+' 项，忽略 '+adding.blankLines+' 个空白行；确认后共 '+adding.afterCount+' 项。';
      for(const s of adding.lines){const li=el(previewList,'li','',s);li.style.whiteSpace='pre-wrap';li.dir='auto';}}
    editBox.hidden=editing===null;
    exportButton.disabled=!state.items.length||Boolean(editing);saveSnapshotButton.disabled=exportButton.disabled;
    outBox.hidden=!exp;output.textContent=exp?exp.text:'';
    const snapshot=exp?.kind==='snapshot';
    outTitle.textContent=snapshot?'核对 JSON 备份全文':'核对 TXT 导出内容';
    outHelp.textContent=snapshot?'只备份已加入的文字和勾选状态（版本 1）。不备份未提交输入、账号、密钥、模型设置或其他文件。恢复需要手动选择并核对。':'只导出已经确认加入的事项，不含未提交输入。[ ] / [x] 仅记录你在本页的勾选，不证明工作已经完成。格式为 UTF-8 纯文本。';
    download.textContent=snapshot?'确认下载清单 JSON 备份':'确认下载 TXT 副本';
    restoreMeta.textContent=selected?'已选「'+selected.name+'」 · '+selected.size+' 字节；'+(reading?'本机读取中。':'尚未读取。'):restoring?'已读取你选择的「'+restoring.name+'」；来源和完成状态未经验证。':'尚未选择备份。';
    readRestoreButton.disabled=!selected||!!reading||busyDraft();
    resetRestoreButton.disabled=!selected&&!reading&&!restoring;
    restoreBox.hidden=!restoring;restoreConfirm.disabled=!restoring||busyDraft()||restoring.base!==state;
    restoreRows.replaceChildren();restoreSummary.textContent='';
    if(restoring){
      const p=restoring.preview;restoreSummary.textContent='备份 '+p.afterCount+' 项，其中 '+p.checkedCount+' 项已勾选。'+
        (p.beforeCount?'确认将替换当前原有 '+p.beforeCount+' 项（不是合并）；如需保留原清单请先取消并另行备份。':'当前清单为空；确认后会恢复本页清单。');
      for(const item of p.items){const li=el(restoreRows,'li','',(item.checked?'[x] ':'[ ] ')+item.text);li.dir='auto';li.style.whiteSpace='pre-wrap';li.style.overflowWrap='anywhere';}
      restoreConfirm.textContent=p.beforeCount?'确认以备份替换现有 '+p.beforeCount+' 项':'确认恢复到空清单';
    }
    clearButton.disabled=!state.items.length&&!input.value&&!editing;clearBox.hidden=!clearing;
    clearSummary.textContent=clearing?'将清空本页 '+state.items.length+' 项和未提交输入；不影响原件、AI 回复或已下载文件。':'';
  }
  function prepare(){
    if(editing!==null){say('请先保存或取消正在编辑的事项。');return;}
    const r=previewAddition(state,input.value);cancelReviews();
    if(!r.ok){render();say(warning(r));return;}
    adding=r.preview;render();say('只预览，尚未添加。');focus(rTitle);
  }
  function commit(){
    if(!adding)return;
    const r=confirmAddition(state,adding,input.value);cancelReviews();
    if(!r.ok){render();say(warning(r));return;}
    state=r.state;input.value='';render();say('已添加到本页清单。没有创建外部任务。');focus(input);
  }
  function fromAnswer(){
    if(input.value||adding||editing!==null||clearing||exp||restoring||reading){say('已有输入、编辑或核对内容，未覆盖。');return;}
    const source=doc.getElementById('ai-output'),result=doc.getElementById('ai-result'),s=win.getSelection?.();
    if(!source||!result||result.hidden||!result.contains(source)||source.closest('[hidden],[inert]')||!s||s.rangeCount!==1||s.isCollapsed||
       !source.contains(s.anchorNode)||!source.contains(s.focusNode)){say('请先只在当前 AI 回复内选中已核对的几行；也可以手动粘贴。');return;}
    const range=s.getRangeAt(0);if(!source.contains(range.commonAncestorContainer)){say('选区跨过了回复边界，没有填入。');return;}
    const text=range.toString();if(!text.trim()||text.length>limits.inputUnits){say('选区为空或超出输入上限，没有截取或填入。');return;}
    s.removeAllRanges();input.value=text;render();say('只填入已选回复片段。请检查并预览，尚未添加或执行。');focus(input);
  }
  function openEdit(id){
    if(editing!==null&&editing!==id){say('已有尚未保存的编辑，请先保存或取消。');focus(editInput);return;}
    const item=state.items.find(x=>x.id===id);if(!item)return;
    cancelReviews();if(editing===null){editing=id;editInput.value=item.text;}render();focus(editInput);
  }
  function saveEdit(){
    if(editing===null)return;const id=editing,r=editItem(state,id,editInput.value);if(!r.ok){say(warning(r));return;}
    state=r.state;closeEdit();cancelReviews();render();say('已保存这条事项，勾选状态未改变。');focus(doc.getElementById('dc-edit-'+id));
  }
  function removeOne(id){
    if(editing!==null){say('请先保存或取消正在编辑的事项，避免丢失未提交文字。');focus(editInput);return;}
    const r=removeItem(state,id);if(!r.ok){say(warning(r));return;}state=r.state;cancelReviews();render();
    say('已从本页清单移除这一条；没有改动原文。');focus(input);
  }
  function prepareClear(){
    const countReview=state.items.length?previewClear(state).preview:null;
    cancelReviews();clearing={state,text:input.value,edit:editing,editText:editInput.value,token:countReview};
    render();say('尚未清空，请确认或保留。');focus(keep);
  }
  function commitClear(){
    if(!clearing)return;const c=clearing;
    if(c.state!==state||c.text!==input.value||c.edit!==editing||c.editText!==editInput.value){clearing=null;render();say('内容已变化，请重新核对。');return;}
    const r=c.token?confirmClear(state,c.token):{ok:true,state:emptyChecklist()};
    if(!r.ok){clearing=null;render();say(warning(r));return;}
    state=r.state;input.value='';closeEdit();cancelReviews();render();say('本页清单和输入已清空；已下载文件不受影响。');focus(input);
  }
  function prepareExport(){return prepareDownload('text');}
  function prepareSnapshot(){return prepareDownload('snapshot');}
  function prepareDownload(kind){
    if(editing!==null){say('请先保存或取消编辑。');return;}
    const r=kind==='snapshot'?exportChecklistSnapshot(state):exportPlainText(state);if(!r.ok){say(warning(r));return;}
    cancelReviews();exp={kind,state,data:r,text:new TextDecoder('utf-8').decode(r.bytes)};
    render();say('只预览，还没有下载。');focus(outTitle);
  }
  function release(h){if(!urlHandles.delete(h))return;try{win.URL.revokeObjectURL(h);}catch{}}
  function saveExport(){
    if(!exp||exp.state!==state)return;
    const {kind,data:r}=exp;exp=null;render();let url,anchor;
    try{url=win.URL.createObjectURL(new Blob([r.bytes],{type:r.mediaType}));urlHandles.add(url);
      anchor=doc.createElement('a');anchor.href=url;anchor.download=r.filename;anchor.hidden=true;container.append(anchor);anchor.click();
      say((kind==='snapshot'?'JSON 清单备份':'TXT 副本')+'已交给浏览器下载，未核实保存位置。');
    }catch{say('下载未完成。可重新核对后重试。');}
    finally{anchor?.remove();if(url)win.setTimeout(()=>release(url),1000);}
    focus(kind==='snapshot'?saveSnapshotButton:exportButton);
  }
  function selectRestore(){
    const f=restoreFile.files?.length===1?restoreFile.files[0]:null;cancelImport();
    if(!f){render();say('尚未选择备份。');return;}
    if(!/\.json$/iu.test(f.name)||f.size<1||f.size>snapshotMaxBytes){render();say('只接受非空的 JSON 备份（最多 64 KiB）；没有读取文件。');return;}
    // Clearing the HTML input drops its FileList; exactly this selected File
    // lives in a private variable until the explicit read or cancellation.
    selected={f,name:basename(f),size:f.size};render();
    say(busyDraft()?'已有未提交输入或核对内容，请先处理它们；未读取备份。':'文件已选，点击读取才会显示可核对的事项。');
  }
  function readRestore(){
    if(!selected||reading||busyDraft())return;
    const source=selected,base=state,g=++epoch;const r=new win.FileReader();reading=r;
    const alive=()=>epoch===g&&reading===r&&selected===source&&state===base&&!busyDraft()&&root.isConnected;
    const fail=message=>{if(!alive())return;cancelImport();render();say(message);};
    r.onload=()=>{
      if(!alive())return;const data=r.result;
      if(!(data instanceof ArrayBuffer)||data.byteLength!==source.size){fail('没有读到完整备份，原清单保留。');return;}
      const review=previewChecklistRestore(base,new Uint8Array(data));
      if(!review.ok){fail(warning(review));return;}
      if(readTimer!==null){win.clearTimeout(readTimer);readTimer=null;}reading=null;selected=null;restoring={base,preview:review.preview,name:source.name};render();
      say('备份已核对预览，尚未恢复或替换。请核对来源和每项勾选状态。');focus(restoreTitle);
    };
    r.onerror=()=>fail('无法读取此备份；原清单保留。');r.onabort=()=>fail('已取消读取备份。');
    readTimer=win.setTimeout(()=>fail('读取备份超时，原清单保留；不会自动重试。'),10_000);
    render();try{r.readAsArrayBuffer(source.f);}catch{fail('无法读取此备份；原清单保留。');}
  }
  function commitRestore(){
    if(!restoring||busyDraft())return;
    const rev=restoring;const result=confirmChecklistRestore(state,rev.preview);
    if(!result.ok){cancelImport();render();say(warning(result));return;}
    state=result.state;cancelReviews();render();say('已恢复 '+state.items.length+' 项到本页；勾选标记来自备份，并非完成证明。没有执行外部任务。');focus(input);
  }
  on(restoreFile,'click',()=>{cancelImport();render();});
  on(restoreFile,'change',selectRestore);
  on(restoreFile,'cancel',()=>{cancelImport();render();say('已取消文件选择，原清单保留。');});
  on(input,'input',()=>{adding=null;clearing=null;cancelImport();render();say('输入未提交。可预览后再添加。');});
  on(editInput,'input',()=>{clearing=null;cancelImport();render();});
  function stop(){state=stopChecklist(state);cancelReviews();closeEdit();input.value='';for(const h of urlHandles)release(h);
    render();say('本页清单和输入已清空，已下载文件不受影响。');}
  on(doc,'skypilot:checklist-input',event=>{
    if(!event.cancelable||event.detail?.origin!=='localDocument')return;
    if(busyDraft()||selected||reading||restoring){
      say('清单已有输入、编辑、文件选择或核对，未覆盖。');return;
    }
    const reviewed=previewExcerptInput(state,event.detail.text);
    if(!reviewed.ok){say(warning(reviewed));return;}
    input.value=reviewed.text;render();say('已填入核对过的摘录原话。尚未添加事项；请使用原来的预览与确认。');
    event.preventDefault();focus(input);
  });
  on(doc,'skypilot:stop',stop);on(win,'pagehide',stop);
  render();const api={stop,dispose(){stop();listen.abort();container.remove();mounted.delete(root);}};
  mounted.set(root,api);return api;
}
if(typeof document!=='undefined')mountChecklist(document.getElementById('core-checklist'));
