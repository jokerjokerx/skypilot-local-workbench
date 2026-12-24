// Runtime settings stay in the local service. Never send credentials to a provider
// from the browser or to browser storage, peer messages, error text or telemetry.
import {DEFAULT_PROTOCOL,proposedRoutes,publicRoute,protocolLabel,publicModel as validModel} from './provider-route.mjs';
export const reviewedDestination=proposedRoutes;
const revision=s=>Number.isSafeInteger(s)&&s>0;
function safeStatus(s){
  if(!s||s.ok!==true||!revision(s.configurationRevision)||!['none','mock','remote'].includes(s.provider)||
    typeof s.configured!=='boolean'||s.configured!==(s.provider!=='none'))throw Error('invalid');
  const routes=publicRoute(s);
  return {...routes,provider:s.provider,configured:s.configured,configurationRevision:s.configurationRevision,model:s.model,audioModel:s.audioModel};
}
function api(token){
  return async (op,body,rev,signal)=>{
    const headers={'Content-Type':'application/json','X-SkyPilot-Session':token};
    if(revision(rev)) headers['X-SkyPilot-AI-Revision']=String(rev);
    const response=await fetch('/api/ai/'+op,{method:'POST',mode:'same-origin',redirect:'error',credentials:'omit',cache:'no-store',referrerPolicy:'no-referrer',headers,body:JSON.stringify(body),signal});
    if(!response.ok){const e=Error('local-status');e.status=response.status;throw e;}
    return safeStatus(await response.json());
  };
}
function mount(doc,env){
  const $=id=>doc.getElementById('ms-'+id), root=doc.getElementById('model-settings');
  if(!root)return;
  const token=doc.querySelector('meta[name="skypilot-session"]')?.content;
  const session=token&&token!=='__SKYPILOT_SESSION__'&&['https:','http:'].includes(location.protocol)&&['127.0.0.1','localhost','[::1]'].includes(location.hostname);
  const fields=['base','model','audio','key'], call=session?api(token):null;
  // This entry stages a fixed synthetic draft. It has no fetcher, key, model
  // prompt input or provider API, so staging cannot submit a provider request.
  const sample=doc.createElement('button');
  sample.type='button';sample.id='ms-prepare-sample';sample.className='button button-secondary';
  sample.textContent='准备一次合成测试（不发送）';sample.setAttribute('aria-controls','ai-assistant');
  sample.setAttribute('aria-describedby','ms-prepare-help');
  $('refresh').after(sample);
  const help=doc.createElement('p');help.id='ms-prepare-help';help.className='subtle';
  help.textContent='只填入虚构文字，不验证密钥。之后须核对接收方、模型和全文再确认发送；在线调用可能计费。';
  $('refresh').parentElement.after(help);
  let current=null, review=null, epoch=0, writing=false, request=null, peers=null;
  const dirty=()=>fields.some(id=>Boolean($(id).value))||$('protocol').value!==DEFAULT_PROTOCOL;
  const note=t=>{$('note').textContent=t;};
  const drop=()=>{
    review=null;
    $('preview').hidden=true;
    for(const id of ['chat-destination','model-preview','audio-destination','protocol-preview'])$(id).textContent='';
  };
  function label(){
    if(!call){$('current').textContent='本机会话不可用。请从本机启动器打开本页。';return;}
    const m=current?.provider;
    const headline=m==='remote'?'已配置在线模型':m==='mock'?'本机模拟模式':m==='none'?'尚未配置在线模型':'当前模型状态待确认';
    $('short').textContent=headline;
    $('current').textContent=headline+(m==='remote'?' · '+protocolLabel(current.protocol)+' · '+current.inferenceUrl+' · '+current.model+'。保存配置不代表密钥或模型已经通过验证。':m==='mock'?'。模拟不会访问在线服务。':m==='none'?'。可以继续使用离线工具。':'。');
  }
  function controls(){
    for(const id of [...fields,'protocol'])$(id).disabled=!call||writing;
    $('refresh').disabled=!call||writing;
    const canStage=current?.provider==='remote';
    sample.hidden=help.hidden=!canStage;
    sample.disabled=!canStage||writing||Boolean(review)||dirty();
    $('review').disabled=!current||writing;
    $('disconnect').disabled=!current?.configured||writing;
    $('confirm').disabled=!review||writing;
  }
  function resetDraft(){drop();for(const id of fields)$(id).value='';$('protocol').value=DEFAULT_PROTOCOL;}
  function invalidate(){
    epoch++;if(request){request.abort();request=null;}writing=false;current=null;resetDraft();controls();label();
  }
  async function refresh(){
    if(!call||writing)return;
    const previous=current;
    const marker=++epoch;request?.abort();const c=new AbortController();request=c;
    current=null;drop();controls();label();
    try {const s=await call('status',{},null,c.signal);if(marker!==epoch)return;current=s;
      if(previous&&['configurationRevision','provider','model','audioModel','protocol','inferenceUrl','audioUrl'].some(k=>previous[k]!==s[k])){
        resetDraft();announce(false);
      }
    }
    catch{if(marker!==epoch)return;note('无法确认本机配置。可刷新状态；不要把密钥放入任务或原文。');}
    finally {if(marker===epoch){request=null;controls();label();}}
  }
  function announce(broadcast){
    doc.dispatchEvent(new Event('skypilot:provider-changed'));
    if(broadcast){try{peers?.postMessage('changed');}catch{/* no cross-tab channel */}}
  }
  function openSettings(e){
    e.preventDefault();root.open=true;root.scrollIntoView({block:'start'});
    const field=$('base');field.focus({preventScroll:true});
    // The explanatory settings text can exceed a short window. A focused
    // input must be visible before the user's first keypress, without opening
    // a connection or changing stored settings.
    const w=doc.defaultView,bar=doc.querySelector('.topbar');
    const ceiling=bar&&w.getComputedStyle(bar).position==='sticky'?bar.getBoundingClientRect().bottom:0;
    const r=field.getBoundingClientRect();
    if(r.top<ceiling||r.bottom>w.innerHeight-4)
      field.scrollIntoView({block:'center',behavior:'instant'});
  }
  for(const a of doc.querySelectorAll('[data-open-model-settings]'))a.addEventListener('click',openSettings);
  if(location.hash==='#model-settings')root.open=true;
  function reviewFields(){
    const dest=reviewedDestination($('base').value,$('protocol').value), model=$('model').value, audioModel=$('audio').value, key=$('key').value;
    if(!dest){note('请填写 HTTPS 基础地址；不要带用户名、密码、参数、本机地址或具体操作路径。');$('base').focus();return null;}
    if(!validModel(model)||audioModel&&!validModel(audioModel)){
      note('请填写服务商的模型 ID：限 160 个英文字母、数字及 . - _ : /；开头为字母或数字。可将转写模型留空。');
      $(validModel(model)?'audio':'model').focus();return null;
    }
    if(!/^[!-~]{1,2048}$/.test(key)){
      note('API Key 需要 1 至 2,048 个非空格 ASCII 字符。不要填入其他字段。');$('key').focus();return null;
    }
    const publicKey=key.toLowerCase();
    const collision=[dest.protocol,dest.inferenceUrl,...(audioModel?[dest.audioUrl]:[])].some(v=>{
      const shown=v.toLowerCase();return shown===publicKey||(key.length>=8&&shown.includes(publicKey));
    });
    if(collision||[dest.baseUrl,model,audioModel].some(v=>v===key||(key.length>=8&&v.includes(key)))){
      note('凭据与公开配置冲突。请检查服务地址、协议和模型，只在密码框中输入凭据。');return null;
    }
    return {dest,model,audioModel,revision:current?.configurationRevision};
  }
  function showReview(){
    if(!current||writing)return;drop();const proposed=reviewFields();if(!proposed)return;
    const {dest,model,audioModel}=proposed;review=proposed;
    $('protocol-preview').textContent=protocolLabel(dest.protocol);$('chat-destination').textContent=dest.inferenceUrl;$('model-preview').textContent=model;
    $('audio-destination').textContent=audioModel?dest.audioUrl+' · '+audioModel:'未启用；不会向转写接口发送音频。';
    $('preview').hidden=false;note('仅预览，尚未写入配置。');controls();$('review-title').focus();
  }
  async function write(op){
    if(writing||!current||(!review&&op==='configure')||(op==='disconnect'&&!current.configured))return;
    const rev=current.configurationRevision;
    let body={},expected=null;
    if(op==='configure'){
      const r=reviewFields();
      if(!r||!review||r.dest.protocol!==review.dest.protocol||r.dest.inferenceUrl!==review.dest.inferenceUrl||r.dest.baseUrl!==review.dest.baseUrl||r.model!==review.model||r.audioModel!==review.audioModel||rev!==review.revision){
        drop();controls();if(r)note('配置已变化，请重新核对。');return;
      }
      expected=r;body={baseUrl:r.dest.baseUrl,protocol:r.dest.protocol,model:r.model,audioModel:r.audioModel,key:$('key').value};
    }
    const marker=++epoch;request?.abort();const c=new AbortController();request=c;writing=true;
    $('key').value='';drop();controls();note(op==='configure'?'正在写入本机服务…':'正在断开本机模型配置…');
    try{
      // call serializes the owned request synchronously before its first await.
      const pending=call(op,body,rev,c.signal);body=null;
      const s=await pending;if(marker!==epoch)return;
      if(s.configurationRevision<=rev||op==='configure'&&s.provider!=='remote'||op==='disconnect'&&s.provider!=='none')throw Error('invalid');
      if(expected&&(s.protocol!==expected.dest.protocol||s.inferenceUrl!==expected.dest.inferenceUrl||s.audioUrl!==(expected.audioModel?expected.dest.audioUrl:'')||s.model!==expected.model||(s.audioModel||'')!==expected.audioModel))throw Error('invalid');
      current=s;resetDraft();announce(true);
      note(op==='configure'?'配置已保存在本机服务内存。尚未调用在线模型；可先准备一份虚构测试草稿。':'已断开模型，移除本机内存配置，并取消正在进行的 AI 请求。已发送的材料无法撤回。');
      $('note').focus();
    }catch(e){
      if(marker!==epoch)return;
      current=null;drop();writing=false;
      // Other tabs may have changed settings, or the write may have reached
      // the local server before an interrupted response. Recheck, never retry.
      announce(true);
      note(e.status===409?'配置已由另一页更改，本次未保存。请核对最新状态并重新输入密钥。':'未取得本机服务的成功回执。已清空密钥并刷新状态；没有自动重试。');
      await refresh();
    }finally{if(marker===epoch){request=null;writing=false;controls();label();}}
  }
  function stageSample(e){
    if(!e.isTrusted||!current||current.provider!=='remote'||writing||review||dirty())return;
    const staged=!doc.dispatchEvent(new CustomEvent('skypilot:prepare-synthetic-check',{
      cancelable:true,detail:{revision:current.configurationRevision}
    }));
    note(staged?'合成样例已放入 AI 草稿，未发送。':'未填入示例。请保留或自行清空已有草稿、核对和结果；若配置刚刚更改，可刷新模型状态后再试。');
  }
  sample.addEventListener('click',stageSample);
  for(const id of [...fields,'protocol'])$(id).addEventListener(id==='protocol'?'change':'input',()=>{if(review){drop();note('输入已修改，请重新核对。');}controls();});
  $('review').addEventListener('click',showReview);
  $('cancel').addEventListener('click',()=>{drop();controls();note('尚未写入配置。');$('base').focus();});
  $('confirm').addEventListener('click',()=>void write('configure'));
  $('disconnect').addEventListener('click',()=>void write('disconnect'));
  $('refresh').addEventListener('click',()=>{note('只检查本机状态，不调用在线模型。');void refresh();});
  let recheckOnOpen=false;
  root.addEventListener('toggle',()=>{
    if(root.open){
      if(recheckOnOpen){recheckOnOpen=false;void refresh();}
      return;
    }
    // Closing the editor clears local drafts, not the server configuration.
    // An interrupted reply cannot prove the service did not apply a write.
    const submitted=writing;
    invalidate();recheckOnOpen=true;
    if(submitted)announce(true);
    note(submitted?'输入已清空。之前提交的配置可能已处理，重新展开可核对本机状态。':'输入和核对预览已清空；没有断开已配置的模型。');
  });
  doc.addEventListener('skypilot:stop',()=>{invalidate();note('已清空本页输入。断开模型可移除服务内存配置。');void refresh();});
  const peerEvent=e=>{
    if(e.data!=='changed')return;
    invalidate();announce(false);note('另一页已更改模型配置，旧核对内容和输入已清空。');void refresh();
  };
  const connect=()=>{if(!call||peers)return;try{peers=new BroadcastChannel('skypilot:model-settings');peers.onmessage=peerEvent;}catch{/* revision checks remain authoritative */}};
  connect();env.addEventListener('pagehide',()=>{invalidate();peers?.close();peers=null;});
  env.addEventListener('pageshow',e=>{if(e.persisted){invalidate();connect();announce(false);void refresh();}});
  // No persistence, clipboard access, outbound model calls or initial key.
  controls();label();if(call)void refresh();
}
if(typeof document!=='undefined')mount(document,window);
