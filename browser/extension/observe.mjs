// Chrome serializes this function into the ISOLATED world. It must be self-contained.
// Never read document text, fields, URLs of links, attributes not specified here, or frames.
export function inspectPractice(code, phase, selected = null) {
  if (location.href !== "http://127.0.0.1:39817/skypilot-practice-v1" ||
      window !== window.top || document.visibilityState !== "visible" ||
      document.contentType !== "text/html" || !/^[A-F0-9]{16}$/.test(code) ||
      (phase !== "probe" && phase !== "read" && phase !== "send")) return null;
  const marker = document.getElementById("skypilot-pair-v1");
  if (!marker || marker.tagName !== "META" || marker.parentElement !== document.head ||
      marker.getAttribute("content") !== code) return null;
  const run = marker.getAttribute("data-run");
  const rawUntil = marker.getAttribute("data-expires");
  if (!/^[A-F0-9]{16}$/.test(run ?? "") || !/^\d{13}$/.test(rawUntil ?? "")) return null;
  const remaining = Number(rawUntil) - Date.now();
  if (remaining <= 0 || remaining > 300_000) return null;
  if (phase === "probe") return run;
  const main = document.body?.firstElementChild;
  if (!main || document.body.childElementCount !== 1 || main.id !== "skypilot-demo" ||
      main.tagName !== "MAIN" || main.childElementCount !== 3) return null;
  const states = [];
  for (const [i, id] of ["inventory", "report", "filter"].entries()) {
    const button = main.children[i];
    if (button.tagName !== "BUTTON" || button.id !== id || button.getAttribute("type") !== "button") return null;
    const rect = button.getBoundingClientRect();
    const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
    const style = getComputedStyle(button);
    const visible = typeof button.checkVisibility === "function" &&
      button.checkVisibility({checkOpacity:true,checkVisibilityCSS:true,contentVisibilityAuto:true}) && !document.body.hidden && !main.hidden && !button.hidden && style.display !== "none" &&
      style.visibility === "visible" && Number(style.opacity) > 0 && rect.width > 0 && rect.height > 0 &&
      x >= 0 && y >= 0 && x < innerWidth && y < innerHeight && document.elementFromPoint(x, y) === button;
    states.push(!visible ? "unavailable" : button.disabled ? "disabled" : "enabled");
  }
  if (phase === "read") return {run, states};
  if (!selected || selected.run !== run || !Array.isArray(selected.states) ||
      selected.states.length !== 3 || !states.every((s,i)=>s === selected.states[i])) return null;
  // The only network call in the module is triggered by a second explicit popup click.
  // Runs in this owned document's isolated world; the popup itself has connect-src 'none'.
  const controller = new AbortController();
  const discard = ()=>controller.abort();
  const visibility = ()=>{if(document.visibilityState!=="visible") discard();};
  const deadline = setTimeout(discard, 2400);
  document.addEventListener("visibilitychange", visibility);
  window.addEventListener("pagehide", discard);
  const receipt = {schema:"skypilot.practice.v1",run,inventory:states[0],report:states[1],filter:states[2]};
  return fetch("http://127.0.0.1:39817/skypilot-practice-v1/receipt", {
    method:"POST",headers:{"Content-Type":"application/json"},mode:"same-origin",credentials:"omit",
    redirect:"error",cache:"no-store",referrerPolicy:"no-referrer",signal:controller.signal,
    body:JSON.stringify({pair:code,receipt})
  }).then(reply=>reply.ok && reply.url==="http://127.0.0.1:39817/skypilot-practice-v1/receipt"
    ? "accepted" : reply.status===403 ? "refused" : null).catch(()=>null).finally(()=>{
    clearTimeout(deadline);
    document.removeEventListener("visibilitychange",visibility);
    window.removeEventListener("pagehide",discard);
  });
}
