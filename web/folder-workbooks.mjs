/** Browser-only inventory discovery. No content readers, path I/O, logging, persistence or network. */
export const WORKBOOK_SELECTED = 'skypilot:select-local-workbook';
export const FOLDER_LIMITS = Object.freeze({
  files: 2000, workbooks: 400, fileBytes: 16 * 1024 * 1024,
  pathLength: 640, componentLength: 180, depth: 20,
});
const authorization = new WeakMap();
const forbidden = /[\\/:\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u;
const folderProblem = (message, code) => Object.assign(new Error(message), { code });
let mounts = 0;

export function validateRelativePath(path, fileName) {
  if (typeof path !== 'string' || path.length > FOLDER_LIMITS.pathLength) return null;
  const parts = path.split('/');
  if (parts.length < 2 || parts.length > FOLDER_LIMITS.depth) return null;
  if (parts.some(p => !p || p.length > FOLDER_LIMITS.componentLength || p !== p.trim()
    || p === '.' || p === '..' || forbidden.test(p))) return null;
  if (parts.at(-1) !== fileName) return null;
  return { root: parts[0], path };
}

export function collectWorkbookChoices(fileList) {
  const length = fileList?.length;
  if (!Number.isSafeInteger(length) || length < 0 || length > FOLDER_LIMITS.files)
    throw folderProblem('文件夹项太多或清单不完整。请改选文件较少的子文件夹。', 'limit');
  const results = [];
  const paths = new Set();
  let root;
  let ignored = 0;
  for (let i = 0; i < length; i += 1) {
    const file = fileList[i];
    if (!(file instanceof File)) throw folderProblem('目录清单中存在无法确认的文件。请重新选择。', 'invalid');
    const name = file.name;
    if (!/\.xlsx$/i.test(name)) continue;
    const validated = validateRelativePath(file.webkitRelativePath, name);
    if (!validated || (root !== undefined && validated.root !== root))
      throw folderProblem('相对路径无法核验。请改选路径清楚的文件夹。', 'scope');
    root = validated.root;
    const key = validated.path.normalize('NFC');
    if (paths.has(key)) throw folderProblem('有路径无法区分。请在系统中检查文件名后再试。', 'duplicate');
    paths.add(key);

    const modified = file.lastModified;
    const size = file.size;
    if (!Number.isSafeInteger(size) || size <= 0 || size > FOLDER_LIMITS.fileBytes
      || !Number.isSafeInteger(modified) || !Number.isFinite(new Date(modified).getTime())) {
      ignored += 1; continue;
    }
    if (results.length === FOLDER_LIMITS.workbooks)
      throw folderProblem('工作簿超过 400 份。请改选范围更小的文件夹。', 'limit');
    results.push(Object.freeze({ file, path: validated.path, name, modified }));
  }
  results.sort((a, b) => a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
  return Object.freeze({ rows: Object.freeze(results), ignored });
}

export function localYesterdayBounds(now = new Date()) {
  if (!(now instanceof Date) || !Number.isFinite(now.getTime())) throw new TypeError('invalid local clock');
  // Calendar setters honor DST and historical offset changes, unlike subtracting 86,400,000 ms.
  const end = new Date(now);
  end.setHours(0, 0, 0, 0);
  const start = new Date(now);
  start.setDate(start.getDate() - 1);
  start.setHours(0, 0, 0, 0);
  return [start.getTime(), end.getTime()];
}

export function filterWorkbookChoices(rows, query, yesterday, now = new Date()) {
  const text = String(query || '').slice(0, 120).trim().normalize('NFC').toLowerCase();
  const [start, end] = yesterday ? localYesterdayBounds(now) : [0, 0];
  return rows.filter(row => (!text || row.name.normalize('NFC').toLowerCase().includes(text))
    && (!yesterday || (row.modified >= start && row.modified < end)));
}

// Must be called synchronously by the app's event listener. A forged CustomEvent or a
// second listener cannot obtain a File. No File or path is in public CustomEvent.detail.
export function takeAuthorizedWorkbook(event) {
  if (typeof event !== 'object' || event === null) return null;
  const consume = authorization.get(event);
  if (!consume) return null;
  authorization.delete(event);
  return consume();
}

export function mountFolderWorkbooks(panel) {
  if (!panel) return null;
  const doc = panel.ownerDocument;
  const native = doc.defaultView;
  const ui = name => panel.querySelector(`[data-folder-${name}]`);
  const pick = ui('pick'), clear = ui('clear'), needle = ui('query'), yesterday = ui('yesterday'),
    list = ui('results'), accept = ui('accept'), summary = ui('status');
  if (![pick, clear, needle, yesterday, list, accept, summary].every(Boolean))
    throw new Error('Folder workbook panel is incomplete');
  const openPath = ['127.0.0.1', 'localhost', '[::1]'].includes(native.location.hostname);
  const supported = openPath && native.isSecureContext && native.top === native
    && ('webkitdirectory' in doc.createElement('input'));
  const dateFmt = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });
  const group = `skypilot-folder-reference-${++mounts}`;
  const listeners = new AbortController();
  const on = (target, name, action) => target.addEventListener(name, action, { signal: listeners.signal });
  let generation = 0;
  let chooser = null;
  let catalog = null;
  let selection = null;
  let grant = null;
  let closed = false;

  function releaseChooser() {
    if (!chooser) return;
    const stale = chooser;
    chooser = null;
    stale.input.value = '';
    stale.input.remove();
    stale.listeners.abort();
  }
  function invalidate(message) {
    generation += 1;
    releaseChooser();
    grant = null;
    catalog = null;
    selection = null;
    needle.value = '';
    yesterday.checked = false;
    needle.disabled = true;
    yesterday.disabled = true;
    list.replaceChildren();
    accept.disabled = true;
    clear.disabled = true;
    pick.disabled = !supported || closed;
    if (message) summary.textContent = message;
  }
  function label(tag, css, value) {
    const node = doc.createElement(tag);
    node.className = css;
    node.textContent = value;
    return node;
  }
  function render() {
    list.replaceChildren();
    selection = null;
    accept.disabled = true;
    if (!catalog) return;
    const authority = catalog;
    const matches = filterWorkbookChoices(authority.rows, needle.value, yesterday.checked);
    const frag = doc.createDocumentFragment();
    for (const row of matches) {
      const option = doc.createElement('label');
      option.className = 'folder-choice';
      const radio = doc.createElement('input');
      radio.type = 'radio';
      radio.name = group;
      const body = doc.createElement('span');
      body.className = 'folder-choice-body';
      body.append(label('span', 'folder-path', row.path), label('span', 'folder-modified', `修改于 ${dateFmt.format(row.modified)}`));
      option.append(radio, body);
      radio.addEventListener('change', event => {
        if (event.isTrusted && radio.checked && catalog === authority && radio.isConnected) {
          selection = { catalog: authority, row, radio };
          accept.disabled = false;
        }
      });
      frag.append(option);
    }
    list.append(frag);
    const count = matches.length === 0 ? '没有找到符合条件的 .xlsx。' : `找到 ${matches.length} 份 .xlsx。两份同名时，请核对完整相对路径。`;
    summary.textContent = count + (authority.ignored ? `另有 ${authority.ignored} 份为空、超过 16 MiB 或元数据无效，未列出。` : '');
  }

  on(pick, 'click', event => {
    if (!event.isTrusted || !supported || closed || chooser || !panel.open) return;
    invalidate('请在浏览器窗口里确认你要查找的文件夹。此步骤不会向本机服务发送文件。');
    const epoch = generation;
    const input = doc.createElement('input');
    input.type = 'file';
    input.webkitdirectory = true;
    input.setAttribute('webkitdirectory', '');
    input.hidden = true;
    input.tabIndex = -1;
    const local = new AbortController();
    chooser = { input, listeners: local };
    clear.disabled = false;
    pick.disabled = true;
    const fresh = () => !closed && panel.open && chooser?.input === input && epoch === generation;
    const options = { signal: local.signal };
    input.addEventListener('change', ev => {
      if (!ev.isTrusted || !fresh()) return;
      try {
        const candidate = collectWorkbookChoices(input.files);
        releaseChooser();
        if (candidate.rows.length === 0 && candidate.ignored === 0) {
          invalidate('没有找到可用的 .xlsx；无文件引用保留。');
          return;
        }
        catalog = candidate;
        pick.disabled = false;
        needle.disabled = false;
        yesterday.disabled = false;
        render();
      } catch (err) {
        invalidate(err?.code ? err.message : '无法安全读取所选文件夹的清单。请改用单文件选择。');
      }
    }, options);
    input.addEventListener('cancel', ev => {
      if (ev.isTrusted && fresh()) invalidate('已取消选择，没有保留文件夹或旧结果。');
    }, options);
    panel.append(input);
    try {
      if (typeof input.showPicker === 'function') input.showPicker();
      else input.click();
    } catch {
      invalidate('浏览器未打开文件夹选择器。可改用常规的单文件选择。');
    }
  });
  on(clear, 'click', event => {
    if (event.isTrusted) invalidate('已清空此文件夹及文件引用；未发送文件。');
  });
  on(needle, 'input', event => { if (event.isTrusted) render(); });
  on(yesterday, 'change', event => { if (event.isTrusted) render(); });
  on(accept, 'click', event => {
    if (!event.isTrusted || !panel.open || !selection || selection.catalog !== catalog
      || !selection.radio.isConnected || !selection.radio.checked) return;
    const { row } = selection;
    if (!filterWorkbookChoices([row], needle.value, yesterday.checked).length) {
      render(); return;
    }
    invalidate('已清空文件夹范围。');
    const epoch = generation;
    const selectedEvent = new native.CustomEvent(WORKBOOK_SELECTED);
    let received = false;
    grant = selectedEvent;
    authorization.set(selectedEvent, () => {
      if (grant !== selectedEvent || closed || generation !== epoch) return null;
      received = true; grant = null; return row.file;
    });
    try { doc.dispatchEvent(selectedEvent); }
    finally {
      authorization.delete(selectedEvent);
      if (grant === selectedEvent) grant = null;
      if (!closed && generation === epoch) summary.textContent = received
        ? '已交给本机工作簿入口，仅交付你选的这一份。'
        : '没有可用的工作簿入口。本模块没有发送任何文件。';
    }
  });
  on(doc, 'skypilot:stop', () => invalidate('已停止并清空文件夹及文件引用。'));
  on(native, 'pagehide', () => invalidate(''));
  on(panel, 'toggle', () => { if (!panel.open) invalidate('文件夹范围已关闭。'); });
  invalidate(supported ? '未选择文件夹。也可使用上面的单文件入口。'
    : '此浏览器或页面不支持本机文件夹选择。请使用上面的单文件入口。');
  return Object.freeze({ destroy() { closed = true; listeners.abort(); invalidate(''); } });
}
