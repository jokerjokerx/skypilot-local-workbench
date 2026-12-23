import {makeAdapter,watch} from "./adapter.mjs";
import {ReadOnce} from "./session.mjs";
const el = id=>document.getElementById(id);
const lease = new ReadOnce(makeAdapter(chrome));
let closed = false;
function end(message) {
  closed = true; lease.invalidate(); el("read").disabled=true; el("send").disabled=true; el("send").hidden=true; el("manual").hidden=true;
  el("code").value=""; el("receipt").value=""; el("facts").replaceChildren(); el("status").textContent=message;
}
const stale = ()=>end("本次观察已失效。请返回练习页，从工具栏重新打开。");
const unwatch=watch(chrome,lease,stale);
const expiry=setTimeout(stale,90_000);
window.addEventListener("pagehide",()=>{stale(); clearTimeout(expiry); unwatch();},{once:true});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState!=="visible")stale();});
const states={enabled:"可用",disabled:"已禁用",unavailable:"不可见或无法确认"};
const labels={inventory:"盘点预览",report:"导出报告",filter:"筛选仓库"};
el("read").addEventListener("click",async()=>{
  if(closed)return;
  el("read").disabled=true;
  const code=el("code").value.trim().toUpperCase(); el("code").value="";
  const out=await lease.inspect(code);
  if(closed)return;
  if(out.status!=="OK"){end(out.status==="STALE"?"标签或文档已变化，请重新打开。":"未能确认本次练习页和练习码；未返回状态。");return;}
  el("status").textContent="已观察一次（历史快照，不是操作许可）。";
  for(const [key,label] of Object.entries(labels)){
    const li=document.createElement("li");li.textContent=label+"："+states[out.receipt[key]];el("facts").append(li);
  }
  el("receipt").value=JSON.stringify(out.receipt);
  el("send").hidden=false; el("send").disabled=false; el("manual").hidden=false;
});
el("send").addEventListener("click",async()=>{
  if(closed || el("send").disabled)return;
  el("send").disabled=true; el("status").textContent="正在发送本轮回执……";
  const out=await lease.send();
  if(closed)return;
  if(out.status==="SENT") {
    el("status").textContent="工作台已接收。切回工作台可查看。"; el("manual").hidden=true; el("receipt").value="";
  }else if(out.status==="REFUSED") {
    el("status").textContent="工作台未接收本次发送。先核对工作台；需要时可用下方备用回执。"; el("manual").open=true;
  }else {
    el("status").textContent="未确认送达。先查看工作台；若未收到，可用下方备用回执。"; el("manual").open=true;
  }
});
if(await lease.bind() && !closed) {
  el("read").disabled=false;el("status").textContent="已绑定本次打开时的练习标签，等待你手动读取。";
} else if(!closed) end("不是当前授权的本机练习页，或标签尚未就绪。");
