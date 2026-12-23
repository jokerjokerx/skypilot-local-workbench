import { recordReceipt } from './local-receipts.mjs';

const host=document.getElementById('desktop-apps');
if (host) {
  const list=document.getElementById('desktop-apps-list');
  const info=document.getElementById('desktop-apps-status');
  const token=document.querySelector('meta[name="skypilot-session"]')?.content||'';
  const known=new Set(['files','editor','calculator','settings']);
  let epoch=0, active=null;
  async function post(path,data,signal) {
    const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-SkyPilot-Session':token},body:JSON.stringify(data),signal});
    const json=await r.json();
    if(!r.ok||!json.ok)throw new Error('request declined');
    return json;
  }
  async function open(id) {
    if(!known.has(id)||active)return;
    const version=++epoch;
    const request=new AbortController();active=request;
    info.textContent='正在向本机发出请求…';
    try {
      const v=await post('/api/desktop/open',{id},request.signal);
      if(version===epoch&&!request.signal.aborted){
        info.textContent=v.message;
        if(v.status==='started')recordReceipt('desktop.startRequested');
      }
    } catch {if(version===epoch)info.textContent='未确认启动请求，未自动重试。';}
    finally {if(active===request)active=null;}
  }
  let ready=false;
  let checking=null;
  async function detect() {
    if(ready||checking)return;
    const req=new AbortController();checking=req;
    const prior=epoch;
    try {
      const v=await post('/api/desktop/status',{},req.signal);
      if(prior!==epoch)return;
      ready=true;
      for(const item of v.entries) {
        if(!known.has(item.id))continue;
        const b=document.createElement('button');
        b.className='button button-secondary';b.type='button';
        b.textContent=item.label;b.disabled=!item.available;
        b.addEventListener('click',e=>{if(e.isTrusted)void open(item.id);});
        list.append(b);
      }
      info.textContent=v.enabled ? '只启动列出的应用，不向其他软件输入内容。' :
        '未启用图形桌面启动。请在本机桌面以 --desktop 启动；不影响文件和表格。';
    } catch{if(prior===epoch)info.textContent='未能检查本机应用入口。';}
    finally {if(checking===req)checking=null;}
  }
  function reset() {
    ++epoch;
    active?.abort(); checking?.abort();
    active=null; checking=null; ready=false;
    list.replaceChildren();
    info.textContent='已停止等待。已经打开的其他应用不会被关闭。';
  }
  document.addEventListener('skypilot:stop',reset);
  document.defaultView?.addEventListener('pagehide',reset);
  document.getElementById('desktop-apps-check').addEventListener('click',e=>{if(e.isTrusted)void detect();});
}
