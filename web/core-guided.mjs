// Fixed local task recipes. A recipe may show a panel, never perform work in it.
// No persistence, network, model output evaluation, clipboard reads or synthesized clicks.
export const CORE_VERSION = '0.9.0';
const steps = Object.freeze(Object.fromEntries([
  ['checklist','core-checklist','整理今天的事项','手动填写或核对要加入的文字，再确认加入本次清单。只有你主动标记的事项才算已勾选。'],
  ['document','core-document','读取一份工作文档','选一份 DOCX、PPTX 或 UTF-8 笔记，明确点击本机读取。几份交班笔记可逐份保留选段，最后核对合并全文。核对可提取的正文片段后再选择是否带入 AI 草稿；不读取其他文件。'],
  ['vision','core-vision','识读一张截图','先核对选中的图和接收方，再确认识读。核对结果后，可点「填入 AI 草稿」带走文字；建议不会自行执行。'],
  ['voice','core-voice','记录并核对原话','可录制短语音、选一段支持的音频或直接打字；需要转写时单独核对并确认。修改文字后，可以手动送进 AI 草稿。'],
  ['draft','ai-assistant','写一份 AI 草稿','明确任务，核对原文、模型和接收方，再决定是否处理。生成的是可审阅的文字，不会代发。'],
  ['text','local-text','整理文本并另存','粘贴你核对过的文字，选择去重、计数或比较等方式。核对结果后可以另存新的 TXT。'],
  ['compare','local-text','逐行比对两版文字','将两版文字分别放入 A 和 B，选择「逐行比较顺序与内容」再处理。不会覆盖原稿。'],
  ['files','local-files','选择并查找文件','只选本次需要的文件或文件夹，再按名称、类型、日期或大小筛选。不会打开其他目录。'],
  ['duplicates','local-files','核对重复附件','选择本次的文件范围，再点「检查完全重复」。结果用于核对，不移动或删除任何文件。'],
  ['manifest','local-files','留下交接文件清单','在文件工具核对筛选范围，预览交接文件清单，再确认是否下载 JSON。清单不含文件内容。'],
  ['cover','local-files','制作一份封面副本','选择并点开 PNG 或 JPEG，核对构图比例，生成封面后再决定是否下载新的 PNG；不会改动原图。'],
  ['video','local-files','查看视频时长和尺寸','选择并点开 MP4 或 WebM，点击读取视频属性。不播放视频，也不分析音画内容。'],
  ['guide','local-scope','查看运行范围与限制','先了解哪些信息留在本机、哪些需要单独确认才会交给模型。入门指南也可从工具目录下打开。'],
].map(([id,target,label,hint])=>[id,Object.freeze({id,target,label,hint})])));
const examples=Object.freeze({screenshot:'从截图梳理待办',meeting:'把会议录音整理成纪要',handoff:'整理重复附件并列交接清单',document:'从 Word 文档总结待办',notes:'把几份笔记整理成交班稿'});
const fallbacks=['vision','voice','document','draft','checklist','files','text','cover','video','guide'];
const unsupported=/(?:删(?:除|掉)|付款|购买|代发|自动发送|发出去|发送邮件|代(?:我)?登录|自动点击|运行命令|执行脚本|\b(?:delete|purchase|pay|send email|execute|shell)\b)/iu;
export function routeGoal(value){
  if(typeof value!=='string'||!value.trim()||value.length>240) return {kind:'invalid',steps:[]};
  const s=value.normalize('NFKC').toLowerCase();
  // Even when an unsupported request contains keywords, do not imply it can be executed.
  // "不要删除" narrows a read-only request; a separate positive command is still caught below.
  const instructions=s.replace(/(?:不要|不用|不必|不需要|不准|禁止|切勿|勿|别|不)(?:再|去|帮我|自动)?(?:删除|删掉)/gu,'');
  if(unsupported.test(instructions))return {kind:'unsupported',steps:[]};
  const voice=/语音|口述|录音|音频|转写|听写|(?:我|刚刚?|刚才).{0,5}(?:说|讲).{0,10}(?:记下|记一|记录|整理)|\b(?:audio|voice|dictat\w*|transcrib\w*)\b/iu.test(s);
  const vision=/截图|截屏|识图|读图|看图|识读|图中|图里|图上|这(?:张|幅)图.{0,8}(?:写|意思|内容)|图片.{0,6}(?:内容|文字|信息)|\b(?:screenshot|ocr)\b/iu.test(s);
  const cover=/封面|裁剪|裁切|构图|宽高比|\b(?:crop|thumbnail|cover image)\b/iu.test(s);
  const video=/视频.{0,8}(?:属性|时长|尺寸|分辨率|多久)|(?:时长|尺寸).{0,4}视频|\b(?:video duration|video dimensions|video metadata)\b/iu.test(s);
  const dupe=/(?:重复|相同|查重).{0,5}(?:附件|文件|照片|下载)|(?:附件|文件|照片|下载).{0,8}(?:重复|查重|去重)|\bduplicate (?:files?|attachments?|downloads?)\b/iu.test(s);
  const manifest=/交接.{0,5}清单|文件清单|附件清单|\b(?:file manifest|handoff list)\b/iu.test(s);
  const document=/几份笔记|摘录篮|\b(?:docx|pptx|txt|markdown)\b|\.md\b|\bword\s*(?:文档|文件)|\bword document\b|\bpowerpoint\b/iu.test(s);
  const file=/文件|附件|下载目录|文件夹|\b(?:files?|folder|downloads?|attachments?)\b/iu.test(s);
  const compare=/(?:比(?:较|对)|对比|差异).{0,8}(?:两|文|稿)|(?:两版|两份|文稿|草稿|新旧两版).{0,12}(?:比(?:较|对)|对比|差异|不一样|不同|改动|变化)|逐行|\b(?:diff|compare drafts?)\b/iu.test(s);
  const edit=/去重|去掉重复行|整理空白|空行|字数|字符数|排版|清理文本|\b(?:tidy|deduplicate lines|word count|format json)\b/iu.test(s);
  const daily=/今天的事项|今日(?:的)?事项|今日待办|今天的待办|\b(?:today.s tasks|daily checklist)\b/iu.test(s);
  const draft=/摘要|总结|整理成|待办|纪要|清单|备忘|草稿|改写|润色|交班|口播稿|梳理|\b(?:summari[sz]e|summary|minutes|rewrite|draft|checklist|to-do)\b/iu.test(s);
  const guide=/指南|入门|隐私|数据范围|离线|怎么用|\b(?:help|guide|privacy)\b/iu.test(s);
  const out=[]; const add=id=>{if(!out.includes(id))out.push(id);};
  if(voice)add('voice');
  if(vision)add('vision');
  if(document)add('document');
  if(dupe)add('duplicates');
  if(manifest)add('manifest');
  if(cover)add('cover');
  if(video)add('video');
  if(file&&!dupe&&!manifest&&!cover&&!video&&!vision&&!voice&&!document)add('files');
  if(compare)add('compare');
  if(edit&&!dupe&&!compare)add('text');
  if((draft||(daily&&(voice||vision||document)))&&(!manifest||/摘要|总结|草稿|纪要|改写|润色/u.test(s))&&!compare)add('draft');
  if(daily)add('checklist');
  if(!out.length&&guide)add('guide');
  return {kind:out.length?'matched':'unknown',steps:out};
}

export function mountGuided(doc=document) {
  const root=doc.getElementById('core-guided');
  if(!root||root.dataset.guidedMounted)return;
  root.dataset.guidedMounted='true';
  const el=id=>doc.getElementById('core-'+id);
  const input=el('goal'),preview=el('plan'), planTitle=el('plan-title'), rows=el('steps'), choices=el('choices'), opts=el('options'), state=el('status');
  let active=[],baseline='',visited=new Set(),rail=null;
  const button=(label,fn,cls='button button-secondary')=>{
    const b=doc.createElement('button');b.type='button';b.className=cls;b.textContent=label;
    b.addEventListener('click',e=>{if(e.isTrusted)fn();}); return b;
  };
  const focus=node=>{if(!node)return;node.focus({preventScroll:true});node.scrollIntoView({block:'start',behavior:'instant'});};
  function removeRail(){rail?.remove();rail=null;}
  function invalidate(wipe=false){
    removeRail();active=[];baseline='';visited.clear();rows.replaceChildren();opts.replaceChildren();choices.open=false;preview.hidden=true;
    planTitle.textContent='建议步骤';el('explain').textContent='';state.textContent='';
    if(wipe)input.value='';
  }
  function buildRows(){
    rows.replaceChildren(...active.map((id,i)=>{
      const st=steps[id],li=doc.createElement('li'),text=doc.createElement('div'),heading=doc.createElement('strong'),detail=doc.createElement('p');
      heading.textContent=st.label;detail.textContent=st.hint;text.append(heading,detail);
      const b=button(visited.has(id)?'重新打开':'打开这一步',()=>open(id));b.dataset.coreOpen=id;b.setAttribute('aria-label',(visited.has(id)?'重新打开':'打开')+'第 '+(i+1)+' 步：'+st.label);
      li.append(text,b);return li;
    }));
  }
  function open(id){
    if(input.value!==baseline){invalidate();state.textContent='任务已变更，请重新查看步骤。';focus(input);return;}
    if(!active.includes(id)||!Object.hasOwn(steps,id))return;
    const st=steps[id],target=doc.getElementById(st.target);
    if(!target||target.closest('[hidden],[inert]')){state.textContent='这个面板在当前环境不可用。可改用其他工具。';focus(planTitle);return;}
    removeRail();
    const wrapper=target.closest('details');
    if(wrapper)wrapper.open=true;
    visited.add(id);buildRows();
    const idx=active.indexOf(id);
    rail=doc.createElement('nav');rail.className='core-follow';rail.setAttribute('aria-label','本次任务路线');
    const info=doc.createElement('div'),title=doc.createElement('strong'),hint=doc.createElement('p'),actions=doc.createElement('div');
    title.textContent='第 '+(idx+1)+' / '+active.length+' 步 · '+st.label;hint.textContent=st.hint;info.append(title,hint);actions.className='core-follow-actions';
    actions.append(button('返回我的步骤',()=>{removeRail();focus(planTitle);}));
    if(idx+1<active.length){const next=active[idx+1];actions.append(button('下一步：'+steps[next].label,()=>open(next)));}
    rail.append(info,actions);
    // Separate from routing: the user's hand-written goal can fill an EMPTY task field.
    // Display the exact text first; never touch the source, provider, send or confirmation.
    if(id==='draft'){
      const note=doc.createElement('div'),label=doc.createElement('p'),msg=doc.createElement('p');
      note.className='core-goal-handoff';label.textContent='可带入的任务：'+baseline;msg.setAttribute('role','status');
      const offer=button('把这句话填入空任务栏（不发送）',()=>{
        const task=doc.getElementById('ai-task'),card=doc.getElementById('ai-assistant');
        if(input.value!==baseline||!baseline.trim()||baseline.length>240||!card?.dataset.aiMounted||!task
            ||task.value!==''||!doc.getElementById('ai-review')?.hidden||!doc.getElementById('ai-result')?.hidden
            ||!doc.getElementById('ai-abort')?.hidden){
          msg.textContent='未写入：已有任务、结果或进行中的处理会保留。你可以手动编辑任务栏。';return;
        }
        task.value=baseline;task.dispatchEvent(new doc.defaultView.Event('input',{bubbles:true}));
        msg.textContent='只填入了任务栏；原文未变，没有发送。';offer.disabled=true;focus(task);
      });
      offer.dataset.coreFillGoal='';note.append(label,offer,msg);rail.append(note);
    }
    const base=wrapper||target;base.before(rail);
    // Do not activate even a benign API/picker. Move focus only to the pre-existing panel.
    const dest=(wrapper&&wrapper.querySelector(':scope > summary'))||target;
    if(!dest.hasAttribute('tabindex')&&dest.tagName!=='SUMMARY')dest.tabIndex=-1;
    dest.focus({preventScroll:true});rail.scrollIntoView({block:'start',behavior:'instant'});
    // Prefer showing the route explanation on a normal desktop. A long goal
    // may occupy nearly the entire narrow window, leaving the *focused* tool
    // below the viewport. In that case reveal the tool instead. Keep the rail
    // in the page immediately before it (Shift+Tab returns to route actions).
    const w=doc.defaultView, bar=doc.querySelector('.topbar');
    const ceiling=bar&&w.getComputedStyle(bar).position==='sticky'?bar.getBoundingClientRect().bottom:0;
    const r=dest.getBoundingClientRect();
    const need=Math.min(r.height,wrapper?r.height:160,Math.max(32,w.innerHeight-ceiling-16));
    if(r.top<ceiling||r.top+need>w.innerHeight-4)
      dest.scrollIntoView({block:'start',behavior:'instant'});
    state.textContent='已打开第 '+(idx+1)+' 步。尚未代你读取、发送或处理内容。';
  }
  function suggest(){
    const value=input.value;invalidate();baseline=value;
    const match=routeGoal(value);
    if(match.kind==='invalid'){
      state.textContent=!value.trim()?'先用一句话描述任务，或选一个示例。':'任务超过 240 个字符单元，请缩短后再试。';
      focus(input);return;
    }
    preview.hidden=false;active=match.steps;
    planTitle.textContent=active.length?'可以这样做':'请选择一个本机工具';
    el('explain').textContent=active.length?'这些是可选步骤。逐项打开、在对应工具里核对；打开不代表执行成功。':
       match.kind==='unsupported'?'这里不会代发、删除、下单或执行命令。你仍可以选择一个工具整理资料。':'没有匹配到明确的流程。选一个工具开始，或把需求写得更具体。';
    opts.replaceChildren(...fallbacks.map(id=>{
      const b=button(steps[id].label,()=>{if(!active.includes(id)){active.push(id);buildRows();}open(id);});b.dataset.coreOption=id;return b;
    }));
    choices.open=!active.length;buildRows();focus(planTitle);
  }
  el('suggest').addEventListener('click',e=>{if(e.isTrusted)suggest();});
  input.addEventListener('input',()=>{if(!preview.hidden){invalidate();state.textContent='内容已变更，请重新查看步骤。';}else state.textContent='';});
  input.addEventListener('keydown',e=>{if(e.isTrusted&&e.key==='Enter'&&!e.isComposing&&e.keyCode!==229&&!e.repeat){e.preventDefault();suggest();}});
  root.querySelectorAll('[data-core-example]').forEach(b=>b.addEventListener('click',e=>{
    const k=b.dataset.coreExample;if(!e.isTrusted||!Object.hasOwn(examples,k))return;
    if(input.value.trim()&&!Object.values(examples).includes(input.value)){state.textContent='保留了你写的任务。要使用示例，请先清空输入。';focus(input);return;}
    input.value=examples[k];suggest();
  }));
  el('reset').addEventListener('click',e=>{if(e.isTrusted){invalidate(true);state.textContent='本次路线已清空。其他工具的内容未改动。';focus(input);}});
  doc.addEventListener('skypilot:stop',()=>invalidate(true));
  doc.defaultView?.addEventListener('pagehide',()=>invalidate(true));
  doc.defaultView?.addEventListener('pageshow',e=>{if(e.persisted)invalidate(true);});
}
if(typeof document!=='undefined')mountGuided();
