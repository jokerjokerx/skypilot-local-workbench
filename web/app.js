const xlsxMime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const exportName = 'SkyPilot-库存结果.xlsx';
const number = new Intl.NumberFormat('zh-CN');
const baseStatus = '等待选择文件。';

export function loopback(host) {
  return ['127.0.0.1', 'localhost', '[::1]', '::1'].includes(host);
}

export function makeApi(session, fetcher = fetch) {
  if (!session || session === '__SKYPILOT_SESSION__') throw new Error('本机会话未准备好。');
  function post(path, body, signal, type, more = {}) {
    return fetcher(path, {
      method: 'POST', body, signal, mode: 'same-origin', credentials: 'omit', redirect: 'error', cache: 'no-store',
      headers: { 'Content-Type': type, 'X-SkyPilot-Session': session, ...more }
    });
  }
  async function json(response) {
    let data;
    try { data = await response.json(); }
    catch { throw new Error('本机服务未返回可用结果。'); }
    if (!response.ok || data?.ok !== true)
      throw new Error(typeof data?.error === 'string' && data.error ? data.error.slice(0, 260) : '本机操作失败。');
    return data;
  }
  function request(path, body, signal) {
    return post(path, JSON.stringify(body), signal, 'application/json').then(json);
  }
  return {
    import: async (file, signal) => json(await post('/api/workbook/import', file, signal, xlsxMime,
      { 'X-SkyPilot-Filename': encodeURIComponent(file.name) })),
    preview: (body, signal) => request('/api/workbook/preview', body, signal),
    export: async (body, signal) => {
      const response = await post('/api/workbook/export', JSON.stringify(body), signal, 'application/json');
      if (!response.ok) await json(response);
      if (!response.ok || response.headers.get('Content-Type')?.split(';')[0].trim() !== xlsxMime)
        throw new Error('没有收到可下载的 XLSX。');
      const blob = await response.blob();
      if (blob.size < 4) throw new Error('导出副本为空。');
      return blob;
    },
    clear: (signal) => request('/api/workbook/clear', {}, signal),
    revokeView: (body) => request('/api/workbook/revoke-view', body),
    stop: (signal) => request('/api/stop', {}, signal),
  };
}

function initial() {
  return {
    book: null, sheet: '', warehouse: '', suggestions: [], current: null, review: null,
    busy: '', stopFailed: false, error: false, status: baseStatus,
  };
}
function validate(ok) { if (!ok) throw new Error('本机服务返回的数据格式不完整。'); }
const isCount = n => Number.isSafeInteger(n) && n >= 0;
const isString = s => typeof s === 'string';
const isId = s => isString(s) && s.length > 0 && s.length < 500;
const isDecimal = q => isString(q) && /^[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(q);
function getBook(data) {
  validate(isId(data?.bookId) && isString(data?.filename) && Array.isArray(data?.sheets) &&
    data.sheets.every(isString));
  const choices = new Map(), catalogued = new Set();
  for (const name of data.sheets) {
    const found = Object.hasOwn(data.warehousesBySheet ?? {}, name);
    if (found) catalogued.add(name);
    const list = found ? data.warehousesBySheet[name] : [];
    validate(Array.isArray(list) && list.every(isString));
    choices.set(name, [...new Set(list.filter(Boolean))]);
  }
  return { id: data.bookId, file: data.filename, sheets: [...choices.keys()], choices, catalogued };
}
function getPreview(data) {
  const v = data?.view;
  validate(isId(data?.viewId) && v && isString(v.sheet) && isString(v.warehouse) &&
    isCount(v.rowCount) && isCount(v.unknownRows) && v.unknownRows <= v.rowCount &&
    isCount(v.hiddenRows) && Array.isArray(v.rows) && v.rows.length <= v.rowCount &&
    Array.isArray(v.units) && Array.isArray(v.warnings) && v.warnings.every(isString));
  for (const u of v.units) validate(isString(u.unit) && (isDecimal(u.knownTotal) || Number.isFinite(u.knownTotal)) &&
    isCount(u.knownRows) && isCount(u.unknownRows));
  for (const r of v.rows) validate(isCount(r.sourceRow) && isString(r.warehouse) && isString(r.product) &&
    isString(r.unit) && (r.quantity === null || isDecimal(r.quantity)) && isString(r.note));
  return { id: data.viewId, view: v, exportable: true };
}

export class WorkbookWorkflow {
  constructor(api, changed = () => {}) {
    this.api = api;
    this.changed = changed;
    this.state = initial();
    this.active = null;
  }

  patch(values) {
    this.state = { ...this.state, ...values };
    this.changed(this.state);
  }

  invalidate() {
    const active = this.active;
    this.active = null;
    active?.abort();
  }

  begin(values) {
    this.invalidate();
    const request = new AbortController();
    this.active = request;
    this.patch(values);
    return request;
  }

  finish(request, values) {
    if (this.active !== request || request.signal.aborted) return false;
    this.active = null;
    this.patch(values);
    return true;
  }

  fail(request, error, values = {}) {
    return this.finish(request, {
      busy: '', error: true, status: error instanceof Error ? error.message.slice(0, 260) : '本机操作失败。',
      ...values,
    });
  }

  get blocked() {
    return this.state.busy === 'stop' || this.state.stopFailed;
  }

  async import(file) {
    if (this.blocked || !file) return;
    this.invalidate();
    this.patch(initial());
    if (!/\.xlsx$/i.test(file.name) || !file.size || file.size > 16 * 1024 * 1024) {
      const request=this.begin({busy:'import', status:'正在作废旧工作簿范围…'});
      try {
        await this.api.clear(request.signal);
        this.finish(request, { busy:'', error:true, status:'请选择不大于 16 MiB 的非空 .xlsx；旧预览已作废。' });
      } catch {
        this.finish(request, { busy:'', error:true, stopFailed:true, status:'没能确认旧预览已清除。请点一次“停止并清空”。' });
      }
      return;
    }
    const request = this.begin({ busy: 'import', status: '正在本机读取工作表列表…' });
    try {
      const book = getBook(await this.api.import(file, request.signal));
      this.finish(request, { book, busy: '', status: book.sheets.length ? '已读取工作簿。请选择工作表。' : '没有可预览的工作表。' });
    } catch (error) { this.fail(request, error); }
  }

  discardPreview() {
    const {book,current}=this.state;
    if (book && current?.exportable && this.api.revokeView)
      void this.api.revokeView({bookId:book.id,viewId:current.id}).catch(()=>{});
  }

  resetFromPeer(message) {
    this.invalidate();
    this.patch({...initial(),status:message});
  }

  selectSheet(sheet) {
    const { book } = this.state;
    if (this.blocked || !book || (sheet && !book.sheets.includes(sheet))) return;
    this.discardPreview();
    this.invalidate();
    this.patch({ sheet, warehouse: '', suggestions: book.choices.get(sheet) ?? [], current: null, review: null,
      busy: '', error: false, status: sheet ? '可筛选仓库，或留空预览全部。' : '请选择工作表。' });
  }

  selectWarehouse(warehouse) {
    const { book, sheet } = this.state;
    if (this.blocked || !book || !sheet || !isString(warehouse)) return;
    this.discardPreview();
    this.invalidate();
    this.patch({ warehouse, current: null, review: null, busy: '', error: false, status: '仓库条件已更新，请重新预览。' });
  }

  async preview() {
    const { book, sheet, warehouse, suggestions, busy } = this.state;
    if (this.blocked || !book || !sheet || busy) return;
    if (warehouse.length && !warehouse.trim()) {
      this.discardPreview();
      this.patch({current:null,review:null,error:true,status:'仓库筛选不能全是空白。清空才会预览全部。'});
      return;
    }
    const request = this.begin({ current: null, review: null, busy: 'preview' , error: false, status: '正在核对所选范围…' });
    try {
      const result = getPreview(await this.api.preview({ bookId: book.id, worksheet: sheet, warehouse }, request.signal));
      validate(result.view.sheet === sheet && result.view.warehouse === warehouse);
      const names = result.view.warehouses ?? result.view.rows.map(row => row.warehouse);
      validate(Array.isArray(names) && names.every(isString));
      const merged = [...new Set([...suggestions, ...names.filter(Boolean)])];
      return this.finish(request, { current: result, busy: '', suggestions: merged, status:
        result.view.rowCount ? '预览已就绪。请核对数量，再决定是否下载。' : '所选范围没有匹配行。' }) ? result : null;
    } catch (error) {
      this.fail(request, error);
      return null;
    }
  }

  review() {
    const { book, current, busy } = this.state;
    if (this.blocked || !book || !current?.exportable || current.view.rowCount === 0 || busy) return;
    this.patch({ review: { book, current, error: '', sending: false } });
  }

  closeReview() {
    const { review } = this.state;
    if (!review) return;
    if (review.sending) this.invalidate();
    this.patch({ review: null, busy: '', status: review.sending || review.error
      ? '已退出导出；再次下载需要重新预览。' : '已退出导出检查，未下载。' });
  }

  async download(receive) {
    const { review, current, book, busy } = this.state;
    if (this.blocked || !review || !current?.exportable || review.current !== current || review.book !== book || review.sending || busy)
      return false;
    const request = this.begin({ busy: 'export', current: { ...current, exportable: false },
      review: { ...review, sending: true, error: '' } });
    try {
      const blob = await this.api.export({ bookId: book.id, viewId: current.id }, request.signal);
      if (this.active !== request || request.signal.aborted) return false;
      // Deliver between the epoch check and repaint without waiting on any additional task.
      receive(blob, exportName);
      return this.finish(request, { review: null, busy: '', error: false, status: '已交给浏览器下载副本。原工作簿未回写。' });
    } catch (error) {
      const message = error instanceof Error ? error.message.slice(0, 260) : '本机导出失败。';
      this.fail(request, error, { review: { ...review, sending: false, error: message + ' 再次下载请重新预览。' } });
      return false;
    }
  }

  async stop() {
    if (this.state.busy === 'stop') return;
    const request = this.begin({ ...initial(), busy: 'stop', status: '页面已清空，正在停止本机任务…' });
    try {
      await this.api.stop(request.signal);
      this.finish(request, { busy: '', status: '已停止未交付的任务并清空。浏览器已接收的下载不能撤回。' });
    } catch {
      this.finish(request, { busy: '', stopFailed: true, error: true,
        status: '页面已清空，但未确认本机任务停止。请再点一次“停止并清空”。' });
    }
  }
}

// A closed local phrase router. The input string is never transmitted to the workbook API.
const taskReply = (kind, message) => ({ kind, message });
const optionalQuotes = /「([^」]{1,180})」|“([^”]{1,180})”|"([^"]{1,180})"/u;
const stockTail = /(?:\s*(?:的)?(?:(?:还有|有)(?:什么|多少)(?:库存|货)?|还剩多少(?:库存|货)?|(?:现有|剩余)?库存(?:还有多少|怎么样)?|现有货品|库存情况))$/u;

function cleanTask(value) {
  if (typeof value !== 'string' || value.length > 180 || /[\p{Cc}\p{Cf}]/u.test(value)) return '';
  return value.trim()
    .replace(/^(?:(?:你能不能|能不能|可以|麻烦|请问|请|帮我|给我|我想|我要)[\s，,：:]*){1,5}/u, '')
    .replace(/(?:[呀啊呢吧]?[？?！!。．.，,；;…]+|[呀啊呢吧])\s*$/u, '')
    .trim();
}

function quotedPrefix(text, marker, bare = false) {
  const prefix = text.startsWith(marker) ? marker.length : bare ? 0 : -1;
  if (prefix < 0) return null;
  const value = text.slice(prefix).trimStart();
  const hit = optionalQuotes.exec(value);
  if (!hit || hit.index !== 0) return null;
  return { name: hit[1] ?? hit[2] ?? hit[3], rest: value.slice(hit[0].length).trimStart() };
}

function onlySafeName(value) {
  return value === value.trim() && !!value && value.length <= 180 &&
    !/[\p{Cc}\p{Cf}\/\\<>:"「」“”]/u.test(value);
}

function exactWarehouse(scope, names, hasCatalogue, current) {
  const warehouse = scope.trim();
  const nameOnly = warehouse.replace(stockTail, '').trim();
  const full = quotedPrefix(warehouse, '仓库', true);
  if (full) {
    if (full.rest && full.rest.replace(stockTail, '').trim()) return { ambiguous: true };
    if (!onlySafeName(full.name) || (hasCatalogue && !names.includes(full.name))) return { unknown: true };
    return { value: full.name };
  }
  if (/^(?:全部|所有|全量)(?:的)?(?:仓库|仓)$/u.test(warehouse) ||
      /^(?:全部|所有|全量)(?:的)?(?:仓库|仓)$/u.test(nameOnly))
    return { value: '' };

  if (!warehouse || /^(?:当前|所选|这个|本)(?:仓库|仓|库存)$/u.test(warehouse)) {
    if (current && names.includes(current.value)) return { value: current.value };
    if (current?.verifiedAll) return { value: '' };
    return { unknown: true };
  }

  // A conjunction may also be part of a real warehouse name; explicit quoting disambiguates it.
  if (/(?:以及|或者|和|与|及|、|，|,|\/)/u.test(warehouse)) return { ambiguous: true };
  const forms = new Set();
  for (const part of [warehouse, nameOnly]) {
    if (part) {
      forms.add(part);
      forms.add(part.replace(/^仓库\s*/u, ''));
      forms.add(part.replace(/\s*(?:仓库|仓)$/u, ''));
    }
  }
  const matches = names.filter(name => forms.has(name));
  if (matches.length > 1) return { ambiguous: true };
  return matches.length === 1 ? { value: matches[0] } : { unknown: true };
}

export function routeLocalTask(raw, state) {
  const text = cleanTask(raw);
  if (!text) return taskReply('unsupported', '请输入一条简短的库存任务。');
  const outsideQuotes = text.replace(new RegExp(optionalQuotes.source, 'gu'), '');
  if (/不要|不用|不必|别(?:帮|给|去|再|另|导|下|看|预|查|搜|找|核|打)|先别|请勿|暂不|无需|禁止|不需要|不想|^不/u.test(outsideQuotes))
    return taskReply('negated', '没有执行任务。如果要开始，请单独写一条明确指令。');
  if (/跳过确认|覆盖|删除|上传|群发|邮件|微信|发给|发送|截图|截屏|录屏|登录|写回|执行命令|https?:\/\/|\.\.[\/\\]/iu.test(outsideQuotes))
    return taskReply('unsupported', '这里只能预览库存、准备另存副本，或引导选择库存文件。');

  const finder = /^(?:查找|找找|找一下|找|搜索)(昨天|昨日|今天|今日)(?:修改)?(?:的)?(?:库存表|库存工作簿|库存文件)$/u.exec(text);
  if (finder) return { kind: 'findRecentWorkbook', period: /昨/u.test(finder[1]) ? 'yesterday' : 'today' };

  const body = text.replace(/^(?:把|将)\s*/u, '');
  const save = /^(.*?)(?:另存(?:为)?(?:一份)?(?:副本)?|保存一份(?:副本)?|导出一份(?:副本)?|另存一下|导出)$/u.exec(body)
    ?? /^(?:准备另存|另存(?:一份)?|导出(?:一份)?(?:副本)?)\s*(.+)$/u.exec(body);
  const look = /^(?:重新预览|重新看一下|预览(?:一下)?|查看(?:一下)?|看看|看一下|看下|看一看|查一下|查一查|核对(?:一下)?|检查(?:一下)?)\s*(.*)$/u.exec(body);
  if (save && look)
    return taskReply('clarify', '请只写一个任务：预览库存，或准备另存副本。');
  if (!save && !look)
    return taskReply('unsupported', '未识别为库存任务。可以试试「看看深圳仓」或「重新预览全部仓库」。');

  const book = state?.book;
  if (!book) return taskReply('clarify', '请先选择一份本机 .xlsx 工作簿。');
  let scope = (save ?? look)[1].trim().replace(/^(?:当前工作簿|当前工作表|当前表|这个表|这张表|本表)(?:的)?\s*/u, '');
  const namedSheet = quotedPrefix(scope, '工作表');
  if (namedSheet) scope = namedSheet.rest.replace(/^(?:的|[，,:：])\s*/u, '');
  const sheet = namedSheet?.name ?? (book.sheets.includes(state.sheet) ? state.sheet : book.sheets.length === 1 ? book.sheets[0] : null);
  if (!sheet || !book.sheets.includes(sheet))
    return taskReply('clarify', '请先选择一张工作表，或写出工作表「完整名称」。');
  const names = book.choices.get(sheet) ?? [];
  const explicitCurrent = state.sheet === sheet ? { value: state.warehouse, verifiedAll:
    state.current?.view.sheet === sheet && state.current.view.warehouse === '' && state.warehouse === '' } : null;
  const taken = exactWarehouse(scope, names, book.catalogued?.has(sheet) ?? names.length > 0, explicitCurrent);
  if (taken.ambiguous)
    return taskReply('clarify', '仓库范围不唯一。请写一个仓库「全名」，或明确说「全部仓库」。');
  if (taken.unknown)
    return taskReply('clarify', '请从左侧选择一个确切仓库、写仓库「全名」，或明确说「全部仓库」。');
  return { kind: save ? 'review' : 'preview', sheet, warehouse: taken.value };
}

export async function runLocalTask(workflow, raw, { isCurrent = () => true, openFinder = null, beforePreview = null } = {}) {
  if (!isCurrent()) return taskReply('stale', '');
  if (workflow.blocked || workflow.state.busy || workflow.state.review)
    return taskReply('clarify', '当前任务仍在处理，请稍后再提交一句。');
  const action = routeLocalTask(raw, workflow.state);
  if (action.kind === 'findRecentWorkbook') {
    const day = action.period === 'yesterday' ? '昨天' : '今天';
    if (openFinder?.(action.period))
      return taskReply('finder', '请在文件查找区手动选择' + day + '的库存表。仅打开了面板，未读取任何目录。');
    return taskReply('finder', '尚无已接入的目录查找。请手动选择' + day + '的库存表。');
  }
  if (action.kind !== 'preview' && action.kind !== 'review') return action;
  const book = workflow.state.book;
  const scopeMatches = current => current?.view.sheet === action.sheet && current.view.warehouse === action.warehouse;
  let result = workflow.state.current;
  if (action.kind !== 'review' || !result?.exportable || !scopeMatches(result)) {
    if (workflow.state.sheet !== action.sheet) workflow.selectSheet(action.sheet);
    if (workflow.state.warehouse !== action.warehouse) workflow.selectWarehouse(action.warehouse);
    beforePreview?.();
    const pending = workflow.preview();
    result = await pending;
  }
  if (!isCurrent() || workflow.state.book !== book || workflow.state.current !== result ||
      workflow.state.sheet !== action.sheet || workflow.state.warehouse !== action.warehouse)
    return taskReply('stale', '');
  if (!result || !scopeMatches(result))
    return taskReply('clarify', '未获得匹配的库存预览，请查看工作台提示。');
  if (action.kind === 'preview') return taskReply('previewed', '已核对所选范围；没有生成或下载副本。');
  if (!result.exportable || !result.view.rowCount)
    return taskReply('clarify', '当前没有可另存的已核对库存行。');
  workflow.review();
  return workflow.state.review?.current === result
    ? taskReply('reviewing', '已打开范围检查；只有单独点击确认才会下载。')
    : taskReply('stale', '');
}

function mount() {
  const $ = id => document.getElementById(id);
  const file = $('workbook'), sheet = $('sheet'), warehouse = $('warehouse'), dialog = $('review');
  const taskText = $('task-text'), taskSubmit = $('task-submit');
  let taskEpoch = 0;
  const session = document.querySelector('meta[name="skypilot-session"]')?.content;
  let lastBook, lastSuggestion, lastPreview, lastReview, objectUrl;
  const status = $('status');
  const write = (id, value) => { $(id).textContent = value; };
  const el = (tag, value, klass) => {
    const node = document.createElement(tag);
    if (value != null) node.textContent = value;
    if (klass) node.className = klass;
    return node;
  };
  const scope = $('local-scope');

  function revokeUrl() {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = null;
  }
  let downloadReceiptEpoch=0;
  const invalidateDownloadReceipt=()=>{++downloadReceiptEpoch;};
  document.addEventListener('skypilot:stop',invalidateDownloadReceipt);
  document.defaultView?.addEventListener('pagehide',invalidateDownloadReceipt);
  const receiptModule=$('local-receipts') ? import('./local-receipts.mjs').catch(()=>null) : null;
  function recordDownload(){
    const epoch=downloadReceiptEpoch;
    void receiptModule?.then(m=>{
      if(epoch===downloadReceiptEpoch)m?.recordReceipt('browser.exportDelivered');
    });
  }
  function deliver(blob, name) {
    revokeUrl();
    objectUrl = URL.createObjectURL(blob);
    const href = objectUrl;
    const a = el('a');
    a.href = href;
    a.download = name;
    document.body.append(a);
    try { a.click(); recordDownload(); }
    finally { a.remove(); }
    setTimeout(() => {
      if (objectUrl === href) revokeUrl();
    }, 1500);
  }
  function clearDisplayed() {
    write('preview-scope', '');
    for (const id of ['row-count', 'unknown-count', 'unit-count', 'row-window']) write(id, '');
    for (const id of ['rows', 'units', 'warning-items']) $(id).replaceChildren();
    $('unit-section').hidden = true;
    $('warnings').hidden = true;
  }
  function renderPreview(current) {
    // Redact stale values from the DOM too. Hiding rows alone is not clearance.
    clearDisplayed();
    if (!current) return;
    const { view } = current;
    write('preview-scope', view.sheet + '  /  ' + (view.warehouse || '全部仓库') +
      (view.hiddenRows ? ' · 含 ' + number.format(view.hiddenRows) + ' 行隐藏源行' : ''));
    write('row-count', number.format(view.rowCount));
    write('unknown-count', number.format(view.unknownRows));
    write('unit-count', number.format(view.units.length));
    $('unit-section').hidden = !view.units.length;
    $('units').replaceChildren(...view.units.map(u =>
      el('li', (u.unit || '未填写单位') + '：' + (u.knownRows ? String(u.knownTotal) : '无可合计量') +
        (u.unknownRows ? ' · ' + number.format(u.unknownRows) + ' 行待核对' : ''))));
    $('warnings').hidden = !view.warnings.length;
    $('warning-items').replaceChildren(...view.warnings.map(w => el('li', w)));
    write('row-window', view.rows.length === view.rowCount ? '共 ' + number.format(view.rowCount) + ' 行'
      : '显示 ' + number.format(view.rows.length) + ' / ' + number.format(view.rowCount) + ' 行');
    for (const row of view.rows) {
      const tr = el('tr');
      for (const [value, klass] of [
        [number.format(row.sourceRow)], [row.warehouse], [row.product], [row.unit],
        [row.quantity ?? '待核对', row.quantity === null ? 'quantity unknown' : 'quantity'], [row.note]
      ]) tr.append(el('td', value, klass));
      $('rows').append(tr);
    }
    if (!view.rows.length) {
      const tr = el('tr'), td = el('td', '此范围暂无可显示行。');
      td.colSpan = 6;
      tr.append(td);
      $('rows').append(tr);
    }
  }
  function renderReview(review) {
    $('review-summary').replaceChildren();
    write('review-status', '');
    if (!review) {
      if (dialog.open) dialog.close();
      return;
    }
    const { view } = review.current;
    for (const [key, value] of [
      ['来源', review.book.file], ['工作表', view.sheet], ['仓库', view.warehouse || '全部仓库'],
      ['匹配行', number.format(view.rowCount)], ['数量待核对', number.format(view.unknownRows) + ' 行'],
      ['其中隐藏源行', number.format(view.hiddenRows) + ' 行'], ['下载文件', exportName],
    ]) $('review-summary').append(el('dt', key), el('dd', value));
    if (!dialog.open) dialog.showModal();
    $('confirm-export').disabled = review.sending || !!review.error;
    write('review-status', review.error || (review.sending ? '正在生成本机副本…' : ''));
  }
  function render(s) {
    const blocked = s.busy === 'stop' || s.stopFailed;
    if (s.busy === 'stop') {
      file.value = '';
      revokeUrl();
      ++taskEpoch;
      if (taskText) taskText.value = '';
      if ($('task-status')) write('task-status', '');
    }
    if (taskText) taskText.disabled = blocked;
    if (taskSubmit) taskSubmit.disabled = blocked || !!s.busy;
    file.disabled = blocked;
    sheet.disabled = blocked || !s.book?.sheets.length;
    if (s.book !== lastBook) {
      const label = s.book ? '选择工作表' : '先选择工作簿';
      sheet.replaceChildren(new Option(label, ''), ...(s.book?.sheets ?? []).map(n => new Option(n, n)));
      lastBook = s.book;
    }
    if (sheet.value !== s.sheet) sheet.value = s.sheet;
    warehouse.disabled = blocked || !s.sheet;
    if (warehouse.value !== s.warehouse) warehouse.value = s.warehouse;
    if (lastSuggestion !== s.suggestions) {
      $('warehouse-options').replaceChildren(...s.suggestions.map(n => new Option(n, n)));
      lastSuggestion = s.suggestions;
    }
    $('run-preview').disabled = blocked || !s.sheet || !!s.busy;
    $('open-review').disabled = blocked || !s.current?.exportable || !s.current?.view.rowCount || !!s.busy;
    $('stop').disabled = s.busy === 'stop';
    $('result').setAttribute('aria-busy', String(s.busy === 'import' || s.busy === 'preview'));
    $('empty').hidden = !!s.current;
    $('preview').hidden = !s.current;
    write('empty-title', s.busy === 'preview' ? '正在核对库存…' : '还没有预览');
    if (lastPreview !== s.current) { renderPreview(s.current); lastPreview = s.current; }
    if (lastReview !== s.review) { renderReview(s.review); lastReview = s.review; }
    if (status.textContent !== s.status) status.textContent = s.status;
    status.parentElement.dataset.kind = s.error ? 'error' : 'info';
  }

  let workflow;
  try {
    if (!loopback(location.hostname) || !['http:', 'https:'].includes(location.protocol))
      throw new Error('请从本机启动器打开工作台，不接受远程地址。');
    workflow = new WorkbookWorkflow(makeApi(session), render);
  } catch (error) {
    file.disabled = true;
    $('stop').disabled = true;
    status.textContent = error.message;
    status.parentElement.dataset.kind = 'error';
    return;
  }
  render(workflow.state);
  if ($('stock-compare')) void import('./stock-compare.mjs').then(({mountStockCompare})=>{
    mountStockCompare($('stock-compare'),session);
  }).catch(()=>{ const status=$('stock-compare').querySelector('[data-compare-status]');
    if(status)status.textContent='本机对比模块未就绪。';
  });
  function forgetTaskReply() {
    ++taskEpoch;
    if ($('task-status')) write('task-status', '');
  }
  taskText?.addEventListener('input', forgetTaskReply);
  $('task-form')?.addEventListener('submit', async e => {
    e.preventDefault();
    const stamp = ++taskEpoch;
    const current = () => stamp === taskEpoch;
    try {
      const answer = await runLocalTask(workflow, taskText.value, {
        isCurrent: current,
        beforePreview:()=>notifyPeer('scope'),
        // Navigation only. The dedicated folder panel owns the user's subsequent folder click.
        openFinder: () => {
          const panel = $('folder-workbooks');
          if (panel?.tagName !== 'DETAILS' || panel.hidden) return false;
          panel.open = true;
          panel.querySelector(':scope > summary')?.focus();
          return true;
        },
      });
      if (current() && answer.kind !== 'stale') write('task-status', answer.message);
    } catch {
      if (current()) write('task-status', '未完成此任务。你仍可使用手动预览。');
    }
  });
  let peers=null;
  try { if (typeof BroadcastChannel!=='undefined') peers=new BroadcastChannel('skypilot-workbook-scope'); } catch {}
  function notifyPeer(kind){ try{peers?.postMessage(kind);}catch{} }
  if(peers)peers.onmessage=({data})=>{
    if(data!=='scope'&&data!=='all-stop')return;
    forgetTaskReply();revokeUrl();file.value='';
    workflow.resetFromPeer(data==='all-stop'?'另一标签请求停止，页面已清空。':'另一标签变更了共享工作簿范围，请重新选择。');
    if(data==='all-stop'){if(taskText)taskText.value='';document.dispatchEvent(new Event('skypilot:stop'));}
  };
  function importChosen(chosen){
    if (!chosen||workflow.blocked)return;
    forgetTaskReply();
    notifyPeer('scope');
    void workflow.import(chosen);
  }
  $('workbook-form').addEventListener('submit', e => {
    e.preventDefault();
    forgetTaskReply();
    if (!workflow.blocked&&workflow.state.sheet&&!workflow.state.busy)notifyPeer('scope');
    void workflow.preview();
  });
  file.addEventListener('change', () => importChosen(file.files?.[0]));
  if ($('folder-workbooks')) void import('/folder-workbooks.mjs').then(({mountFolderWorkbooks,takeAuthorizedWorkbook,WORKBOOK_SELECTED})=>{
    mountFolderWorkbooks($('folder-workbooks'));
    document.addEventListener(WORKBOOK_SELECTED,event=>{
      const picked=takeAuthorizedWorkbook(event);
      if(!picked||workflow.blocked)return;
      file.value='';
      importChosen(picked);
    });
  }).catch(()=>{ $('folder-workbooks').hidden=true; });
  sheet.addEventListener('change', () => {forgetTaskReply();workflow.selectSheet(sheet.value);});
  warehouse.addEventListener('input', () => {forgetTaskReply();workflow.selectWarehouse(warehouse.value);});
  function globalStop() {
    forgetTaskReply();
    notifyPeer('all-stop');
    document.dispatchEvent(new Event('skypilot:stop'));
    void workflow.stop();
  }
  let composingField = null;
  const stopButton = $('stop');
  // Committing a composition on pointerdown can scroll a long form between down and up
  // and send the click to an unrelated node. Keep native click (including drag-away cancel)
  // as the sole activation; finish the IME first only once the user actually clicks Stop.
  stopButton.addEventListener('mousedown', e => {
    if (e.button === 0 && composingField && composingField === document.activeElement) e.preventDefault();
  });
  stopButton.addEventListener('click', () => {
    stopButton.focus({preventScroll:true});
    globalStop();
  });
  $('open-review').addEventListener('click', () => workflow.review());
  $('close-review').addEventListener('click', () => { forgetTaskReply(); workflow.closeReview(); });
  $('stop-review').addEventListener('click', globalStop);
  $('confirm-export').addEventListener('click', () => { if(workflow.state.review)notifyPeer('scope');void workflow.download(deliver); });
  // Escape belongs to the input method while a composition is active. Clearing here
  // would erase every open tab's draft, not just the current candidate.
  document.addEventListener('compositionstart', e => { composingField = e.target; }, true);
  const endComposition = e => { if (composingField === e.target) composingField = null; };
  document.addEventListener('compositionend', endComposition, true);
  document.addEventListener('focusout', endComposition, true);
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || e.repeat || e.defaultPrevented || e.isComposing ||
        e.keyCode === 229 || (composingField && composingField === e.target)) return;
    e.preventDefault();
    globalStop();
  }, true);
  dialog.addEventListener('cancel', e => { e.preventDefault(); globalStop(); });
  document.querySelector('a[href="#local-scope"]').addEventListener('click', () => { scope.open = true; });
  window.addEventListener('pagehide', e => { workflow.invalidate(); revokeUrl(); if(!e.persisted)peers?.close(); });
  window.addEventListener('pageshow', e => { if(e.persisted){file.value='';if(taskText)taskText.value='';forgetTaskReply();workflow.resetFromPeer('已返回工作台，请重新选择文件。');} });
}
if (typeof document !== 'undefined') mount();
