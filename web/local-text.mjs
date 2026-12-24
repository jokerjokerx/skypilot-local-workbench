import { recordReceipt } from './local-receipts.mjs';

export const INPUT_LIMIT = 50_000;
export const DELIMITED_EDIT_NOTE = '文本工具按原文行去重，不是按表格记录去重；若引号内有换行，删掉整行可能破坏 CSV / TSV 结构。';

// A synchronous, same-document handoff from the explicit file preview click.
// This module receives only text, and never a path, File, or persistent token.
const handoffReceivers = new WeakMap();
export function handoffLocalText(host, text, slot = 'a', fromDelimitedFile = false) {
  if (slot !== 'a' && slot !== 'b') return { ok: false, message: '未识别的文本栏；没有发送。' };
  const receive = host && handoffReceivers.get(host);
  if (!receive) return { ok: false, message: '文本工具不可用；没有发送。' };
  return receive(text, slot, fromDelimitedFile === true);
}

function lines(raw) {
  if (typeof raw !== 'string' || raw.length > INPUT_LIMIT) {
    throw new RangeError('每栏最多 50,000 个 UTF-16 单元；没有截断或处理。');
  }
  const normal = raw.replace(/\r\n?/g, '\n');
  if (!normal) return [];
  // A final terminator closes a line; it doesn't add an extra blank line.
  return (normal.endsWith('\n') ? normal.slice(0, -1) : normal).split('\n');
}

function joinLines(rows) {
  // Retain a final blank record instead of turning it into a line terminator.
  return rows.join('\n') + (rows.length && rows.at(-1) === '' ? '\n' : '');
}

const firstOfEach = rows => [...new Set(rows)];

function population(rows) {
  const counts = new Map();
  for (const row of rows) counts.set(row, (counts.get(row) ?? 0) + 1);
  return counts;
}

const RESULT_LIMIT = 250_000;
const DIFF_CELLS = 1_000_000;
const MAX_JSON_DEPTH = 64;
const tooLong = () => new RangeError('结果将超过 250,000 个 UTF-16 单元；请缩小输入，没有输出部分结果。');
function builder() {
  const chunks = [];
  let size = 0;
  return {
    add(s) {
      if (size + s.length > RESULT_LIMIT) {
        throw tooLong();
      }
      size += s.length;
      chunks.push(s);
    },
    text: () => chunks.join('')
  };
}

// Validate JSON syntax with the built-in parser, but never serialize its object:
// that would reorder numeric keys, change number precision and drop duplicate keys.
function formatJson(raw) {
  try { JSON.parse(raw); }
  catch { throw new RangeError('不是有效 JSON；没有修改原文。请检查引号、逗号及括号。'); }
  const tokens = /"(?:\\[\s\S]|[^"\\])*"|[{}\[\],:]|[^\s{}\[\],:"]+/g;
  const out = builder();
  let depth = 0, prev = '';
  const indent = () => out.add('\n' + '  '.repeat(depth));
  const opens = token => token === '[' || token === '{';
  const closes = token => token === ']' || token === '}';
  for (const [token] of raw.matchAll(tokens)) {
    if (closes(token)) {
      depth--;
      if (!opens(prev)) indent();
    } else if (opens(prev) || prev === ',') indent();
    out.add(token === ':' ? ': ' : token);
    if (opens(token) && ++depth > MAX_JSON_DEPTH) {
      throw new RangeError('JSON 嵌套超过 64 层；没有处理或截断。');
    }
    prev = token;
  }
  return { text:out.text(), status:'JSON 已排版，仅调整值以外的空白。' };
}

// Quote invisible formatting controls explicitly in line reports; the input
// text never changes. In particular a bidi control cannot rearrange row labels.
function quoteLine(row) {
  return JSON.stringify(row).replace(/[\u007f-\u009f\u00ad\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g,
    c => '\\u' + c.charCodeAt(0).toString(16).padStart(4,'0'));
}

function orderedDiff(a, rows, rawB) {
  const rhs = lines(rawB);
  // Remove already matched ends before budgeting the matrix. Intern on equality,
  // so the bounded LCS does not repeatedly compare potentially long strings.
  let head = 0, ae = rows.length, be = rhs.length;
  while (head < ae && head < be && rows[head] === rhs[head]) head++;
  while (ae > head && be > head && rows[ae-1] === rhs[be-1]) { ae--; be--; }
  const n = ae - head, m = be - head, dict = new Map();
  const L = rows.slice(head,ae).map(s => {
    if (!dict.has(s)) dict.set(s,dict.size + 1);
    return dict.get(s);
  });
  const R = rhs.slice(head,be).map(s => dict.get(s) ?? 0);
  const overlap = R.some(id => id !== 0);
  let dp;
  const width = m + 1;
  if (overlap) {
    if ((n + 1) * width > DIFF_CELLS) {
      throw new RangeError('本次顺序比较超出计算上限；请分段对照，或改用忽略顺序的行数比较。未生成部分或近似差异。');
    }
    dp = new Uint16Array((n + 1) * width);
    for (let i=n-1; i>=0; i--) {
      const row=i*width, down=row+width;
      for (let j=m-1;j>=0;j--) dp[row+j]=L[i]===R[j] ? dp[down+j+1]+1 : Math.max(dp[down+j],dp[row+j+1]);
    }
  }
  const out = builder();
  let i = 0, j = 0, minus = 0, plus = 0;
  while (i < n || j < m) {
    if (i<n && j<m && L[i]===R[j]) { i++;j++;continue; }
    if (i<n && (j===m || !dp || dp[(i+1)*width+j]>=dp[i*width+j+1])) {
      const at=head+i++;
      out.add('\n− A'+(at+1)+' '+quoteLine(rows[at])); minus++;
    } else {
      const at=head+j++;
      out.add('\n+ B'+(at+1)+' '+quoteLine(rhs[at])); plus++;
    }
  }
  const endA=/[\r\n]$/.test(a), endB=/[\r\n]$/.test(rawB);
  const eol = endA!==endB ? '末尾换行：A '+(endA?'有':'无')+'，B '+(endB?'有':'无')+'。' : '';
  const status = minus || plus || eol
    ? '按顺序比较：B 较 A 新增 '+plus+' 行、减少 '+minus+' 行。'+eol
    : '两份文本的行顺序、内容和末尾换行一致（已统一换行符）。';
  // Include even the summary in the output limit.
  const body = out.text();
  if (status.length + body.length > RESULT_LIMIT) throw tooLong();
  return {text:status+body, status};
}

export function processLocalText(mode, a, b = '') {
  const rows = lines(a);
  if (mode === 'jsonformat') return formatJson(a);
  if (mode === 'ordered') return orderedDiff(a, rows, b);
  if (mode === 'unique') {
    const kept = firstOfEach(rows);
    const joined = joinLines(kept);
    const text = /[\r\n]$/.test(a) && !joined.endsWith('\n') ? joined + '\n' : joined;
    return { text, status: '输入 ' + rows.length + ' 行；移除 ' + (rows.length - kept.length) + ' 个重复行。' };
  }
  if (mode === 'tidy' || mode === 'tidyunique') {
    const kept = rows.map(row => row.trim()).filter(Boolean);
    if (mode === 'tidyunique') {
      const distinct = firstOfEach(kept);
      return { text: joinLines(distinct), status: '输入 ' + rows.length + ' 行；清理后 ' + kept.length + ' 行；去重后 ' + distinct.length + ' 行。' };
    }
    return { text: joinLines(kept), status: '输入 ' + rows.length + ' 行；保留 ' + kept.length + ' 行。' };
  }
  if (mode === 'count') {
    let points = 0;
    for (const _point of a) points++;
    const blank = rows.filter(row => !row.trim()).length;
    return { text: 'Unicode 码点（含换行）：' + points + '\n逻辑行数：' + rows.length + '\n空白行数：' + blank, status: '统计完成。' };
  }
  if (mode !== 'compare') throw new TypeError('未识别的文本处理方式。');

  const before = population(rows);
  const after = population(lines(b));
  const removed = [];
  const added = [];
  let removedCount = 0;
  let addedCount = 0;
  for (const [row, count] of before) {
    const missing = count - (after.get(row) ?? 0);
    if (missing > 0) {
      removedCount += missing;
      removed.push('−' + missing + ' × ' + quoteLine(row));
    }
  }
  for (const [row, count] of after) {
    const extra = count - (before.get(row) ?? 0);
    if (extra > 0) {
      addedCount += extra;
      added.push('+' + extra + ' × ' + quoteLine(row));
    }
  }
  const status = 'B 较 A 新增 ' + addedCount + ' 行、减少 ' + removedCount + ' 行（忽略重排）。';
  return { text: [status, ...removed, ...added].join('\n'), status };
}

const RULES = Object.freeze({
  unique: '区分大小写和空格，保留每种行第一次出现的位置；保留原有末尾换行，换行统一为 LF。',
  tidyunique: '先去掉行首尾空白和空行，再按完全相同的整行去重，保留首次出现的顺序。区分大小写，保留行内空白；不合并近义句。换行统一为 LF。',
  tidy: '去掉每行首尾空白和空白行，保留行内空白及原顺序；换行统一为 LF。',
  count: '统计编辑框内的 Unicode 码点（组合字符可占多个码点），换行计作一个 LF；不是原文件的字节数。末尾一个换行不额外计一行。',
  jsonformat: '两格缩进；保留字段顺序、重复键、数字原写法及字符串转义。不执行内容；最多 64 层。',
  ordered: '显示最少的整行新增/删除（含行号），重排表示为删除和新增。统一换行符，同时单独比较是否有末尾换行；不忽略大小写或空格。',
  compare: '按完整内容和出现次数比较，忽略顺序；区分大小写和空格。空白及转义字符用引号表示。'
});

// The source panel never contacts a provider. The receiver accepts the
// cancelable event by calling preventDefault() after staging text locally.
function mountAiDraftHandoff(host, source, status) {
  const doc = host.ownerDocument;
  if (!doc.getElementById?.('ai-assistant')) return;
  const button = doc.createElement('button');
  button.type = 'button';
  button.id = 'local-text-ai-draft';
  button.className = 'button button-secondary';
  button.textContent = '送入 AI 草稿（不发送）';
  const note = doc.createElement('p');
  note.id = 'local-text-ai-draft-note';
  note.className = 'subtle';
  note.textContent = '只带入原文 A 的选区；没有选区时带入整个 A。最多 8,000 个 UTF-16 单元。不会带入对照 B 或处理结果；你可以在 AI 面板检查后再发送。';
  button.setAttribute('aria-describedby', note.id);
  source.after(note, button);
  button.addEventListener('click', event => {
    if (!event.isTrusted || !host.open || !source.getClientRects().length) return;
    const start = source.selectionStart, end = source.selectionEnd;
    const text = start < end ? source.value.slice(start, end) : source.value;
    if (!text.trim()) {
      status.textContent = '原文 A 或其选区为空；未带入 AI 草稿。';
      return;
    }
    if (text.length > 8_000) {
      status.textContent = '超过 8,000 个 UTF-16 单元，未带入或截断。请在原文 A 中选中较短的一段再试。';
      return;
    }
    if (/[\uD800-\uDFFF]/u.test(text)) {
      status.textContent = '内容含不完整的字符；请在原文 A 中重新选择完整文本。未带入 AI 草稿。';
      return;
    }
    // No paths, file handles, B, output, or persistent copy leaves this panel.
    const imported = !doc.dispatchEvent(new doc.defaultView.CustomEvent('skypilot:ai-draft',
      {cancelable:true, detail:{text}}));
    status.textContent = imported
      ? '已带入本页 AI 草稿，尚未发送。'
      : '没有带入，未覆盖已有材料。请检查 AI 面板。';
  });
}

export function mountLocalText(host, clipboard = globalThis.navigator?.clipboard) {
  if (!host) return;
  const doc = host.ownerDocument;
  const find = key => host.querySelector('#local-text-' + key);
  const mode = find('mode'), a = find('a'), b = find('b'), wrapper = find('b-wrap');
  const result = find('result'), output = find('output'), copy = find('copy');
  const status = find('status'), rule = find('rule');
  const offer = find('export'), review = find('export-review'), confirm = find('export-confirm');
  const exportStatus = find('export-status');
  mountAiDraftHandoff(host, a, status);
  const dismiss = () => {
    review.hidden = true;
    offer.ariaExpanded = 'false';
  };
  const canExport = () => host.open && !result.hidden && !offer.hidden && !offer.disabled && !!output.value;
  let epoch = 0;
  const invalidate = message => {
    epoch++;
    output.value = '';
    result.hidden = true;
    copy.disabled = true;
    dismiss();
    offer.hidden = offer.disabled = true;
    if (exportStatus.textContent) exportStatus.textContent = '';
    // Repeated keystrokes invalidate the old result, but need not re-announce
    // an unchanged live-region status on every input or composition update.
    if (status.textContent !== message) status.textContent = message;
  };
  const setMode = () => {
    wrapper.hidden = !['compare', 'ordered'].includes(mode.value);
    rule.textContent = RULES[mode.value] ?? '';
  };
  const clear = () => {
    a.value = b.value = '';
    invalidate('已清空文本和预览；不改动系统剪贴板。');
  };
  handoffReceivers.set(host, (text, slot, fromDelimitedFile) => {
    if (typeof text !== 'string' || text.length > INPUT_LIMIT) {
      return { ok: false, message: '文本超过每栏 50,000 个 UTF-16 单元；没有发送或截断。' };
    }
    if (!text) return { ok: false, message: '这是空文件；没有发送。' };
    if (slot === 'b') {
      if (!['compare','ordered'].includes(mode.value) || wrapper.hidden) {
        return { ok: false, message: '未发送。请先在文本工具中手动选择比较方式，再把第二份送到 B。' };
      }
      if (b.value) return { ok: false, message: '对照 B 已有内容，未覆盖。需要换稿时请手动清空 B，再发送。' };
      if (!a.value) return { ok: false, message: '未发送。请先填入原文 A（或把第一份送到 A），再送入对照 B。' };
    } else if (a.value || b.value) {
      // Preserve the original one-file handoff's conservative empty-workspace rule.
      return { ok: false, message: '文本工具已有内容，未覆盖。先保存或手动清空，再发送。' };
    }
    const field = slot === 'b' ? b : a;
    const label = slot === 'b' ? '对照 B' : '原文 A';
    host.open = true;
    field.value = text;
    // HTML textarea's value setter normalizes CRLF and CR to LF. Disclose this
    // only if conversion occurred; do not keep a second copy of file text.
    const note = (text.includes('\r') ? ' 编辑框已将 CRLF / CR 换行统一为 LF，原文件不变。' : '') +
      (fromDelimitedFile ? ' ' + DELIMITED_EDIT_NOTE : '');
    invalidate('已从本机文件带入' + label + '。内容未自动处理。' + note);
    // Focus also scrolls the tool into view; don't change navigation history.
    field.focus();
    return { ok: true, message: '已送到文本工具的' + label + '，未自动处理。' + note };
  });
  find('clear').addEventListener('click', clear);
  host.addEventListener('toggle', () => { if (!host.open) clear(); });
  doc.addEventListener('skypilot:stop', clear);
  doc.defaultView?.addEventListener('pagehide', clear);
  mode.addEventListener('change', () => {
    setMode();
    const draft = b.value ? (wrapper.hidden ? ' 对照 B 草稿仍在本页，当前方式不会使用。' : ' 已保留对照 B 草稿。') : '';
    invalidate('已切换方式，请重新处理。' + draft);
  });
  for (const field of [a, b]) field.addEventListener('input', () => invalidate('输入已变化，请重新处理。'));
  find('run').addEventListener('click', event => {
    invalidate('');
    if (!a.value && (wrapper.hidden || !b.value)) {
      status.textContent = '请先输入文本。';
      return;
    }
    try {
      const computed = processLocalText(mode.value, a.value, b.value);
      output.value = computed.text;
      result.hidden = false;
      copy.disabled = !computed.text;
      offer.hidden = offer.disabled = !event.isTrusted || !computed.text;
      status.textContent = computed.status + (computed.text ? '' : ' 结果为空。');
      recordReceipt('text.processed');
    } catch (error) {
      status.textContent = error instanceof RangeError ? error.message : '无法处理文本。';
    }
  });
  offer.addEventListener('click', event => {
    if (!event.isTrusted || !canExport()) return;
    exportStatus.textContent = '';
    review.hidden = false;
    offer.ariaExpanded = 'true';
    confirm.focus();
  });
  find('export-cancel').addEventListener('click', () => {
    if (review.hidden || !canExport()) return;
    dismiss();
    offer.focus();
  });
  confirm.addEventListener('click', event => {
    if (!event.isTrusted || review.hidden || !canExport()) return;
    // No approved Blob, text snapshot or file handle remains between user clicks.
    // Dismiss the one-shot confirmation before submitting the browser download.
    dismiss();
    offer.focus();
    const value = output.value;
    if (/[\uD800-\uDFFF]/u.test(value)) {
      exportStatus.textContent = '结果含无法无损写入 UTF-8 的孤立代理字符；未下载。请修正输入并重新处理。';
      return;
    }
    let url, link;
    const win = doc.defaultView;
    try {
      url = win.URL.createObjectURL(new win.Blob([value], {type:'text/plain;charset=utf-8', endings:'transparent'}));
      link = doc.createElement('a');
      link.href = url;
      link.download = 'skypilot-text-result.txt';
      link.hidden = true;
      doc.body.append(link);
      link.click();
      exportStatus.textContent = 'TXT 副本已交给浏览器下载；未核实是否保存到磁盘。';
      recordReceipt('text.exportDelivered');
    } catch {
      exportStatus.textContent = '未能将 TXT 副本交给浏览器；可改用复制结果。';
    } finally {
      link?.remove();
      // Let the browser finish consuming this click before releasing the Blob URL.
      if (url) win.setTimeout(() => win.URL.revokeObjectURL(url), 0);
    }
  });
  copy.addEventListener('click', async () => {
    if (result.hidden || !output.value || copy.disabled) return;
    const marker = ++epoch;
    copy.disabled = true;
    try {
      if (!clipboard?.writeText) throw new Error();
      await clipboard.writeText(output.value);
      if (marker === epoch) status.textContent = '已复制结果到系统剪贴板。';
    } catch {
      if (marker === epoch) {
        output.focus();
        output.select();
        status.textContent = '浏览器未允许写入剪贴板。已选中结果，可按 Ctrl+C 手动复制。';
      }
    } finally {
      if (marker === epoch) copy.disabled = false;
    }
  });
  // Ignore any browser-restored field values; the tool does not keep a session history.
  a.value = b.value = output.value = '';
  mode.value = 'unique';
  setMode();
}

if (typeof document !== 'undefined') mountLocalText(document.getElementById('local-text'));
