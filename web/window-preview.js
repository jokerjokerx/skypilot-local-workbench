// Deliberate, temporary local preview. It never captures automatically, exports
// pixels, invokes the app backend, uploads, reads window titles, or uses canvas.
export const MAX_WINDOW_PREVIEW_MS = 20_000;
const RECHECK_MS = 200;

const chooserOptions = () => ({
  video: { displaySurface: "window" },
  audio: false,
  monitorTypeSurfaces: "exclude",
  surfaceSwitching: "exclude",
  selfBrowserSurface: "exclude",
  systemAudio: "exclude",
  windowAudio: "exclude",
  preferCurrentTab: false
});
const message = {
  idle: "只预览你在浏览器里明确选择的单个窗口。不同步、不保存。",
  unavailable: "当前浏览器或页面不支持单窗口预览。请在受信任的本机地址打开工作台。",
  choosing: "请在浏览器弹窗选择一个窗口。不会接受整个屏幕或浏览器标签页。",
  previewing: "窗口正在本机预览，最多 20 秒。可随时停止。",
  denied: "未获得可预览的窗口。没有开始预览。",
  wrong: "只接受一个无音频的窗口。整屏、浏览器标签页或无法识别的来源已拒绝。",
  stopped: "已停止窗口预览。若浏览器选择器还开着，晚到的授权会被丢弃。",
  expired: "预览时间已到。已停止窗口共享。",
  background: "页面已离开前台，窗口预览已停止。",
  ended: "窗口共享已结束。未自动重新连接。",
  lost: "窗口来源改变或无法再验证，预览已停止。",
  error: "无法在本机播放该窗口预览，已释放共享。"
};

function uniqueTracks(stream) {
  // Rejected streams must be released as well. Use all available track lists to
  // defensively handle a malformed candidate without retaining its payload.
  const found = new Set();
  for(const name of ["getTracks","getVideoTracks","getAudioTracks"]) {
    try {
      for(const track of stream?.[name]?.() ?? []) if(track) found.add(track);
    } catch { /* No fallback that accepts a stream. */ }
  }
  return found;
}
function release(stream,known=null) {
  const tracks=uniqueTracks(stream); if(known)tracks.add(known);
  for(const track of tracks) {
    try { track.stop(); } catch { /* Other tracks still get released. */ }
  }
}
function classify(stream) {
  try {
    const all = stream.getTracks(), video = stream.getVideoTracks(), audio = stream.getAudioTracks();
    if(all.length!==1 || video.length!==1 || audio.length!==0 || all[0]!==video[0]) return null;
    const track=video[0];
    return track.kind==="video" && track.readyState==="live" && track.enabled===true &&
      track.getSettings().displaySurface==="window" ? track : null;
  } catch { return null; }
}
function secureTopLevel(env) {
  try {
    const l=env.location;
    return env.isSecureContext===true && env.self===env.top &&
      (l.protocol==="http:" || l.protocol==="https:") &&
      ["127.0.0.1","localhost","[::1]"].includes(l.hostname) &&
      !l.username && !l.password;
  } catch { return false; }
}

/**
 * Bind the four DOM hooks. Only the explicitly clicked, trusted start control
 * can invoke the chooser. Controller intentionally exposes stop/dispose only.
 * Second parameter substitutes the chooser, visibility and clock in tests.
 */
export function mountWindowPreview({startButton,stopButton,video,status}, env=globalThis) {
  if(!startButton || !stopButton || !video || !status) throw new TypeError("Window preview requires four DOM elements.");
  const doc=env.document;
  const media=env.navigator?.mediaDevices;
  const supported=secureTopLevel(env) && typeof media?.getDisplayMedia==="function" && !!doc &&
    typeof video.play==="function" && "srcObject" in video;
  let generation=0, request=null, active=null, disposed=false;
  const now=()=>env.performance.now();
  const foreground=()=>doc.visibilityState==="visible" && secureTopLevel(env);
  const put=(key)=>{status.textContent=message[key];};
  const controls=()=>{
    startButton.disabled=!supported||disposed||!!request||!!active;
    stopButton.disabled=disposed||(!request&&!active);
  };
  function hide() {
    video.hidden=true;
    try { video.pause(); } catch {}
    try { video.srcObject=null; } catch {}
  }
  function finish(key) {
    ++generation;
    const priorRequest=request, prior=active;
    request=null;active=null;
    if(priorRequest) env.clearTimeout(priorRequest.expiry);
    if(prior) {
      env.clearTimeout(prior.expiry);env.clearInterval(prior.verify);
      prior.track.removeEventListener("ended",prior.ended);
      prior.track.removeEventListener("mute",prior.lost);
      prior.stream.removeEventListener("addtrack",prior.lost);
      prior.stream.removeEventListener("removetrack",prior.lost);
      video.removeEventListener("error",prior.playError);
      video.removeEventListener("resize",prior.inspect);
    }
    // Hide and detach first. Other generation callbacks can never expose an old frame.
    hide();
    if(prior) release(prior.stream,prior.track);
    put(key);controls();
  }
  function routeLost() {
    if((request||active) && doc.visibilityState!=="visible") finish("background");
  }
  function leave() {
    if(request||active) finish("background");
  }
  async function start(event) {
    if(event.isTrusted!==true||disposed||!supported||request||active||!foreground()) return;
    if(env.navigator.userActivation && env.navigator.userActivation.isActive!==true) return;
    const my=++generation, waitUntil=now()+MAX_WINDOW_PREVIEW_MS;
    // Browser jump at time limit is fail-closed; OS picker may remain open but no
    // late result can attach. The separate display lease also lasts at most 20s.
    put("choosing");
    request={expiry:env.setTimeout(()=>{if(generation===my && request)finish("stopped");},MAX_WINDOW_PREVIEW_MS)};
    controls();
    let stream;
    try {
      // Reach this call synchronously within the trusted activation event.
      stream=await media.getDisplayMedia(chooserOptions());
    } catch {
      if(generation===my && request) finish("denied");
      return;
    }
    if(disposed||generation!==my||!request||!foreground()||now()>=waitUntil) {
      release(stream);
      if(generation===my && request) finish("stopped");
      return;
    }
    env.clearTimeout(request.expiry);request=null;
    const track=classify(stream);
    if(!track) {release(stream);finish("wrong");return;}
    const until=now()+MAX_WINDOW_PREVIEW_MS;
    const isOurs=()=>generation===my && active?.stream===stream;
    const inspect=()=>{
      if(!isOurs())return;
      if(now()>=until)finish("expired");
      else if(!foreground())finish("background");
      else if(classify(stream)!==track || track.muted===true || video.isConnected===false)finish("lost");
    };
    active={
      stream,track,inspect,ended:()=>{if(isOurs())finish("ended");},
      lost:()=>{if(isOurs())finish("lost");},playError:()=>{if(isOurs())finish("error");},
      expiry:env.setTimeout(()=>{if(isOurs())finish("expired");},MAX_WINDOW_PREVIEW_MS),
      verify:env.setInterval(inspect,RECHECK_MS)
    };
    try {
      track.addEventListener("ended",active.ended);
      track.addEventListener("mute",active.lost);
      stream.addEventListener("addtrack",active.lost);
      stream.addEventListener("removetrack",active.lost);
      video.addEventListener("error",active.playError);
      video.addEventListener("resize",inspect);
      inspect();
      if(!isOurs())return;
      video.muted=true;video.playsInline=true;video.autoplay=false;video.controls=false;
      video.disablePictureInPicture=true;video.disableRemotePlayback=true;
      // No assignment at all until post-grant classification and generation checks.
      video.srcObject=stream;
      await video.play();
      inspect();
      if(!isOurs())return;
      video.hidden=false;
      put("previewing");controls();
    } catch {if(isOurs())finish("error");}
  }
  function clickedStop(){if(request||active)finish("stopped");}
  // Start from a known detached state; this component owns this dedicated video.
  hide();put(supported?"idle":"unavailable");controls();
  if(supported){
    startButton.addEventListener("click",start);
    stopButton.addEventListener("click",clickedStop);
    doc.addEventListener("visibilitychange",routeLost);
    env.addEventListener("pagehide",leave);
  }
  return Object.freeze({
    stop:clickedStop,
    dispose(){
      if(disposed)return;
      disposed=true;
      if(request||active) finish("stopped");else {hide();controls();}
      if(supported){
        startButton.removeEventListener("click",start);
        stopButton.removeEventListener("click",clickedStop);
        doc.removeEventListener("visibilitychange",routeLost);
        env.removeEventListener("pagehide",leave);
      }
    }
  });
}
