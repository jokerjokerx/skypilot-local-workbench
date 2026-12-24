const TOOLS = Object.freeze([
  // Keep daily, personal-work routes first. These identifiers select only
  // existing panels; none of the aliases submits, records, reads or runs a task.
  { target: 'ai-assistant', label: 'AI 工作助手', detail: '选定原文并核对任务；不会发送', aliases: ['ai 工作助手','ai工作助手','ai 助手','ai助手','打开 ai 工作助手','打开ai助手','ai 草稿','ai草稿','写一份 ai 草稿','写草稿'] },
  { target: 'core-checklist', label: '今天的事项', detail: '手动核对、添加和勾选本页事项', aliases: ['今天的事项','今天的待办','今日事项','今日待办','待办清单','整理今天的事项','恢复昨天的事项','备份今日事项','checklist'] },
  { target: 'core-document-wrap', label: '读一份工作文档', detail: '选 DOCX / PPTX 或 UTF-8 笔记，核对摘录篮', aliases: ['读一份工作文档','读取一份工作文档','读工作文档','读取文档','读一份笔记','读笔记','摘录篮','整理交班笔记','markdown 笔记','txt 笔记','docx 正文','pptx 正文','read document'] },
  { target: 'core-vision-wrap', label: '看一张图', detail: '选择图片或单窗口静止帧，明确确认后再识读', aliases: ['看一张图','识读截图','识读一张截图','图片识读','看截图','截图待办','截图 ocr','ocr','screenshot'] },
  { target: 'core-voice-wrap', label: '记一段话', detail: '手动输入或选择短语音，转写前另行核对', aliases: ['记一段话','语音笔记','短语音','语音转写','录音转写','记录并核对原话','voice notes'] },
  { target: 'model-settings', label: '设置模型与 API Key', detail: '仅打开设置，核对目的地后再配置', aliases: ['设置模型与 api key','设置模型','模型设置','配置模型','api key','model settings'] },
  { target: 'local-files', label: '查找文件', detail: '在所选范围查文件、看容量和预览文档或图片', aliases: ['查找文件','找文件','寻找文件','查找照片','找照片','查找图片','找图片','预览文件','查重复文件','查找重复文件','找重复照片','检查重复文件','文件','照片','图片','files','photos'] },
  { target: 'local-text', label: '处理文本', detail: '去重、统计、逐行比较或排版 JSON', aliases: ['处理文本','清理文本','整理文本','文本去重','字数统计','统计字符','比对文本','比较文本','文本','text'] },
  { target: 'desktop-apps', label: '打开应用', detail: '查看本机允许启动的应用', aliases: ['打开应用','启动应用','应用','应用入口','系统设置','文件管理器','计算器','apps'] },
  { target: 'window-preview', label: '查看窗口', detail: '预览你明确选定的窗口', aliases: ['查看窗口','预览窗口','窗口预览','窗口','windows'] },
  { target: 'stock-workbench', label: '核对库存', detail: '选择一份工作簿按仓库核对', aliases: ['核对库存','库存核对','检查库存','工作簿核对','库存','inventory'] },
  { target: 'stock-compare', label: '比对工作簿', detail: '找出两份库存表的差异', aliases: ['比对两表','比较两表','比对表格','比较表格','比对工作簿','比较工作簿','对比库存','compare'] },
].map(tool => Object.freeze({...tool, aliases: Object.freeze(tool.aliases)})));

// Feature aliases describe the destination; they are never executable commands.
// The visible hint is a fixed instruction, not interpolated user input.
const FEATURES = Object.freeze([
  ['local-text','整理空白并去重','#local-text-mode','在「处理方式」里手动选「整理空白并去重」，核对原文 A 后再点「处理文本」。仅清理每行首尾和空行，再去掉完全相同的行。',
    ['整理空白并去重','清理空白并去重','口播稿去重','待办去重']],
  ['local-files','查看视频属性','[data-video-inspect]','手动选择本机 MP4 / WebM，点开该文件，再点「读取此视频的属性（不播放）」查看时长和显示尺寸。',
    ['视频属性','视频信息','视频时长','查看视频时长','视频尺寸']],
  ['local-text','排版 JSON','#local-text-mode','在「处理方式」里手动选「排版 JSON（保留原值）」，检查原文后再点「处理文本」。',
    ['json','json排版','json 排版','排版json','排版 json','json格式化','json 格式化','格式化json','格式化 json']],
  ['local-text','逐行比较','#local-text-mode','在「处理方式」里手动选「逐行比较顺序与内容」，填入 A、B 后再点「处理文本」。',
    ['逐行比较','逐行对比','按行比较','比较行顺序','按顺序比较','行顺序比较','文本顺序差异']],
  ['local-files','容量概览','[data-local-overview-toggle]','手动选文件夹或文件，展开「容量概览」查看当前筛选范围的合计。',
    ['容量','容量概览','容量统计','文件容量','查看容量','看容量']],
  ['local-files','查找大文件','[data-local-order]','手动选文件夹或文件，再将排序改成「大文件优先」。仅在所选范围内查找。',
    ['大文件','找大文件','查找大文件','大文件优先','按大小排序']],
  ['local-files','Markdown 标题','.local-outline select','手动选择并点开 Markdown 文件，再从原文预览里选标题、点「跳到标题」。',
    ['markdown','markdown标题','markdown 标题','markdown目录','markdown 目录','md 标题','md目录','标题定位']],
  ['local-files','图片构图估算','[data-photo-crop]','手动点开所选的 PNG / JPEG，在「构图估算」中选比例。只选比例不裁切；可另点生成封面，审看后手动下载 PNG 副本。',
    ['图片构图','照片构图','构图','构图估算','构图比例','图片比例']],
  ['local-files','CSV / TSV 阅读','.local-delimited-scroll','手动点开所选 .csv / .tsv；符合格式的完整文本可只读分列，不改原件。',
    ['csv','tsv','csv预览','csv 预览','tsv预览','tsv 预览','预览csv','预览tsv','分列预览']],
].map(([target,label,focus,hint,aliases]) => Object.freeze({target,label,focus,detail:hint,hint,aliases:Object.freeze(aliases)})));

export function findPaletteTools(query) {
  if (typeof query !== 'string' || query.length > 80) return { options: [], exact: null };
  const key = query.normalize('NFKC').trim().toLowerCase();
  if (!key) return { options: TOOLS, exact: null };
  // No substring search, token dropping, free-form parsing or fallback. A strict prefix can
  // offer suggestions, but only an exact single shortcut becomes selected automatically.
  const features = FEATURES.filter(tool => tool.aliases.some(alias => alias.startsWith(key)));
  const options = TOOLS.flatMap(tool => {
    const matches = features.filter(feature => feature.target === tool.target);
    const base = tool.aliases.some(alias => alias.startsWith(key));
    if (!base && !matches.length) return [];
    if (tool.aliases.includes(key)) return [tool];
    const exactFeature = matches.find(feature => feature.aliases.includes(key));
    return [exactFeature ?? (!base && matches.length === 1 ? matches[0] : tool)];
  });
  const exact = options.filter(tool => tool.aliases.includes(key));
  return { options, exact: exact.length === 1 ? exact[0] : null };
}

export function mountTaskPalette(doc = document) {
  const win = doc.defaultView;
  const get = id => doc.getElementById('task-palette' + id);
  const modal = get(''), button = get('-button'), query = get('-query');
  const list = get('-results'), status = get('-status'), close = get('-close');
  if (!win || !modal?.showModal || !button || !query || !list || !status || !close) return;
  if (modal.dataset.paletteMounted) return;
  modal.dataset.paletteMounted = 'true';
  button.hidden = false;
  query.placeholder = '例如：今天的事项、读笔记、JSON 排版';
  let options = [], active = -1, trigger = null, composing = false, renderedQuery = '';
  function select(index, scroll = false) {
    active = index;
    for (const [i, row] of Array.from(list.children).entries()) row.setAttribute('aria-selected', String(i === index));
    const item = list.children[index];
    if (item) {
      query.setAttribute('aria-activedescendant', item.id);
      if (scroll) {
        // Scroll the list, not the dialog. At 740 × 350 the previous
        // scrollIntoView moved the still-focused combobox above the screen.
        const row = item.getBoundingClientRect(), view = list.getBoundingClientRect();
        if (row.top < view.top || row.height > view.height) list.scrollTop += row.top - view.top;
        else if (row.bottom > view.bottom) list.scrollTop += row.bottom - view.bottom;
      }
    } else {
      query.removeAttribute('aria-activedescendant');
    }
  }
  function redraw() {
    renderedQuery = query.value;
    const found = findPaletteTools(renderedQuery);
    options = found.options.filter(tool => doc.getElementById(tool.target));
    list.replaceChildren(...options.map((tool, index) => {
      const row = doc.createElement('li');
      row.id = 'task-palette-option-' + index;
      row.setAttribute('role','option');
      const label = doc.createElement('strong'), detail = doc.createElement('small');
      label.textContent = tool.label;
      detail.textContent = tool.detail;
      row.append(label, detail);
      row.addEventListener('click', e => { if (e.isTrusted && !composing) navigate(index); });
      return row;
    }));
    list.hidden = options.length === 0;
    query.setAttribute('aria-expanded', String(options.length > 0));
    select(options.indexOf(found.exact));
    status.textContent = options.length ? '找到 ' + options.length + ' 个工具。'
      : '没有匹配的单项任务。请简短输入一个工具名称。';
  }
  function reset() {
    query.value = '';
    composing = false;
    list.replaceChildren();
    options = [];
    list.hidden = true;
    query.setAttribute('aria-expanded','false');
    select(-1);
    status.textContent = '';
  }
  function open() {
    if (modal.open || doc.querySelector('dialog[open]')) return;
    trigger = doc.activeElement;
    reset();
    modal.showModal();
    query.focus();
    redraw();
  }
  function dismiss(restore = true) {
    const previous = trigger;
    trigger = null;
    if (modal.open) modal.close();
    reset();
    if (restore && previous?.isConnected && previous !== doc.body) previous.focus({preventScroll:true});
  }
  // Keep drafts, mode, selections and browser permissions untouched. Help is
  // a separate fixed paragraph: it must never replace a module's real status.
  const tips = ['local-files','local-text'].map(id => doc.getElementById(id+'-palette-help')).filter(Boolean);
  // Keep a feature hint available to accessibility at the actual destination.
  // Remove only our temporary token; preserve any unrelated field descriptions.
  let described = null;
  function clearTip(tip) {
    if (described?.tip === tip) {
      const { node } = described;
      const ids = (node.getAttribute('aria-describedby') || '').split(/\s+/).filter(id => id && id !== tip.id);
      if (ids.length) node.setAttribute('aria-describedby', ids.join(' ')); else node.removeAttribute('aria-describedby');
      described = null;
    }
    tip.hidden = true; tip.textContent = '';
  }
  function attachTip(node,tip) {
    const ids = (node.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
    if (!ids.includes(tip.id)) {
      node.setAttribute('aria-describedby', [...ids,tip.id].join(' ')); described = { node,tip };
    }
  }
  function visibleControl(panel, selector) {
    const node = selector && panel.querySelector(selector);
    return node && !node.matches(':disabled,[aria-disabled="true"]') && !node.closest('[hidden],[inert],details:not([open])') &&
      node.getClientRects().length > 0 ? node : null;
  }
  function clearTips() { tips.forEach(clearTip); }
  for (const tip of tips) {
    const panel = tip.closest('details');
    panel?.addEventListener('toggle', () => { if (!panel.open) clearTip(tip); });
  }
  function navigate(index) {
    if (renderedQuery !== query.value) { redraw(); return; }
    const choice = options[index];
    const target = choice && doc.getElementById(choice.target);
    if (!target) return;
    dismiss(false);
    const isDetails = target.tagName === 'DETAILS';
    if (isDetails) target.open = true;
    clearTips();
    const tip = choice.hint && tips.find(node => node.id === choice.target+'-palette-help');
    if (tip) {
      tip.textContent = '下一步：' + choice.hint;
      tip.hidden = false;
    }
    const heading = (isDetails && target.querySelector('summary')) || target;
    // Allowlisted selectors describe an existing visible control, never an action.
    // No file preview yet? Focus search within the chosen scope, or the ordinary
    // chooser button with no scope. Do not open a picker, disclosure or menu.
    const control = choice.focus && (visibleControl(target,choice.focus) ||
      (choice.target==='local-files' && (visibleControl(target,'[data-local-search]') ||
        visibleControl(target,'[data-local-pick-list]'))));
    const destination = control || heading;
    if (destination===heading && !heading.hasAttribute('tabindex') && heading.tagName !== 'SUMMARY') heading.tabIndex = -1;
    if (control && tip) attachTip(control,tip);
    destination.focus({preventScroll:true});
    (control || target).scrollIntoView({block:control ? 'center' : 'start', behavior:'instant'});
  }

  button.addEventListener('click', e => { if (e.isTrusted) open(); });
  close.addEventListener('click', () => dismiss());
  query.addEventListener('compositionstart', () => { composing = true; });
  query.addEventListener('compositionend', () => { composing = false; redraw(); });
  query.addEventListener('input', e => { if (!composing && !e.isComposing) redraw(); });
  modal.addEventListener('keydown', e => {
    if (e.key !== 'Tab' || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
    if (!e.shiftKey && doc.activeElement === query) {
      e.preventDefault();
      close.focus();
    } else if (e.shiftKey && doc.activeElement === close) {
      e.preventDefault();
      query.focus();
    }
  });
  modal.addEventListener('cancel', e => {
    e.preventDefault();
    if (!composing) dismiss();
  });
  // app.js currently uses document CAPTURE for the global Escape/Stop. Window CAPTURE
  // must handle Escape first while modal is open; quash neither normal Escape outside
  // the palette nor IME default. No host keyboard hooks are installed.
  win.addEventListener('keydown', e => {
    const isComposing = composing || e.isComposing || e.keyCode === 229;
    if (e.key === 'Escape' && modal.open) {
      e.stopImmediatePropagation();
      if (!isComposing) { e.preventDefault(); dismiss(); }
      return;
    }
    if (!isComposing && e.isTrusted && !e.altKey && !e.shiftKey && (e.ctrlKey || e.metaKey)
        && e.key.toLowerCase() === 'k') {
      if (!modal.open && doc.querySelector('dialog[open]')) return;
      e.preventDefault();
      if (!e.repeat) {
        if (modal.open) dismiss(); else open();
      }
    }
  }, true);
  query.addEventListener('keydown', e => {
    if (composing || e.isComposing || e.keyCode === 229) return;
    if (e.key === 'Enter') {
      e.preventDefault();
      if (e.isTrusted && !e.repeat) navigate(active);
    } else if (options.length && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      select(active < 0 ? (step > 0 ? 0 : options.length - 1)
        : (active + step + options.length) % options.length, true);
    }
  });
  doc.addEventListener('skypilot:stop', () => { clearTips(); dismiss(); });
  win.addEventListener('pagehide', () => { clearTips(); dismiss(false); });
}

if (typeof document !== 'undefined') mountTaskPalette();
