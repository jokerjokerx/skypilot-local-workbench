// A single explicit handoff: the visible AI text -> a NEW local .txt in one fixed editor.
// Status is read-only. No automatic prepare/commit; no arbitrary paths, executable names or clipboard.
const destination = 'Mousepad · ~/SkyPilot-Drafts/（新建 .txt）';
const privateDir = '~/SkyPilot-Drafts/';
const fileAt = d => privateDir + (typeof d?.basename === 'string' && /^Draft-[0-9a-f]{32}\.txt$/.test(d.basename) ? d.basename : '');
const validId = s => typeof s === 'string' && /^[0-9a-f]{32}$/.test(s);
const validText = s => typeof s === 'string' && !!s.trim() && s.length <= 8000 &&
  !/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u061C\u200E\u200F\u202A-\u202E\u2066-\u2069\uD800-\uDFFF]/u.test(s);
const present = n => n?.isConnected && !n.closest('[hidden],[inert],[aria-hidden="true"],details:not([open])') && n.getClientRects().length !== 0;
const uncertain = '无法确认副本是否已创建；不要重复提交。请在本机 ' + privateDir + ' 检查一次。';

export function mountNativeDraft(doc = document) {
  const w = doc.defaultView;
  const $ = id => doc.getElementById('native-draft-' + id);
  const result = doc.getElementById('ai-result'), output = doc.getElementById('ai-output');
  const open = $('start'), review = $('review'), preview = $('text'), confirm = $('confirm');
  if (!result || !output || !open || open.dataset.ndMounted) return;
  open.dataset.ndMounted = 'true';
  let available = false, checked = false, active = null, generation = 0, spent = -1;
  const panel = $('panel'), log = $('log');
  const note = s => { $('note').textContent = s; };
  const token = doc.querySelector('meta[name="skypilot-session"]')?.content;
  const local = w.isSecureContext && w.top === w.self && ['http:','https:'].includes(w.location.protocol) &&
    ['127.0.0.1','[::1]','localhost'].includes(w.location.hostname) && token && token !== '__SKYPILOT_SESSION__';
  async function post(method, body, keepalive = false) {
    const r = await w.fetch('/api/desktop/draft/' + method, {
      method:'POST', mode:'same-origin', redirect:'error', credentials:'omit', cache:'no-store',
      keepalive, ...(method === 'commit' ? {signal:w.AbortSignal.timeout(15000)} : {}), headers:{'Content-Type':'application/json','X-SkyPilot-Session':token}, body:JSON.stringify(body)
    });
    return {success:r.ok, status:r.status, data:await r.json()};
  }
  function cancelId(id, onExit) {
    if (validId(id)) void post('cancel', {reviewId:id}, onExit).catch(() => {}); // never retry; server expires the review
  }
  function controls() {
    open.disabled = !available || !!active || spent === generation;
    open.setAttribute('aria-expanded', String(!review.hidden));
    confirm.disabled = active?.phase !== 'ready';
  }
  function newReceipt() {
    const li = doc.createElement('li'), span = doc.createElement('span'), dismiss = doc.createElement('button');
    span.setAttribute('role','status'); span.setAttribute('aria-live','polite');
    span.textContent = '已提交一次创建请求，正在等待本机回执。';
    dismiss.type = 'button'; dismiss.className = 'button button-secondary'; dismiss.textContent = '收起此回执';
    dismiss.addEventListener('click',() => {li.remove(); if (!log.childElementCount) $('receipts').hidden = true;});
    li.append(span, doc.createTextNode(' '), dismiss); log.prepend(li); $('receipts').hidden = false;
    return s => {if (li.isConnected) span.textContent = s;};
  }
  function clearReview() {
    review.hidden = true; preview.textContent = ''; $('destination').textContent = ''; confirm.disabled = true;
  }
  function intact(a) {
    return active === a && a.generation === generation && !doc.hidden && present(output) && present(review) &&
      doc.getElementById('ai-output') === output && result.contains(output) && !output.childElementCount &&
      output.textContent === a.text && preview.textContent === a.text && $('destination').textContent === destination;
  }
  function close(message='', onExit=false, restoreFocus=false) {
    const a = active; active = null;
    if (a) {
      w.clearTimeout(a.timer);
      if (a.phase === 'ready') cancelId(a.id, onExit);
      // A late prepare is cancelled on receipt. An already-sent commit cannot be undone.
      if (a.phase === 'sent') { a.receipt(uncertain); message = ''; }
      a.text = ''; a.id = null;
    }
    clearReview(); note(message); controls();
    if (restoreFocus && present(open) && !open.disabled) open.focus();
  }
  async function begin(e) {
    if (!e.isTrusted || !available || active || spent === generation || doc.hidden || !present(open) || !present(output)) return;
    if (log.childElementCount >= 8) { note('当前已保留 8 条操作回执。请先收起一条，再核对新的副本。');return; }
    const text = output.textContent;
    if (output.childElementCount || !validText(text)) {
      note('无法创建：只接受非空、最多 8,000 个 UTF-16 单元的纯文本，不含异常控制或方向字符；不会自动改写或截断。'); return;
    }
    const a = {generation,phase:'preparing',text,id:null,started:w.performance.now(),timer:null}; active = a;
    $('destination').textContent = destination; preview.textContent = text; review.hidden = false;
    note('正在准备核对，不会写入文件。');controls(); $('title').focus();
    a.timer = w.setTimeout(() => { if (active === a) close('本次核对已过期，未发送创建请求。',false,true); }, 60000);
    try {
      const {success,data} = await post('prepare',{text});
      const id = data?.reviewId;
      if (!intact(a) || !success || data?.ok !== true || !validId(id) ||
          data.destination !== destination || data.expiresInSeconds !== 60 || w.performance.now() - a.started >= 60000) {
        if (validId(id)) cancelId(id,false);
        if (active === a) close('本次核对不可用，未发送创建请求。其他待核对内容须先取消或等候到期。',false,true);
        return;
      }
      a.phase = 'ready'; a.id = id; controls();
      note('请核对正文和目的地。仅在下方确认后才会创建一个副本。');
    } catch { if (active === a) close('无法准备核对，未发送创建请求。',false,true); }
  }
  async function commit(e) {
    const a = active;
    if (!e.isTrusted || a?.phase !== 'ready') return;
    if (!intact(a) || !present(confirm) || w.performance.now() - a.started >= 60000) {
      close('副本预览已失效，未发送创建请求。',false,true); return;
    }
    const id = a.id;
    a.phase = 'sent'; a.receipt = newReceipt(); spent = generation; a.text = ''; a.id = null;
    w.clearTimeout(a.timer); clearReview(); controls(); note('已提交一次创建请求；不自动重试。');
    try {
      const {success,status,data} = await post('commit',{reviewId:id});
      const known = data?.destination === destination && data.windowVerified === false;
      if (success && data?.ok === true && known && data.fileCreated === true && data.dispatchRequested === true)
        a.receipt('已创建一个新的 TXT，并已向 Mousepad 发出打开请求；没有验证窗口是否出现。副本保留在 ' + fileAt(data));
      else if (!success && data?.ok === false && known && data.dispatchRequested === false && status === 503 &&
               data.fileCreated === true && data.code === 'created_not_dispatched')
        a.receipt('副本已创建并保留在 ' + fileAt(data) + '；未能向编辑器发出打开请求。不要重复创建。');
      else if (!success && data?.ok === false && known && data.dispatchRequested === false && status === 503 &&
               data.fileCreated === false && ['create_failed','destination_unavailable'].includes(data.code)) {
        a.receipt('本机服务确认这次没有创建副本，也没有发出打开请求。如要再试，须重新核对全文并手动确认。');
        if (active === a && a.generation === generation) spent = -1;
      } else a.receipt(uncertain);
    } catch { a.receipt(uncertain); }
    finally { if (active === a) { active = null; controls(); note(''); } }
  }
  open.addEventListener('click',begin);confirm.addEventListener('click',commit);
  $('cancel').addEventListener('click',() => {if (active && active.phase !== 'sent') close('已取消核对，未发送创建请求。',false,true);});
  review.addEventListener('keydown', e => { if (e.key === 'Escape') {e.preventDefault();close('已取消核对，未发送创建请求。',false,true);} });
  // Invalidate on any replacement even if the next turn renders the same string.
  new w.MutationObserver(records => {
    if (records.length) { generation++; close(); }
  }).observe(output,{characterData:true,childList:true,subtree:true});
  const interrupt = () => { if (active && active.phase !== 'sent' && !intact(active)) close('核对已失效，未发送创建请求。'); };
  new w.MutationObserver(interrupt).observe(doc.body,{subtree:true,attributes:true,attributeFilter:['hidden','open','inert','aria-hidden']});
  doc.addEventListener('input',e => {
    if (active && ['ai-task','ai-source','ai-follow-task'].includes(e.target?.id)) close('输入已更改，原核对已取消。');
  });
  const leave = () => { if (active && active.phase !== 'sent') close('已离开核对，未发送创建请求。', true); };
  w.addEventListener('blur',leave);doc.addEventListener('visibilitychange',() => {if(doc.hidden)leave();});
  w.addEventListener('pagehide',() => close('',true));
  doc.addEventListener('skypilot:stop',() => close('',true));
  doc.addEventListener('skypilot:provider-changed',() => close('',true));
  async function status() {
    if (checked) return; checked = true;
    $('mode').textContent = '本机编辑器未启用：需要 Linux 图形桌面、Mousepad 和 --desktop；仍可下载新的 TXT。';
    if (!local) return;
    try {
      const {success,data} = await post('status',{});
      available = success && data?.ok === true && data.available === true && data.destination === destination;
      if (available) $('mode').textContent = '本机编辑器：Mousepad。手动核对后才会新建一个 TXT；也可以只下载。';
      controls();
    } catch {/* unavailable, keep manual download */}
  }
  panel.querySelector('summary').addEventListener('click',e => {if (e.isTrusted && !panel.open) void status();});
}
if (typeof document !== 'undefined') mountNativeDraft();
