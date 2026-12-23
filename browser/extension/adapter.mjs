import {inspectPractice} from "./observe.mjs";
export function makeAdapter(api) {
  return {
    async current() {
      const tabs = await api.tabs.query({active:true,currentWindow:true});
      if (tabs.length !== 1) return null;
      const focused = await api.windows.getLastFocused({populate:false});
      return focused?.focused === true && focused.type === "normal" && tabs[0].windowId === focused.id ? tabs[0] : null;
    },
    inject(tabId, doc, code, phase, offer) {
      return api.scripting.executeScript({
        target: doc === undefined ? {tabId,frameIds:[0]} : {tabId,documentIds:[doc]},
        world:"ISOLATED",func:inspectPractice,args:offer===undefined?[code,phase]:[code,phase,offer]
      });
    }
  };
}
export function watch(api,lease,stale) {
  // Do not inspect unrelated tabs or collect event data. Each event only revokes an open popup.
  const subscriptions = [
    [api.tabs.onActivated, i=>{if(lease.concernsWindow(i.windowId)) stale();}],
    [api.tabs.onUpdated, (id,d)=>{if(lease.concernsTab(id) &&
      ("url" in d || d.status === "loading" || d.discarded === true || d.frozen === true)) stale();}],
    [api.tabs.onRemoved, id=>{if(lease.concernsTab(id)) stale();}],
    [api.tabs.onDetached, id=>{if(lease.concernsTab(id)) stale();}],
    [api.tabs.onReplaced, (_,id)=>{if(lease.concernsTab(id)) stale();}],
    [api.windows.onFocusChanged, ()=>stale()]
  ];
  for(const [e,cb] of subscriptions) e.addListener(cb);
  return ()=>{for(const [e,cb] of subscriptions) e.removeListener(cb);};
}
