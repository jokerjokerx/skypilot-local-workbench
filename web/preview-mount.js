import {mountWindowPreview} from '/window-preview.js';

const byId=id=>document.getElementById(id);
const pane=byId('window-preview');
const preview=mountWindowPreview({
 startButton:byId('window-preview-start'),stopButton:byId('window-preview-stop'),
 video:byId('window-preview-video'),status:byId('window-preview-status')
});
pane.addEventListener('toggle',()=>{if(!pane.open)preview.stop();});
document.addEventListener('skypilot:stop',()=>preview.stop());

const token=document.querySelector('meta[name="skypilot-session"]')?.content||'';
const urlBox=byId('practice-url'),pairBox=byId('practice-pair'),status=byId('practice-status'),openLink=byId('practice-open');
let round=0,pending=null,timer=null,active=false,expires=0;
const canonical='http://127.0.0.1:39817/skypilot-practice-v1';
async function local(route,data,signal){
 const r=await fetch('/api/browser/'+route,{method:'POST',credentials:'same-origin',headers:{
  'Content-Type':'application/json','X-SkyPilot-Session':token
 },body:JSON.stringify(data),signal});
 const x=await r.json();if(!r.ok||x.ok!==true)throw new Error('local app declined');
 return x;
}
function clear(){
 round++;pending?.abort();pending=null;clearTimeout(timer);active=false;expires=0;urlBox.value='';pairBox.value='';
 openLink.hidden=true;openLink.removeAttribute('href');
 byId('practice-copy').disabled=true;byId('practice-stop').disabled=true;byId('practice-start').disabled=false;
}
async function observe(current){
 if(round!==current||!active)return;
 if(Date.now()>=expires){clear();status.textContent="本轮练习已到期。";return;}
 try{
  const q=await local('poll',{},pending?.signal);
  if(round!==current||!active)return;
  if(typeof q.summary==='string'&&q.summary.length<260)status.textContent='收到练习回执：'+q.summary;
 }catch{if(round!==current||!active)return;status.textContent='暂时没有收到本机回执，可以结束后重启。';}
 if(round===current&&active)timer=setTimeout(()=>observe(current),1200);
}
byId('practice-start').addEventListener('click',async()=>{
 clear();const current=round;pending=new AbortController();
 byId('practice-start').disabled=true;byId('practice-stop').disabled=false;status.textContent='准备固定本机练习页…';
 try{
  const r=await local('start',{alternate:false},pending.signal);
  if(round!==current)return;
  if(r.url!==canonical||typeof r.pair!=='string'||!/^[A-F0-9]{16}$/.test(r.pair))throw new Error('unexpected practice response');
  urlBox.value=r.url;pairBox.value=r.pair;byId('practice-copy').disabled=false;active=true;expires=Date.now()+5*60_000;
  openLink.href=canonical;openLink.hidden=false;
  status.textContent='点“打开本机练习页”，再打开扩展并输入练习码。若无法打开，可复制网址。';
  timer=setTimeout(()=>observe(current),500);
 }catch{
  if(round!==current)return;
  clear();status.textContent='本机练习没有启动。端口可能被占用，未打开其他网站。';
 }
});
openLink.addEventListener('click',event=>{
 if(!event.isTrusted||!active||Date.now()>=expires||openLink.href!==canonical){
  event.preventDefault();
  if(active&&Date.now()>=expires){clear();status.textContent='本轮练习已到期。';}
 }
});
byId('practice-copy').addEventListener('click',async()=>{
 if(!active||urlBox.value!==canonical)return;
 try{await navigator.clipboard.writeText(canonical);status.textContent='本机练习网址已复制。';}
 catch{urlBox.focus();urlBox.select();status.textContent='已选中本机网址，可手动复制。';}
});
byId('practice-stop').addEventListener('click',async()=>{
 clear();const current=round;status.textContent='正在结束本机练习…';
 try{await local('stop',{});if(round===current)status.textContent='练习已停止。';}
 catch{if(round===current)status.textContent='页面已清空；暂未收到服务端停止确认。';}
});
document.addEventListener('skypilot:stop',()=>{clear();status.textContent='已清空练习；总停止同时撤销本机服务轮次。';});
