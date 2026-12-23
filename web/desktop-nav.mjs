// Fixed local fragments only. Opening a panel is navigation, not a request to operate a tool.
// Never close another panel: several tools intentionally clear their working data on close.
const tools = new Set(['local-files','local-text','desktop-apps','window-preview','stock-workbench','stock-compare']);
const home = 'desk-tools';
const hub = document.getElementById(home);
let lastTool = null;

function goTo(id) {
  if (id === home) {
    if (!hub) return;
    const focusTarget = (lastTool && hub.querySelector('a[href="#' + lastTool + '"]')) || hub;
    focusTarget.focus({preventScroll:true});
    // Reveal the previously active card even in a compact, short viewport.
    focusTarget.scrollIntoView({block:focusTarget===hub ? 'start' : 'nearest',behavior:'instant'});
    return;
  }
  if (!tools.has(id)) return;
  const panel = document.getElementById(id);
  if (!(panel instanceof HTMLDetailsElement)) return;
  panel.open = true;
  lastTool = id;
  const summary = panel.querySelector(':scope > summary');
  if (summary) {
    summary.focus({preventScroll:true});
    summary.scrollIntoView({block:'start',behavior:'instant'});
  }
}

const fragment = () => location.hash.slice(1);
// Other first-party paths (the palette and file → text handoff) also focus a tool.
document.addEventListener('focusin', event => {
  let panel = event.target instanceof Element ? event.target.closest('details') : null;
  while (panel && !tools.has(panel.id)) panel = panel.parentElement?.closest('details');
  if (panel) lastTool = panel.id;
});
document.addEventListener('click', event => {
  // Keep middle click, modifiers and browser defaults outside our own navigation intact.
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const a = event.target instanceof Element ? event.target.closest('a[href^="#"]') : null;
  if (!a || (a!==document.querySelector('.brand') && !hub?.contains(a))) return;
  const id = a.hash.slice(1);
  if (id !== home && !tools.has(id)) return;
  event.preventDefault();
  // Same-document, user-initiated transition. Move focus before the next keypress:
  // native hashchange is asynchronous and could otherwise steal focus after Tab.
  if (id !== fragment()) history.pushState(null,'','#' + id);
  goTo(id);
});
window.addEventListener('hashchange', () => goTo(fragment()));
goTo(fragment());
// Browsers may apply their initial native fragment focus *after* deferred modules run.
// Recover only when that native placement (or body) still owns focus, never a user input.
const initial = fragment();
if (tools.has(initial)) window.addEventListener('load',()=>requestAnimationFrame(()=>{
  const panel = document.getElementById(initial), active = document.activeElement;
  if (fragment()===initial && (active===document.body || active===panel)) goTo(initial);
}),{once:true});
