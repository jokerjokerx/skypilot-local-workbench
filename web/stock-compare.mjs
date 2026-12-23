const MIME='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const LIMIT=16*1024*1024;
const LABELS={Unchanged:'未变化',Changed:'数量变化',Added:'新增',Removed:'移除',NeedsReview:'需复核'};
const REASONS={DuplicateBefore:'较早一份有重复键',DuplicateAfter:'较晚一份有重复键',UnknownBefore:'较早数量未知',UnknownAfter:'较晚数量未知'};
const decimal=s=>typeof s==='string'&&/^-?\d+(?:\.\d+)?$/.test(s)&&s.length<=100;
const count=v=>Number.isSafeInteger(v)&&v>=0;
const Id=s=>typeof s==='string'&&/^[a-fA-F0-9]{32}$/.test(s);

export function mountStockCompare(panel,session,fetcher=fetch){
  if(!panel)return null;
  const d=panel.ownerDocument;
  const $=name=>panel.querySelector(`[data-compare-${name}]`);
  if(!session||session==="__SKYPILOT_SESSION__")return null;
  const state={epoch:0,work:null,round:null,view:null,sheets:null};
  const current=op=>state.work===op&&state.epoch===op.epoch&&!op.abort.signal.aborted;
  const ui=(name,value)=>{$(name).textContent=value;};
  const status=value=>ui('status',value);
  const clearOptions=q=>$(q).replaceChildren(new Option('请选择工作表',''));
  const el=(tag,text,css)=>{
    const node=d.createElement(tag);
    if(text!==undefined)node.textContent=text;
    if(css)node.className=css;
    return node;
  };
  const disabled=(name,v)=>{$(name).disabled=v;};
  const fileOk=f=>f instanceof File&&/\.xlsx$/i.test(f.name)&&f.size>0&&f.size<=LIMIT;
  const capture=()=>[$('before').files?.[0],$('after').files?.[0]];
  function err(e){return e instanceof Error?e.message.slice(0,200):'本机对比失败。';}
  async function req(route,data,signal,headers={}){
    const raw=data instanceof File;
    const response=await fetcher('/api/compare/'+route,{method:'POST',body:raw?data:JSON.stringify(data),
      signal,cache:'no-store',mode:'same-origin',credentials:'omit',redirect:'error',
      headers:{'Content-Type':raw?MIME:'application/json','X-SkyPilot-Session':session,...headers}});
    const result=await response.json().catch(()=>null);
    if(!response.ok||result?.ok!==true)throw new Error(typeof result?.error==='string'?result.error:'本机服务未返回有效结果。');
    return result;
  }
  function update(){
    const busy=!!state.work;
    const ready=!!state.round&&!!state.sheets&& !busy;
    disabled('read',busy||!capture().every(fileOk));
    disabled('sheet-before',!ready);
    disabled('sheet-after',!ready);
    disabled('warehouse',!ready);
    disabled('run',!ready||!$('sheet-before').value||!$('sheet-after').value);
    disabled('differences',!state.view||(busy&&!state.work.paging));
    disabled('prev',busy||!state.view||state.view.page===0);
    disabled('next',busy||!state.view||state.view.page+1>=state.view.pages);
  }
  function clearView(){
    state.view=null;
    $('view').hidden=true;
    $('items').replaceChildren();
    $('warnings').replaceChildren();
    $('differences').checked=false;ui('filter-summary','');
    ui('scope','');ui('counts','');ui('page','');
  }
  function clearScope(discardFiles,reason,remote=true){
    const stale=state.round;
    state.epoch+=1;state.work?.abort.abort();state.work=null;
    state.round=null;state.sheets=null;
    clearView();clearOptions('sheet-before');clearOptions('sheet-after');$('warehouse').value='';
    if(discardFiles){$('before').value='';$('after').value='';}
    const revision=state.epoch;
    if(remote&&stale)void req('clear',{roundId:stale}).catch(()=>{
      if(state.epoch===revision&&!state.work)status('本页已清空。本机服务未确认释放，请使用全局停止重试。');
    });
    status(reason);update();
  }
  function begin(label,paging=false){
    const op={abort:new AbortController(),epoch:state.epoch,paging};
    state.work=op;status(label);update();return op;
  }
  function complete(op,caption){
    if(!current(op))return false;
    state.work=null;status(caption);update();return true;
  }
  function validatePage(v){
    if(!Id(v?.viewId)||!count(v.page)||!count(v.pages)||v.pages===0||v.page>=v.pages||!Array.isArray(v.items)||v.items.length>30)
      throw new Error('对比结果范围异常。');
    for(const side of [v.before,v.after]){
      if(typeof side?.sheetName!=='string'||typeof side.warehouse!=='string'||!count(side.rowCount)||!count(side.hiddenRows)
        ||!Array.isArray(side.warnings)||!side.warnings.every(s=>typeof s==='string'))
        throw new Error('对比范围不完整。');
    }
    if(!['keys','unchanged','changed','added','removed','needsReview','structurallyAdded','structurallyRemoved'].every(k=>count(v.counts?.[k])))
      throw new Error('对比摘要不完整。');
    if(!['all','differences'].includes(v.mode)||!count(v.totalItems)||v.totalItems!==v.counts.keys||
      v.totalItems>24000||!count(v.visibleItems)||v.visibleItems!==(v.mode==='all'?v.totalItems:v.totalItems-v.counts.unchanged)||
      v.pages!==Math.max(1,Math.ceil(v.visibleItems/30))||v.items.length!==Math.min(30,v.visibleItems-v.page*30))
      throw new Error('对比筛选范围不一致。');
    for(const it of v.items){
      if((v.mode==='differences'&&it.outcome==='Unchanged')||!it.key||!['warehouse','product','unit'].every(k=>typeof it.key[k]==='string')||!Object.hasOwn(LABELS,it.outcome)
        ||!['Both','Added','Removed'].includes(it.presence)||!Array.isArray(it.reasons)||!it.reasons.every(r=>Object.hasOwn(REASONS,r))
        ||!(it.exactDelta===null||decimal(it.exactDelta)))throw new Error('对比明细不完整。');
      for(const side of ['before','after']){
        if(!Array.isArray(it[side])||it[side].length>12||!count(it[side+'Count'])||it[side+'Count']<it[side].length||
          !it[side].every(l=>count(l.sourceRow)&&(l.exactQuantity===null||decimal(l.exactQuantity))&&typeof l.note==='string'))
          throw new Error('对比来源行不完整。');
      }
    }
    return v;
  }
  function render(v){
    const frag=d.createDocumentFragment();
    const list=(item,side)=>{
      const td=el('td');
      if(!item[side].length){td.textContent='没有该键';return td;}
      const ul=el('ul');
      for(const row of item[side])ul.append(el('li',`第 ${row.sourceRow} 行：${row.exactQuantity??'待核对'}${row.note?'（'+row.note+'）':''}`,'compare-text'));
      if(item[side+'Count']>item[side].length)
        ul.append(el('li',`共 ${item[side+'Count']} 条来源行；只列前 ${item[side].length} 条。`));
      td.append(ul);return td;
    };
    for(const item of v.items){
      const tr=el('tr'), key=el('td');
      for(const k of ['warehouse','product','unit'])key.append(el('div',item.key[k],'compare-text'));
      let badge=LABELS[item.outcome];
      if(item.outcome==='NeedsReview'&&item.presence!=='Both')badge+='（'+LABELS[item.presence]+'）';
      const result=el('td',badge);
      for(const reason of item.reasons)result.append(el('div',REASONS[reason],'subtle'));
      tr.append(key,result,list(item,'before'),list(item,'after'),el('td',item.exactDelta??'不计算','compare-delta'));frag.append(tr);
    }
    if(!v.items.length){const row=el('tr'), td=el('td',v.totalItems?'没有变化或需复核项；清除筛选可查看全部。':'两份预览均没有可对比的库存键。');td.colSpan=5;row.append(td);frag.append(row);}
    $('items').replaceChildren(frag);
    ui('scope',`较早：${v.before.sheetName}（${v.before.rowCount} 行）；较晚：${v.after.sheetName}（${v.after.rowCount} 行）；仓库：${v.before.warehouse||'全部'}。`);
    const c=v.counts;
    ui('counts',`共 ${c.keys} 项：数量变化 ${c.changed}，未变化 ${c.unchanged}，新增 ${c.added}，移除 ${c.removed}，需复核 ${c.needsReview}。新增、移除不含已计入需复核的项。`);
    const warnings=[
      ...v.before.warnings.map(x=>'较早：'+x),...v.after.warnings.map(x=>'较晚：'+x),
      ...(v.sameBytes?['两份文件内容指纹一致，可能选的是同一份。']:[]),
      '这是两份预览的对比，不代表实际在库数量。'
    ];
    $('warnings').replaceChildren(...warnings.map(x=>el('li',x)));
    $('differences').checked=v.mode==='differences';
    ui('filter-summary',`全部 ${v.totalItems} 项；当前匹配 ${v.visibleItems} 项。本页列出 ${v.items.length} 项。`);
    ui('page',`第 ${v.page+1} / ${v.pages} 页`);
    $('view').hidden=false;
    state.view=v;
  }
  for(const name of ['before','after'])$(name).addEventListener('change',()=>{
    const files=capture();
    const unsupported=files.some(f=>f&&!fileOk(f));
    clearScope(false,unsupported?'只支持非空且不超过 16 MiB 的 .xlsx。':
      files.every(fileOk)?'两份文件均已选中。点击“读取两份工作簿”后，才把文件交给本机服务。':'还需要选定另一份工作簿。');
  });
  $('clear').addEventListener('click',()=>clearScope(true,'已清空此对比。单份工作簿入口不受影响。'));
  $('read').addEventListener('click',async event=>{
    if(!event.isTrusted||!panel.open||state.work)return;
    const [a,b]=capture();
    if(!fileOk(a)||!fileOk(b))return;
    clearScope(false,'正在把你明确选定的两份文件交给本机服务…');
    const op=begin('正在读取两份文件的工作表清单…');
    let round;
    try{
      const init=await req('begin',{},op.abort.signal);
      if(!Id(init.roundId))throw new Error('本机轮次未建立。');
      round=init.roundId;
      if(!current(op)){void req('clear',{roundId:round}).catch(()=>{});return;}
      state.round=round;
      const header={'X-SkyPilot-Compare-Round':round};
      const one=await req('import-before',a,op.abort.signal,header);
      if(!current(op))return;
      const two=await req('import-after',b,op.abort.signal,header);
      if(!current(op))return;
      const sides=[one.sheets,two.sheets];
      if(!sides.every(x=>Array.isArray(x)&&x.length>0&&x.length<=12&&x.every(n=>typeof n==='string'&&n.length>0&&n.length<=31)))
        throw new Error('工作表清单无效。');
      state.sheets=sides;
      ['sheet-before','sheet-after'].forEach((q,i)=>{
        clearOptions(q);$(q).append(...sides[i].map(n=>new Option(n,n)));
      });
      // Release browser File references after both request bodies are done.
      $('before').value='';$('after').value='';
      complete(op,'两份文件已读取。请分别选择工作表，再点击“开始比较”。');
    }catch(e){if(current(op))clearScope(false,err(e));}
  });
  for(const name of ['sheet-before','sheet-after','warehouse'])$(name).addEventListener(name==='warehouse'?'input':'change',()=>{
    if(state.work){state.epoch+=1;state.work.abort.abort();state.work=null;}
    clearView();status('条件已更新；没有自动比较。');update();
  });
  $('run').addEventListener('click',async event=>{
    if(!event.isTrusted||!panel.open||state.work||!state.round||!state.sheets)return;
    const sheetBefore=$('sheet-before').value,sheetAfter=$('sheet-after').value,warehouse=$('warehouse').value;
    if(!state.sheets[0].includes(sheetBefore)||!state.sheets[1].includes(sheetAfter))return;
    clearView();
    const op=begin('正在对比两份已验证清单…');
    try{
      const view=validatePage(await req('run',{roundId:state.round,sheetBefore,sheetAfter,warehouse},op.abort.signal));
      if(!current(op))return;
      if(view.mode!=='all'||view.page!==0)throw new Error('初始结果范围异常。');
      render(view);complete(op,'已完成本机只读比较。');
    }catch(e){complete(op,err(e));}
  });
  async function readPage(wanted,mode,change=false){
    const prior=state.view;
    if(!prior||!state.round||!panel.open)return;
    if(change&&state.work?.paging){
      state.epoch++;state.work.abort.abort();state.work=null;
    }
    if(state.work||wanted<0||(!change&&wanted>=prior.pages))return;
    // If a toggle is undone before its response arrives, reuse the already
    // validated first page. A late response cannot overwrite the active view.
    if(change&&mode===prior.mode&&wanted===prior.page){
      render(prior);status('已恢复当前视图。');update();return;
    }
    const op=begin('正在读取已完成的比较结果…',true);
    $('items').replaceChildren();ui('filter-summary','正在读取所选范围…');ui('page','');
    try{
      const v=validatePage(await req('page',{roundId:state.round,viewId:prior.viewId,page:wanted,mode},op.abort.signal));
      if(!current(op))return;
      if(v.viewId!==prior.viewId||v.page!==wanted||v.mode!==mode||v.totalItems!==prior.totalItems)
        throw new Error('结果页不属于当前比较范围。');
      render(v);complete(op,'已读取所选结果页。');
    }catch(e){
      if(!current(op))return;
      render(prior);complete(op,'未更改已显示的结果范围。'+err(e));
    }
  }
  $('differences').addEventListener('change',event=>{
    if(!event.isTrusted||!state.view)return;
    void readPage(0,$('differences').checked?'differences':'all',true);
  });
  $('prev').addEventListener('click',()=>{if(state.view)void readPage(state.view.page-1,state.view.mode);});
  $('next').addEventListener('click',()=>{if(state.view)void readPage(state.view.page+1,state.view.mode);});
  d.addEventListener('skypilot:stop',()=>clearScope(true,'对比页面已清空；停止由本机服务处理。',false));
  panel.addEventListener('toggle',()=>{if(!panel.open)clearScope(true,'对比已经关闭。');});
  d.defaultView.addEventListener('pagehide',()=>clearScope(true,''));
  clearScope(true,'等待选择两份工作簿。',false);
  return Object.freeze({clear:()=>clearScope(true,'对比已清空。')});
}
