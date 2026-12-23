import { recordReceipt } from './local-receipts.mjs';
import { handoffLocalText, INPUT_LIMIT, DELIMITED_EDIT_NOTE } from './local-text.mjs';

// Local in-browser file metadata and explicit previews. No server endpoints or persistent storage.
export const LIMITS = Object.freeze({ items: 5000, page: 50, text: 64 * 1024,
  video: 32 * 1024 * 1024, image: 4 * 1024 * 1024, pixels: 8_000_000, side: 4096 });
export const DUPLICATE_LIMITS = Object.freeze({
  candidates: 200, file: 16 * 1024 * 1024, total: 96 * 1024 * 1024
});

export function planDuplicateRead(records, limits = DUPLICATE_LIMITS) {
  const sizes = new Map(), names = new Map();
  for (const record of records) {
    sizes.set(record.file.size, (sizes.get(record.file.size) ?? 0) + 1);
    names.set(record.path, (names.get(record.path) ?? 0) + 1);
  }
  const bySize = new Map();
  let ambiguous = 0, large = 0, onlySize = 0;
  for (const record of records) {
    const size = record.file.size;
    if (names.get(record.path) > 1) { ambiguous++; continue; }
    if (sizes.get(size) === 1) { onlySize++; continue; }
    if (size > limits.file) { large++; continue; }
    const batch = bySize.get(size) ?? [];
    batch.push(record);
    bySize.set(size, batch);
  }
  const candidates = [];
  let bytes = 0;
  for (const [size, batch] of bySize) {
    if (batch.length < 2) { onlySize += batch.length; continue; }
    candidates.push(...batch);
    bytes += size * batch.length;
  }
  return { candidates, bytes, large, onlySize, ambiguous,
    refused: candidates.length > limits.candidates || bytes > limits.total };
}

function equalFiles(a, b) {
  if (a.byteLength !== b.byteLength) return false;
  const first = new Uint32Array(a, 0, a.byteLength >>> 2);
  const second = new Uint32Array(b, 0, b.byteLength >>> 2);
  for (let i = 0; i < first.length; i++) if (first[i] !== second[i]) return false;
  const tailA = new Uint8Array(a, first.length * 4), tailB = new Uint8Array(b, second.length * 4);
  return tailA.every((value, i) => value === tailB[i]);
}

async function equalityDigest(bytes) {
  const digest = await globalThis.crypto.subtle.digest('SHA-256', bytes);
  return [...new Uint8Array(digest)].map(n => n.toString(16).padStart(2,'0')).join('');
}

export async function findExactDuplicates(candidates, signal, read, digest = equalityDigest, progress = () => {}) {
  if (!Array.isArray(candidates) || candidates.length > DUPLICATE_LIMITS.candidates ||
      candidates.some(record => !Number.isSafeInteger(record.file.size) || record.file.size < 0 ||
        record.file.size > DUPLICATE_LIMITS.file) ||
      candidates.reduce((sum, record) => sum + record.file.size, 0) > DUPLICATE_LIMITS.total) {
    throw new RangeError('Duplicate read budget exceeded');
  }
  const buckets = new Map();
  let readCount = 0, failed = 0;
  for (const record of candidates) {
    if (signal.aborted) throw signal.reason;
    let bytes;
    try {
      bytes = await read(record.file, signal);
      if (!(bytes instanceof ArrayBuffer) || bytes.byteLength !== record.file.size) throw new TypeError('File changed');
    } catch {
      if (signal.aborted) throw signal.reason;
      failed++;
      progress(readCount + failed);
      continue;
    }
    if (signal.aborted) throw signal.reason;
    const key = record.file.size + ':' + await digest(bytes);
    if (signal.aborted) throw signal.reason;
    const matches = buckets.get(key) ?? [];
    const confirmed = matches.find(group => equalFiles(bytes, group.example));
    if (confirmed) confirmed.paths.push(record.path);
    else matches.push({ example:bytes, paths:[record.path], size:record.file.size });
    buckets.set(key, matches);
    readCount++;
    progress(readCount + failed);
  }
  const groups = [];
  for (const sets of buckets.values()) {
    for (const exact of sets) if (exact.paths.length > 1) {
      groups.push({ size:exact.size, paths:exact.paths });
    }
  }
  return { groups, readCount, failed };
}

const textTypes = new Set('txt md markdown csv tsv log json jsonl ndjson yaml yml toml xml html htm css js mjs ts py sh ini conf cfg rst sql srt vtt'.split(' '));
const imageTypes = new Set(['png', 'jpg', 'jpeg']);
const videoTypes = new Set(['mp4', 'webm']);
const unsafeDisplay = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const ascii = (a, n, s) => n + s.length <= a.length && [...s].every((c, i) => a[n + i] === c.charCodeAt(0));
const dateLabel = value => {
  if (value == null || !Number.isFinite(+new Date(value))) return '';
  const d = new Date(value);
  return [String(d.getFullYear()).padStart(4,'0'), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
};
const collator = new Intl.Collator('zh-CN', { numeric: true });
const fold = value => value.normalize('NFKC').toLowerCase();
const indexError = () => new RangeError('一次最多查找 5,000 个文件，请选更小的文件夹。');
function indexOne(file, useRelativePaths) {
  const path = useRelativePaths ? file.webkitRelativePath : file.name;
  const parts = typeof path === 'string' ? path.split('/') : [''];
  if (!path || path.length > 2048 || unsafeDisplay.test(path) || path.includes('\\') ||
      parts.some(p => !p || p === '.' || p === '..') ||
      parts.at(-1) !== file.name || (useRelativePaths && parts.length < 2)) return null;
  const size = file.size;
  if (!Number.isSafeInteger(size) || size < 0) return null;
  const dot = file.name.lastIndexOf('.');
  const ext = dot > 0 ? file.name.slice(dot + 1).toLowerCase() : '';
  const kind = textTypes.has(ext) ? 'text' : imageTypes.has(ext) ? 'image' : videoTypes.has(ext) ? 'video' : 'other';
  return { file, path, search: fold(path), date: dateLabel(file.lastModified), ext, kind };
}
const sortPaths = records => records.sort((a, b) => collator.compare(a.path, b.path));
export function indexFiles(files, useRelativePaths) {
  if (files.length > LIMITS.items) throw indexError();
  const records = [];
  let skipped = 0;
  for (const file of files) {
    const record = indexOne(file, useRelativePaths);
    if (record) records.push(record); else skipped++;
  }
  return { records:sortPaths(records), skipped };
}
const yieldIndex = () => globalThis.scheduler?.yield ? globalThis.scheduler.yield() :
  new Promise(resolve => setTimeout(resolve, 0));
export async function indexFilesInSlices(files, relative, signal, progress, yieldTurn = yieldIndex) {
  if (files.length > LIMITS.items) throw indexError();
  const records = []; let skipped = 0, i = 0, previous = performance.now();
  // Browser-backed File.size/lastModified can block on metadata retrieval. Yield before
  // the first batch, then bound both wall time and count. Never publish partial rows.
  while (i < files.length) {
    await yieldTurn();
    signal.throwIfAborted();
    const start = performance.now(), end = Math.min(files.length, i + 64);
    do {
      const record = indexOne(files[i++], relative);
      if (record) records.push(record); else skipped++;
    } while (i < end && performance.now() - start < 8);
    const now = performance.now();
    if (i < files.length && now - previous >= 180) { progress(i); previous = now; }
  }
  signal.throwIfAborted();
  return { records:sortPaths(records), skipped };
}
export function filterFiles(records, { query = '', kind = '', from = '', to = '' } = {}) {
  const q = fold(query.trim());
  return records.filter(r => (!q || r.search.includes(q)) && (!kind || kind === r.kind) &&
    (!from || r.date && r.date >= from) && (!to || r.date && r.date <= to));
}
// The overview uses only File.size, extension and lastModified already in the selected FileList.
// Report labels are fixed app text: never include raw extensions, names, relative paths or search terms.
const capacityClasses = [
  ['电子表格', 'csv tsv xlsx xls xlsm ods numbers'],
  ['文档', 'pdf odt doc docx docm rtf ppt pptx odp epub pages key'],
  ['图片', 'png jpg jpeg heic heif webp gif avif tif tiff bmp svg raw dng'],
  ['音视频', 'mp4 mkv avi mov webm mpg mpeg m4v ts m2ts mp3 flac wav aac m4a ogg opus'],
  ['压缩包', 'zip 7z rar tar gz xz bz2 tgz zst'],
  ['文本与代码', ''], ['其他', '']
];
const capacityFormats = new Map();
for (const [index, [, extensions]] of capacityClasses.entries()) {
  for (const ext of extensions.split(' ').filter(Boolean)) capacityFormats.set(ext, index);
}
// .ts can mean TypeScript or transport stream; do not claim to know without reading its content.
capacityFormats.set('ts', capacityClasses.length - 1);
const MiB = 1024 * 1024;
export function matchFileSize(size, band) {
  switch (band) {
    case 'zero': return size === 0;
    case 'small': return size > 0 && size < MiB;
    case 'medium': return size >= MiB && size < 100 * MiB;
    case 'large': return size >= 100 * MiB;
    default: return true;
  }
}
export function rankFiles(found, order) {
  // Input is already in natural path order. Stable sorting preserves that tiebreaker.
  if (order === 'size') return [...found].sort((a,b) => b.file.size - a.file.size);
  if (order === 'recent') {
    const time = r => Number.isFinite(r.file.lastModified) ? r.file.lastModified : -Infinity;
    return [...found].sort((a,b) => {
      const t = time(a), u = time(b);
      return t === u ? 0 : t > u ? -1 : 1;
    });
  }
  return found;
}
export function capacityReport(found, indexed, skipped = 0) {
  const groups = capacityClasses.map(([label]) => ({label, count:0, bytes:0n}));
  let bytes = 0n;
  for (const file of found) {
    const size = BigInt(file.file.size);
    const ix = capacityFormats.get(file.ext) ??
      (file.kind === 'text' ? groups.length - 2 : groups.length - 1);
    groups[ix].count++; groups[ix].bytes += size; bytes += size;
  }
  const fmt = n => n.toLocaleString('zh-CN');
  const unit = n => {
    if (n < 1024n) return fmt(n) + ' 字节';
    const sizes = [[1n<<50n, 'PiB'], [1n<<40n, 'TiB'], [1n<<30n, 'GiB'],
                   [1n<<20n, 'MiB'], [1n<<10n, 'KiB']];
    const [base, name] = sizes.find(([threshold]) => n >= threshold);
    const tenths = (10n*n + base/2n) / base;
    return fmt(tenths/10n) + '.' + (tenths%10n) + ' ' + name + '（' + fmt(n) + ' 字节）';
  };
  const headline = '匹配 ' + fmt(found.length) + ' / ' + fmt(indexed) + ' 个文件，合计 ' + unit(bytes);
  const known = groups.filter(g => g.count).sort((a,b) => a.bytes === b.bytes ? 0 : a.bytes > b.bytes ? -1 : 1);
  const lines = [headline + '。', ...known.map(g => g.label + '：' + fmt(g.count) + ' 个，' + unit(g.bytes))];
  if (skipped) lines.push('另有 ' + fmt(skipped) + ' 个无效项目未计入。');
  lines.push('按扩展名归类；统计文件逻辑字节，不代表磁盘占用或可释放空间。');
  return { headline, text:lines.join('\n') };
}
const withinImageLimit = (w, h) => w > 0 && h > 0 && w <= LIMITS.side && h <= LIMITS.side && w * h <= LIMITS.pixels;
// Use only the browser's successfully decoded, display-oriented dimensions. Never inspect
// EXIF or read more file bytes. The estimate itself never renders or exports.
const cropRatios = Object.freeze({
  '1:1': [1,1], '4:5': [4,5], '9:16': [9,16],
  '16:9': [16,9], '3:2': [3,2], '4:3': [4,3]
});
function imageInfo(width, height) {
  if (!Number.isSafeInteger(width) || !Number.isSafeInteger(height) ||
      !withinImageLimit(width, height)) return null;
  let x = width, y = height;
  while (y) [x, y] = [y, x % y];
  return { pixels:width * height, ratio:(width/x) + ':' + (height/x),
    orientation:width === height ? '方图' : width > height ? '横图' : '竖图' };
}
export function estimatePhotoCrop(width, height, ratio) {
  if (!imageInfo(width, height) || !Object.hasOwn(cropRatios, ratio)) return null;
  const [a, b] = cropRatios[ratio];
  // Largest integer-pixel rectangle of exactly a:b inside the decoded image; no scaling.
  const step = Math.min(Math.floor(width/a), Math.floor(height/b));
  if (!step) return null;
  const w = a*step, h = b*step, dx = width-w, dy = height-h;
  const left = Math.floor(dx/2), top = Math.floor(dy/2);
  return { width:w, height:h, left, right:dx-left, top, bottom:dy-top };
}
const coverEncoding = new WeakSet();
export function planPhotoCover(width, height, ratio) {
  const crop = estimatePhotoCrop(width, height, ratio);
  if (!crop) return null;
  const [a,b] = cropRatios[ratio];
  const step = Math.min(crop.width / a, Math.floor(1920 / Math.max(a,b)),
    Math.floor(Math.sqrt(2_073_600 / (a*b))));
  return { crop, width:a*step, height:b*step };
}
function appendPhotoPlan(doc, view, img, signal, active) {
  const width=img.naturalWidth, height=img.naturalHeight;
  const source = imageInfo(width, height);
  if (!source) return;
  const box = doc.createElement('section');
  box.setAttribute('aria-label','构图估算');
  const descriptor = doc.createElement('p');
  descriptor.setAttribute('data-photo-geometry','');
  descriptor.textContent = source.orientation + ' · 显示比例 ' + source.ratio + ' · ' +
    source.pixels.toLocaleString('zh-CN') + ' 像素';
  const label = doc.createElement('label');
  label.className = 'field-label';
  label.textContent = '构图估算（不修改图片）';
  const select = doc.createElement('select');
  select.setAttribute('data-photo-crop','');
  for (const [value, name] of [['', '选择目标比例'], ['1:1','1:1 方图'],
      ['4:5','4:5 竖幅'], ['9:16','9:16 竖屏封面'], ['16:9','16:9 横屏封面'],
      ['3:2','3:2 横幅照片'], ['4:3','4:3 横幅照片']]) {
    const option = doc.createElement('option'); option.value = value; option.textContent = name;
    select.append(option);
  }
  const result = doc.createElement('p'); result.className = 'subtle';
  result.setAttribute('data-photo-result',''); result.setAttribute('role','status');
  const generate = doc.createElement('button'), download = doc.createElement('button');
  generate.type=download.type='button'; generate.textContent='生成 PNG 封面预览';
  download.textContent='下载这张 PNG 副本';
  generate.dataset.photoGenerate=''; download.dataset.photoDownload='';
  const cancel=doc.createElement('button'); cancel.type='button'; cancel.textContent='放弃这张副本'; cancel.dataset.photoCancel='';
  generate.className=cancel.className='button button-secondary'; download.className='button button-primary';
  const actions=doc.createElement('div'); actions.className='photo-cover-actions'; actions.append(download,cancel);
  const guidance=doc.createElement('p'); guidance.className='subtle'; guidance.dataset.photoPlan='';
  const staged=doc.createElement('div'), status=doc.createElement('p');
  status.setAttribute('role','status'); status.dataset.photoStatus='';
  let generation=0, ready=null, canvas=null, handedOff=false;
  const reset = () => {
    ++generation; ready=null; handedOff=false; download.hidden=true; download.disabled=true; cancel.hidden=true;
    cancel.textContent='放弃这张副本';
    if (canvas) { canvas.width=canvas.height=0; canvas=null; }
    staged.replaceChildren(); status.textContent='';
  };
  signal.addEventListener('abort',reset,{once:true});
  generate.addEventListener('click', event => {
    if (!event.isTrusted || !active() || !box.isConnected || generate.disabled) return;
    if (coverEncoding.has(doc)) { status.textContent='上一张封面正在结束编码，请稍后再点生成。'; return; }
    const ratio=select.value, plan=planPhotoCover(width,height,ratio); if(!plan)return;
    reset(); const id=generation, current=()=>id===generation && active() && box.isConnected && ratio===select.value;
    const frame=doc.createElement('canvas'); canvas=frame;
    frame.width=plan.width; frame.height=plan.height; frame.setAttribute('role','img');
    frame.setAttribute('aria-label','即将下载的 PNG 封面画面');
    frame.dataset.photoCover='';
    generate.disabled=true; cancel.hidden=false; coverEncoding.add(doc); status.textContent='正在本机生成…';
    const finish = blob => {
      coverEncoding.delete(doc); if(!current())return;
      generate.disabled=false;
      if (!blob || blob.type!=='image/png' || !blob.size || blob.size>8*1024*1024) {
        reset(); status.textContent='未生成可下载的 PNG（编码失败或超过 8 MiB），原图未修改。'; return;
      }
      ready={blob,name:'skypilot-cover-'+ratio.replace(':','x')+'.png'};
      staged.replaceChildren(frame); download.hidden=false; download.disabled=false;
      status.textContent='封面已生成，尚未下载。请查看画面，满意再点下载；原图不变。';
    };
    try {
      const ctx=frame.getContext('2d',{alpha:true}); if(!ctx)throw new Error();
      ctx.imageSmoothingEnabled=true; ctx.imageSmoothingQuality='high';
      const c=plan.crop;
      ctx.drawImage(img,c.left,c.top,c.width,c.height,0,0,plan.width,plan.height);
      frame.toBlob(finish,'image/png');
    } catch { finish(null); }
  });
  download.addEventListener('click',event=>{
    if (!event.isTrusted || !active() || !box.isConnected || !ready || download.disabled) return;
    const asset=ready; let url,link;
    try {
      url=URL.createObjectURL(asset.blob); link=doc.createElement('a'); link.href=url;
      link.download=asset.name; doc.body.append(link); link.click();
      download.disabled=true; ready=null; handedOff=true; cancel.textContent='清除页面预览';
      status.textContent='已将下载请求交给浏览器。清除页面预览不会撤回该请求。是否保存、保存位置请在浏览器下载记录中查看。';
      recordReceipt('file.imageExportDelivered');
    } catch { status.textContent='未能发起下载；可重试，原图不变。'; }
    finally { link?.remove(); if(url)setTimeout(()=>URL.revokeObjectURL(url),1500); }
  });
  const draw = () => {
    reset(); const plan=planPhotoCover(width,height,select.value);
    generate.hidden=!plan; generate.disabled=!plan;
    guidance.textContent=plan ? 'PNG 封面将为 '+plan.width+' × '+plan.height+' 像素（不放大）。按显示朝向居中，保留透明区域，不沿用拍摄信息；不会自动识别主体。' : '';
    if (!select.value) {
      result.textContent = '按画面中心估算，不拉伸、不放大；不会裁图或生成文件。'; return;
    }
    const crop = estimatePhotoCrop(width, height, select.value);
    if (!crop) { result.textContent = '原图太小，无法得到这个精确比例的整数像素裁框。'; return; }
    const { width:w, height:h, left, right, top, bottom } = crop;
    const permille = Math.round((w*h)*1000/source.pixels);
    const percent = w*h === source.pixels ? '100%' :
      permille === 1000 ? '超过 99.9%' : permille === 0 ? '不足 0.1%' : '约 ' + (permille/10).toFixed(1) + '%';
    const kept = (w*h).toLocaleString('zh-CN') + ' 像素，保留' + percent;
    result.textContent = w === width && h === height ?
      '原图正好是 ' + select.value + '；保留 ' + w + ' × ' + h + '（' + kept + '），无需裁切。' :
      '最大居中裁框 ' + w + ' × ' + h + '（' + kept + '）。四边裁去：左 ' +
        left + '、右 ' + right + '、上 ' + top + '、下 ' + bottom + ' 像素。未分析主体位置。';
  };
  cancel.addEventListener('click',event=>{
    if (!event.isTrusted || !active() || cancel.hidden) return;
    const alreadyHandedOff=handedOff;
    draw(); status.textContent=alreadyHandedOff ? '已清除页面预览，未撤回已交给浏览器的下载请求。' : '已放弃本次副本。';
    // Cancel hides itself. Keep the next keyboard action on this photo rather
    // than the page's file chooser; moving focus does not start another encode.
    if (!generate.hidden && !generate.disabled) generate.focus();
  });
  select.addEventListener('change', draw); draw();
  label.append(select); box.append(descriptor, label, result, guidance, generate, staged, status, actions); view.append(box);
}
// Verify raster format and its decode dimensions before handing bytes to Chromium.
const phonePhotoCopyHint = '可在本机照片应用另存静态 JPEG/PNG 副本再选，例如长边 2,800 像素且文件不超过 4 MiB；原图不用改。';
export function rasterMime(a, ext, onOversize) {
  const dimensionsOK = (w,h) => {
    if (w > 0 && h > 0 && !withinImageLimit(w,h)) onOversize?.(w,h);
    return withinImageLimit(w,h);
  };
  const view = new DataView(a.buffer, a.byteOffset, a.byteLength);
  if (ext === 'png') {
    const sig = [137,80,78,71,13,10,26,10];
    if (a.length < 45 || !sig.every((v,i)=>a[i]===v) || view.getUint32(8) !== 13 ||
        !ascii(a,12,'IHDR') || !dimensionsOK(view.getUint32(16),view.getUint32(20))) return '';
    let imageData = false;
    for (let p = 33; p <= a.length - 12;) {
      const size = view.getUint32(p), end = p + 12 + size;
      if (end > a.length || ascii(a,p+4,'IHDR') || ascii(a,p+4,'acTL') ||
          ascii(a,p+4,'fcTL') || ascii(a,p+4,'fdAT')) return '';
      if (ascii(a,p+4,'IDAT')) imageData = true;
      if (ascii(a,p+4,'IEND')) return size === 0 && end === a.length && imageData ? 'image/png' : '';
      p = end;
    }
    return '';
  }
  if (ext !== 'jpg' && ext !== 'jpeg' || a[0] !== 255 || a[1] !== 216) return '';
  let frame = false;
  for (let p = 2; p < a.length - 3;) {
    if (a[p++] !== 255) return '';
    while (a[p] === 255) p++;
    const marker = a[p++];
    if (marker === 217 || marker === 0 || p + 2 > a.length) return '';
    const length = view.getUint16(p), end = p + length;
    if (length < 2 || end > a.length) return '';
    if (marker === 218) return frame ? 'image/jpeg' : '';
    if (marker >= 192 && marker <= 207 && ![196,200,204].includes(marker)) {
      if (frame || length < 8 || ![192,193,194].includes(marker) ||
          !dimensionsOK(view.getUint16(p+5),view.getUint16(p+3))) return '';
      frame = true;
    }
    p = end;
  }
  return '';
}
function readBlob(blob, signal, mode) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(signal.reason); return; }
    const reader = new FileReader();
    const abort = () => reader.abort();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.onabort = () => reject(signal.reason);
    reader.onloadend = () => signal.removeEventListener('abort', abort);
    signal.addEventListener('abort', abort, { once: true });
    if (mode === 'url') reader.readAsDataURL(blob);
    else reader.readAsArrayBuffer(blob);
  });
}
export function decodeText(bytes, truncated) {
  const decoder = new TextDecoder('utf-8', { fatal: true });
  const result = decoder.decode(bytes, { stream: truncated });
  if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/u.test(result)) throw new TypeError('Binary data');
  return result;
}
const TABLE_LIMITS = Object.freeze({ records: 40, columns: 12, cellCharacters: 160 });

// The input is a complete decoded <=64 KiB file. Never guess the delimiter or
// silently interpret a truncated last record. Quoting supports embedded record
// separators, escaped quotes and trailing empty fields. Row numbers are logical.
export function parseDelimitedPreview(text, separator) {
  if (separator !== ',' && separator !== '\t') throw new TypeError('Unsupported separator');
  if (typeof text !== 'string' || text.length > LIMITS.text) throw new RangeError('Size limit');
  const rows = [];
  let count = 0, fields = 0, referenceWidth = 0, maxWidth = 0, uneven = 0, clipped = 0;
  let row = [], value = '', mode = 'start', recordOpen = false;
  const fail = () => ({ ok: false, record: count + 1, column: fields + 1 });
  // Unseen rows and columns require validation and counting, not retention.
  const keep = () => count < TABLE_LIMITS.records && fields < TABLE_LIMITS.columns;
  const finishField = () => {
    if (keep()) {
      const characters = Array.from(value);
      if (characters.length > TABLE_LIMITS.cellCharacters) {
        clipped++;
        row.push({ text: characters.slice(0, TABLE_LIMITS.cellCharacters).join(''), clipped: true });
      } else row.push({ text: value, clipped: false });
    }
    fields++; value = ''; mode = 'start';
  };
  const finishRecord = () => {
    finishField();
    if (!count) referenceWidth = fields;
    else if (fields !== referenceWidth) uneven++;
    maxWidth = Math.max(maxWidth, fields);
    count++;
    if (count <= TABLE_LIMITS.records) rows.push(row);
    row = []; fields = 0; recordOpen = false;
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    recordOpen = true;
    if (mode === 'quoted') {
      if (c === '"') mode = 'afterQuote';
      else if (keep()) value += c;
    } else if (mode === 'afterQuote' && c === '"') {
      mode = 'quoted'; if (keep()) value += '"';
    } else if (c === separator) {
      finishField();
    } else if (c === '\r' || c === '\n') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      finishRecord();
    } else if (mode === 'afterQuote' || c === '"' && mode !== 'start') {
      return fail();
    } else if (c === '"') {
      mode = 'quoted';
    } else {
      mode = 'plain'; if (keep()) value += c;
    }
  }
  if (mode === 'quoted') return fail();
  if (recordOpen) finishRecord();
  return { ok: true, count, maxWidth, uneven, clipped, rows };
}

function renderDelimitedPreview(doc, view, raw, ext, info, pre, truncated) {
  const format = ext === 'csv' ? 'CSV' : 'TSV';
  if (truncated) {
    info.textContent += ' 不解析不完整的 ' + format + ' 表格。';
    view.append(pre); return;
  }
  const result = parseDelimitedPreview(raw, ext === 'csv' ? ',' : '\t');
  if (!result.ok) {
    info.textContent = format + ' 第 ' + result.record + ' 条记录第 ' + result.column +
      ' 列的引号不符合格式；仅显示原文，没有推测字段。';
    view.append(pre); return;
  }
  if (!result.count) {
    info.textContent = '空 ' + format + ' 文件，没有记录。';
    view.append(pre); return;
  }
  const element = (tag, text) => { const node = doc.createElement(tag); node.textContent = text; return node; };
  const width = Math.min(result.maxWidth, TABLE_LIMITS.columns);
  info.textContent = format + ' · 共 ' + result.count + ' 条记录，最宽 ' + result.maxWidth +
    ' 列。显示前 ' + result.rows.length + ' 条、前 ' + width + ' 列。' +
    (result.uneven ? ' 有 ' + result.uneven + ' 条记录的列数与首条不同；缺列与空值分开标记。' : '') +
    (result.clipped ? ' 有 ' + result.clipped + ' 个可见字段仅显示前 ' + TABLE_LIMITS.cellCharacters + ' 字符，完整内容见原文。' : '');
  const scroll = doc.createElement('div'); scroll.className = 'table-scroll local-delimited-scroll';
  scroll.tabIndex = 0; scroll.setAttribute('role', 'region'); scroll.setAttribute('aria-label', format + ' 只读数据，可滚动');
  const table = doc.createElement('table');
  table.append(element('caption', '按' + (ext === 'csv' ? '逗号' : '制表符') +
    '分列，不推测表头，不计算公式。引号内换行仍算同一条记录。送到文本工具后比较的是原文行，行数增减不代表商品或库存增减。' + DELIMITED_EDIT_NOTE));
  const head = table.createTHead().insertRow();
  for (let c = 0; c <= width; c++) {
    const th = element('th', c ? '第 ' + c + ' 列' : '记录'); th.scope = 'col'; head.append(th);
  }
  const body = table.createTBody();
  for (const [r, values] of result.rows.entries()) {
    const tr = body.insertRow(), th = element('th', String(r + 1)); th.scope = 'row'; tr.append(th);
    for (let c = 0; c < width; c++) {
      const td = tr.insertCell(), cell = values[c];
      if (!cell || cell.text === '') {
        td.append(element('em', cell ? '空值' : '缺列'));
      } else {
        td.textContent = cell.text;
        if (cell.clipped) td.append(element('em', '…（截断）'));
      }
    }
  }
  scroll.append(table);
  const source = doc.createElement('details');
  source.className = 'local-delimited-source';
  source.append(element('summary', '查看原文'), pre);
  view.append(scroll, source);
}

const OUTLINE_LIMIT = 80;

// Literal ATX line navigation; not an HTML renderer or a full Markdown AST.
// Retain raw UTF-16 offsets into the exact decoded preview (CRLF included).
export function markdownOutline(text, truncated = false) {
  if (typeof text !== 'string' || text.length > LIMITS.text) throw new RangeError('Size limit');
  let line = 0, total = 0, fence = '', fenceSize = 0;
  const items = [];
  for (const match of text.matchAll(/([^\r\n]*)(\r\n?|\n|$)/gu)) {
    const [, body, ending] = match;
    if (!ending && (!body || truncated)) break;
    line++;
    const fenced = /^ {0,3}(`{3,}|~{3,})([^\r\n]*)$/u.exec(body);
    if (fence) {
      if (fenced && fenced[1][0] === fence && fenced[1].length >= fenceSize && /^[ \t]*$/u.test(fenced[2])) fence = '';
      continue;
    }
    if (fenced && !(fenced[1][0] === '`' && fenced[2].includes('`'))) {
      fence = fenced[1][0]; fenceSize = fenced[1].length; continue;
    }
    const heading = /^ {0,3}(#{1,6})(?=[ \t]|$)([^\r\n]*)$/u.exec(body);
    if (!heading) continue;
    total++;
    if (items.length >= OUTLINE_LIMIT) continue;
    let remaining = heading[2];
    let right = remaining.length;
    while (right && (remaining[right-1] === ' ' || remaining[right-1] === '\t')) right--;
    let hash = right;
    while (hash && remaining[hash-1] === '#') hash--;
    if (hash < right && (remaining[hash-1] === ' ' || remaining[hash-1] === '\t')) remaining = remaining.slice(0,hash);
    const raw = remaining.trim();
    const printable = raw.replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/gu, ' ');
    const chars = Array.from(printable);
    const label = chars.length > 70 ? chars.slice(0,70).join('') + '…' : printable;
    items.push({start:match.index, end:match.index+body.length, line, level:heading[1].length, label});
  }
  return { items, total };
}
function renderDocumentOutline(doc, view, pre, text, truncated) {
  const { items, total } = markdownOutline(text, truncated);
  if (!items.length) return;
  const nav = doc.createElement('div'); nav.className = 'local-outline';
  const label = doc.createElement('label');
  label.textContent = '文档大纲 · ' + (truncated ? '预览片段内' : '全文') + '找到 ' + total + ' 个 # 标题行' +
    (total > items.length ? '，列出前 ' + items.length + ' 个' : '');
  const menu = doc.createElement('select'); menu.setAttribute('aria-label', '选择要定位的标题行');
  const button = doc.createElement('button'); button.type = 'button';
  button.className = 'button button-secondary'; button.textContent = '跳到标题';
  const status = doc.createElement('p'); status.className = 'subtle'; status.setAttribute('role','status');
  status.textContent = '按行首 # 标记定位，跳过围栏代码块；仅显示原文，不渲染链接或图片。';
  const content = doc.createDocumentFragment(), targets = [];
  let offset = 0, active = null;
  for (const {start,end,line,level,label:heading} of items) {
    const option = doc.createElement('option');
    option.textContent = '第 ' + line + ' 行 · ' + '#'.repeat(level) + ' ' + (heading || '（无标题文字）');
    menu.append(option);
    content.append(doc.createTextNode(text.slice(offset,start)));
    const span = doc.createElement('span'); span.textContent = text.slice(start,end);
    content.append(span); targets.push(span); offset=end;
  }
  content.append(doc.createTextNode(text.slice(offset)));
  pre.replaceChildren(content);
  label.append(menu);
  nav.append(label,button,status);
  button.addEventListener('click', () => {
    const index = menu.selectedIndex, target = targets[index];
    if (!target || !pre.isConnected || !pre.contains(target)) return;
    active?.removeAttribute('data-outline-current');
    target.setAttribute('data-outline-current',''); active=target;
    const inset = pre.clientTop + (parseFloat(doc.defaultView.getComputedStyle(pre).paddingTop) || 0);
    pre.scrollTop = items[index].start === 0 ? 0 : Math.max(0,
      pre.scrollTop + target.getBoundingClientRect().top - pre.getBoundingClientRect().top - inset);
    status.textContent = '已定位到原文第 ' + items[index].line + ' 行。';
  });
  view.prepend(nav);
}

// Deliberately narrow container admission. Read at most the first 4 KiB on an
// explicit action, never the selected batch. It is the browser, not these magic
// bytes, which must subsequently report duration and display dimensions.
export function videoContainer(header, ext) {
  if (!(header instanceof Uint8Array) || header.length>4096 || header.length<16) return '';
  if (ext==='mp4') {
    const n=new DataView(header.buffer,header.byteOffset,header.byteLength).getUint32(0);
    if (!ascii(header,4,'ftyp') || n<16 || n>header.length || n%4 || ascii(header,8,'qt  ')) return '';
    for (let pos=8;pos+4<=n;pos+=4) {
      if (pos===12) continue; // minor version, not a compatible brand
      const brand=String.fromCharCode(...header.subarray(pos,pos+4));
      if (/^(isom|iso[2-9]|mp4[12]|avc1|av01|vp09|M4V |dash)$/.test(brand)) return 'video/mp4';
    }
  }
  if (ext!=='webm' || ![0x1a,0x45,0xdf,0xa3].every((v,i)=>header[i]===v)) return '';
  function vint(p, id=false) {
    if (p>=header.length || !header[p]) return null;
    let mask=128,k=1;
    while (!(header[p]&mask)) {mask>>=1;k++;}
    if (k>4 || p+k>header.length) return null;
    let value=id ? header[p] : header[p]&(mask-1);
    for(let i=1;i<k;i++)value=value*256+header[p+i];
    if(!id && value===2**(7*k)-1)return null;
    return {value,next:p+k};
  }
  const length=vint(4);if(!length)return '';
  const end=length.next+length.value;let webm=false;
  if(end+4>header.length || ![0x18,0x53,0x80,0x67].every((v,i)=>header[end+i]===v))return '';
  for(let p=length.next;p<end;){
    const id=vint(p,true),size=id&&vint(id.next);if(!size || size.next+size.value>end)return '';
    if(id.value===0x4282){if(webm || size.value!==4 || !ascii(header,size.next,'webm'))return '';webm=true;}
    p=size.next+size.value;
  }
  return webm?'video/webm':'';
}
async function localVideoMetadata(doc, file, ext, scope) {
  const task=new AbortController(), abort=()=>task.abort();
  if(scope.aborted)return {kind:'cancel'};
  scope.addEventListener('abort',abort,{once:true});
  const timer=setTimeout(()=>task.abort(new DOMException('timeout','TimeoutError')),6000);
  try {
    if(!videoTypes.has(ext) || !file.size || file.size>LIMITS.video)return {kind:'format'};
    const head=await readBlob(file.slice(0,4096),task.signal);
    task.signal.throwIfAborted();
    const mime=videoContainer(new Uint8Array(head),ext);
    if(!mime)return {kind:'format'};
    const video=doc.createElement('video'); // never attached, played, captured, or used for audio
    video.preload='metadata';video.autoplay=false;video.controls=false;
    video.defaultMuted=true;video.muted=true;video.disableRemotePlayback=true;
    return await new Promise(resolve=>{
      let url=null,settled=false;
      const stop=()=>done({kind:task.signal.reason?.name==='TimeoutError'?'timeout':'cancel'});
      const done=result=>{
        if(settled)return;settled=true;
        task.signal.removeEventListener('abort',stop);video.onloadedmetadata=null;video.onerror=null;
        try {video.removeAttribute('src');video.load();} catch { /* source already detached */ } finally {
          if(url)URL.revokeObjectURL(url);resolve(result);
        }
      };
      video.onerror=()=>done({kind:'unavailable'});
      video.onloadedmetadata=()=>{
        const duration=video.duration,w=video.videoWidth,h=video.videoHeight;
        done(Number.isFinite(duration) && duration>0 && duration<Number.MAX_SAFE_INTEGER/1000 &&
          Number.isSafeInteger(w) && w>0 && Number.isSafeInteger(h) && h>0 ?
          {kind:'ok',duration,w,h} : {kind:'unavailable'});
      };
      task.signal.addEventListener('abort',stop,{once:true});
      try {url=URL.createObjectURL(file.slice(0,file.size,mime));video.src=url;}
      catch {done({kind:'unavailable'});}
    });
  } catch {return {kind:task.signal.aborted?(task.signal.reason?.name==='TimeoutError'?'timeout':'cancel'):'unavailable'};}
  finally {clearTimeout(timer);scope.removeEventListener('abort',abort);}
}
// Copy metadata only from validated, user-selected index records, never their File payloads.
export function fileManifestRows(matches) {
  if (!Array.isArray(matches) || !matches.length || matches.length > LIMITS.items) throw new RangeError('数量超限');
  let chars = 0;
  return matches.map(({path, file}) => {
    if (typeof path !== 'string' || !path || path.length > 2048 || unsafeDisplay.test(path) ||
        /^[a-z]:\//iu.test(path) || path.includes('\\') ||
        path.split('/').some(p => !p || p === '.' || p === '..')) throw new RangeError('含不支持的路径');
    if ((chars += path.length) > 262144) throw new RangeError('名称总长超过 262,144 个 UTF-16 单元');
    const bytes = file.size;
    if (!Number.isSafeInteger(bytes) || bytes < 0) throw new RangeError('文件大小无效');
    return {path, bytes};
  });
}
function mountFileManifest(doc, root, q) {
  const section = q('manifest'), open = q('manifest-open'), review = q('manifest-review');
  if (!section) return {update(){}, reset(){}};
  const range = q('manifest-range'), rows = q('manifest-rows'), pages = q('manifest-pages');
  const prev = q('manifest-prev'), next = q('manifest-next'), note = q('manifest-note');
  const confirm = q('manifest-confirm'), cancel = q('manifest-cancel'), heading = q('manifest-heading');
  let matches = [], snapshot = null, offset = 0;
  const perPage = 20;
  function reset(message='') {
    snapshot = null; offset = 0; review.hidden = true; open.setAttribute('aria-expanded','false');
    rows.replaceChildren(); range.textContent = ''; note.textContent = message;
  }
  function showPage() {
    const end = Math.min(offset + perPage,snapshot.length);
    range.textContent = '共 ' + snapshot.length + ' 项；本页第 ' + (offset+1) + ' 至 ' + end + ' 项。下载包含全部匹配项。';
    rows.start = offset + 1;
    rows.replaceChildren(...snapshot.slice(offset,end).map(({path,bytes})=>{
      const li = doc.createElement('li'), name = doc.createElement('bdi'); name.textContent = path;
      li.append(name,' · ' + bytes.toLocaleString('zh-CN') + ' 字节'); return li;
    }));
    rows.scrollTop = 0;
    pages.hidden = snapshot.length <= perPage; prev.disabled = offset === 0; next.disabled = end >= snapshot.length;
  }
  open.addEventListener('click',e=>{
    if (!e.isTrusted || !root.open || !matches.length) return;
    if (snapshot) {reset(); return;}
    try {snapshot = fileManifestRows(matches);}
    catch (e) {reset('无法生成完整清单，请缩小或重选范围。'+(e instanceof RangeError?e.message+'。':'')); return;}
    offset = 0; note.textContent = ''; review.hidden = false; open.setAttribute('aria-expanded','true'); showPage(); heading.focus();
  });
  for (const [button, step] of [[prev,-1],[next,1]]) button.addEventListener('click', e=>{
    if (!e.isTrusted || !snapshot || button.disabled || !root.open) return;
    offset += step*perPage; showPage();
    if (button.disabled) (step > 0 ? prev : next).focus();
  });
  cancel.addEventListener('click',e=>{
    if (!e.isTrusted || !snapshot || !root.open) return;
    reset('已取消，没有下载。'); open.focus();
  });
  confirm.addEventListener('click',e=>{
    if (!e.isTrusted || !snapshot || !root.open) return;
    let url, link;
    try {
      const blob = new Blob([JSON.stringify({version:1,files:snapshot},null,2)+'\n'], {type:'application/json;charset=utf-8'});
      url = URL.createObjectURL(blob); link = doc.createElement('a'); link.href = url;
      link.download = 'skypilot-file-list.json'; doc.body.append(link); link.click();
      reset('清单已交给浏览器，是否保存请查看下载记录。'); recordReceipt('file.manifestDelivered');
    } catch {reset('未能交给浏览器，请重新预览后再试。');}
    finally {link?.remove(); if (url) setTimeout(()=>URL.revokeObjectURL(url),1000); open.focus();}
  });
  return {reset,update(found) { reset(); matches = found; section.hidden = !found.length; }};
}
export function mountLocalFiles(root) {
  const q = key => root.querySelector('[data-local-' + key + ']');
  const doc = root.ownerDocument;
  const dir = q('dir'), list = q('list'), search = q('search'), kind = q('kind'), from = q('from'), to = q('to');
  const results = q('results'), output = q('output'), info = q('info'), title = q('title'), view = q('view');
  const backToChoice = q('back-to-choice'), resetCriteria = q('reset-filters');
  const prev = q('prev'), next = q('next'), pageInfo = q('page'), clearButton = q('clear');
  const band = q('size-band'), order = q('order'), overview = q('overview'),
    headline = q('overview-head'), report = q('overview-report'), selectReport = q('select-report'),
    overviewToggle = q('overview-toggle'), overviewBody = q('overview-body');
  const send = q('send'), sendB = q('send-b'), pairHelp = q('pair-help'), handoffStatus = q('handoff-status');
  const duplicateRun = q('duplicates-run'), duplicateCancel = q('duplicates-cancel');
  const duplicateStatus = q('duplicates-status'), duplicateResults = q('duplicates-results');
  let duplicateTask = null, duplicateCancelMessage = '', indexTask = null;
  let records = [], skipped = 0, chosen = false, page = 0, loading, source = new Map(), selected = null;
  let statusOverride = '未选择文件或文件夹。';
  const manifest = mountFileManifest(doc,root,q);
  let handoffText = null;
  // These two links only move focus. Files can outlive a filtered or paged result;
  // never store a path/URL in a fragment or attempt to re-read a missing result.
  function visit(event, destination) {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
        !destination?.isConnected) return;
    event.preventDefault();
    destination.focus({preventScroll:true});
    destination.scrollIntoView({block:'center',behavior:'instant'});
  }
  function previewShortcut(button) {
    const link = doc.createElement('a');
    link.href = '#local-file-preview-title';
    link.className = 'local-file-jump';
    link.dataset.openLocalPreview = '';
    link.textContent = '前往所选文件的预览';
    link.addEventListener('click', event => { if(!output.hidden) visit(event,title); });
    button.after(link);
  }
  backToChoice?.addEventListener('click',event=>visit(event,results.querySelector('button[aria-current="true"]')));
  function clearPreview() {
    loading?.abort(); loading = null; selected = null;
    view.querySelector('img')?.removeAttribute('src');
    view.replaceChildren();
    title.textContent = '';
    info.textContent = '';
    handoffText = null;
    for (const button of [send,sendB]) if (button) { button.hidden = true; button.disabled = true; }
    if (pairHelp) pairHelp.hidden = true;
    if (handoffStatus) handoffStatus.textContent = '';
    output.hidden = true;
    if (backToChoice) backToChoice.hidden = true;
    results.querySelector('[data-open-local-preview]')?.remove();
    results.querySelector('[aria-current="true"]')?.removeAttribute('aria-current');
  }
  function expandOverview(expanded) {
    overviewBody.hidden = !expanded; overviewToggle.setAttribute('aria-expanded', String(expanded));
  }
  function draw(scopeChanged = true) {
    const enabled = records.length > 0;
    const criteria = [search, kind, from, to, band, order];
    for (const input of criteria) input.disabled = !enabled;
    if (resetCriteria) {
      const active = enabled && criteria.some(input => input.value !== '');
      resetCriteria.disabled = !active;
      resetCriteria.hidden = !active;
    }
    clearButton.disabled = !chosen;
    if (duplicateRun) duplicateRun.disabled = records.length < 2 || Boolean(duplicateTask);
    const invalidDates = from.value && to.value && from.value > to.value;
    const matching = invalidDates ? [] : filterFiles(records, { query: search.value, kind: kind.value, from: from.value, to: to.value });
    const found = rankFiles(band.value ? matching.filter(r => matchFileSize(r.file.size, band.value)) : matching, order.value);
    if (scopeChanged) manifest.update(found);
    const showOverview = enabled && !invalidDates;
    overview.hidden = !showOverview;
    if (!showOverview) expandOverview(false);
    const summary = showOverview ? capacityReport(found, records.length, skipped) : null;
    headline.textContent = summary?.headline ?? '';
    if (report.value !== (summary?.text ?? '')) report.value = summary?.text ?? '';
    const lastPage = Math.max(0, Math.ceil(found.length / LIMITS.page) - 1);
    page = Math.min(page, lastPage);
    const start = page * LIMITS.page;
    q('status').textContent = statusOverride || (invalidDates ? '开始日期晚于结束日期。' :
      '匹配 ' + found.length + ' / ' + records.length + ' 个文件。' + (skipped ? ' 未显示 ' + skipped + ' 个路径无效或不支持的项目。' : ''));
    prev.disabled = !page;
    next.disabled = page >= lastPage;
    pageInfo.textContent = found.length ? (page + 1) + ' / ' + (lastPage + 1) + ' 页' : '';
    q('navigation').hidden = lastPage === 0;
    const nodes = doc.createDocumentFragment();
    for (const record of found.slice(start, start + LIMITS.page)) {
      const item = doc.createElement('li');
      const button = doc.createElement('button');
      button.type = 'button';
      button.className = 'button button-secondary local-file-item';
      if (selected === record) button.setAttribute('aria-current', 'true');
      const path = doc.createElement('span'); path.className = 'local-file-path'; path.textContent = record.path;
      const meta = doc.createElement('small');
      meta.textContent = (record.ext ? '.' + record.ext : '无扩展名') + ' · ' + (record.date || '日期未知') +
        ' · ' + record.file.size.toLocaleString('zh-CN') + ' 字节';
      button.append(path, meta);
      button.addEventListener('click', () => { void show(record, button); });
      item.append(button);
      if (selected === record && !output.hidden) previewShortcut(button);
      nodes.append(item);
    }
    results.replaceChildren(nodes);
    if (backToChoice) backToChoice.hidden = !results.querySelector('button[aria-current="true"]');
  }
  function resetFilters({collapseOverview = true} = {}) {
    search.value = ''; kind.value = ''; from.value = ''; to.value = ''; band.value = ''; order.value = ''; page = 0;
    if (collapseOverview) expandOverview(false);
  }
  function resetDuplicates(message = '') {
    duplicateCancelMessage = message;
    duplicateTask?.abort();
    if (duplicateRun) duplicateRun.disabled = records.length < 2 || Boolean(duplicateTask);
    if (duplicateCancel) duplicateCancel.disabled = true;
    if (duplicateStatus) duplicateStatus.textContent = message +
      (duplicateTask ? '等待上一次本地检查结束，再开始新检查。' : '');
    duplicateResults?.replaceChildren();
  }
  async function scanDuplicates() {
    if (!root.open || duplicateTask || records.length < 2) return;
    resetDuplicates();
    const plan = planDuplicateRead(records);
    const exclusions = [
      plan.onlySize ? plan.onlySize + ' 个大小没有可比较对象' : '',
      plan.large ? plan.large + ' 个超过单文件 16 MiB' : '',
      plan.ambiguous ? plan.ambiguous + ' 个路径重复、无法区分' : '',
      skipped ? skipped + ' 个路径无效或不支持' : ''
    ].filter(Boolean).join('；');
    const note = exclusions ? ' 未读取：' + exclusions + '。' : '';
    if (plan.refused) {
      duplicateStatus.textContent = '未读取任何文件：可比较文件 ' + plan.candidates.length +
        ' 个、共 ' + plan.bytes.toLocaleString('zh-CN') + ' 字节，超过 200 个或 96 MiB 上限。请重新选择更小范围。' + note;
      return;
    }
    if (!plan.candidates.length) {
      duplicateStatus.textContent = '没有可读取的同大小文件；未确认任何重复。' + note;
      return;
    }
    if (!globalThis.crypto?.subtle?.digest) {
      duplicateStatus.textContent = '当前浏览器不提供本机校验接口；没有读取文件。';
      return;
    }
    const task = new AbortController();
    duplicateTask = task;
    duplicateRun.disabled = true; duplicateCancel.disabled = false;
    duplicateStatus.textContent = '正在读取可比较文件 0 / ' + plan.candidates.length + '…';
    const active = () => duplicateTask === task && !task.signal.aborted && root.open;
    try {
      const result = await findExactDuplicates(plan.candidates, task.signal, readBlob, undefined, completed => {
        if (active() && (completed % 8 === 0 || completed === plan.candidates.length)) {
          duplicateStatus.textContent = '已检查文件 ' + completed + ' / ' + plan.candidates.length + '…';
        }
      });
      if (!active()) return;
      const nodes = doc.createDocumentFragment();
      for (const [i, group] of result.groups.entries()) {
        const item = doc.createElement('li');
        const title = doc.createElement('strong');
        title.textContent = '第 ' + (i + 1) + ' 组 · ' + group.paths.length + ' 份 · 每份 ' +
          group.size.toLocaleString('zh-CN') + ' 字节';
        const paths = doc.createElement('ul');
        for (const path of group.paths) {
          const entry = doc.createElement('li');
          entry.textContent = path;
          paths.append(entry);
        }
        item.append(title, paths);
        nodes.append(item);
      }
      duplicateResults.replaceChildren(nodes);
      duplicateStatus.textContent = '成功逐内容检查 ' + result.readCount + ' 个文件，确认 ' +
        result.groups.length + ' 组完全重复。' +
        (result.failed ? ' ' + result.failed + ' 个读取失败，没有纳入结果。' : '') + note;
      if (result.readCount) recordReceipt(result.failed ? 'file.duplicatesPartial' : 'file.duplicatesChecked');
    } catch {
      if (active()) duplicateStatus.textContent = '检查未完成，没有发布不完整的结果。';
    } finally {
      if (duplicateTask === task) {
        duplicateTask = null;
        duplicateRun.disabled = records.length < 2;
        duplicateCancel.disabled = true;
        if (task.signal.aborted) duplicateStatus.textContent = duplicateCancelMessage;
      }
    }
  }
  function clear() {
    indexTask?.abort(); indexTask = null;
    source.clear(); records = []; skipped = 0; chosen = false;
    resetDuplicates();
    dir.value = ''; list.value = '';
    clearPreview(); resetFilters();
    statusOverride = '未选择文件或文件夹。';
    draw();
  }
  async function show(record, button) {
    clearPreview();
    selected = record;
    button.setAttribute('aria-current', 'true');
    title.textContent = record.path; output.hidden = false;
    previewShortcut(button);
    if (backToChoice) backToChoice.hidden = false;
    if (record.kind === 'other') {
      info.textContent = ['heic','heif','avif','dng'].includes(record.ext) ?
        '此扩展名不支持图片预览，未读取内容。' + phonePhotoCopyHint :
        '此类型目前只显示文件信息，不读取内容。';
      return;
    }
    if (record.kind === 'image' && record.file.size > LIMITS.image) {
      info.textContent = '文件为 ' + record.file.size.toLocaleString('zh-CN') +
        ' 字节，超过 4 MiB。未读取内容或尺寸。' + phonePhotoCopyHint; return;
    }
    const task = new AbortController();
    loading = task;
    const active = () => loading === task && !task.signal.aborted && root.open;
    if (record.kind==='video') {
      const bytes=record.file.size.toLocaleString('zh-CN')+' 字节';
      if(!record.file.size || record.file.size>LIMITS.video){
        info.textContent=bytes+'。文件为空或超过 32 MiB，只显示文件信息；未读取视频。';return;
      }
      info.textContent=bytes+'。点下方按钮后，浏览器才读取该文件的视频属性，不播放视频或声音。';
      const inspect=doc.createElement('button'); inspect.type='button';inspect.className='button button-secondary';inspect.dataset.videoInspect='';
      inspect.textContent='读取此视频的属性（不播放）';view.append(inspect);
      inspect.addEventListener('click',async event=>{
        // Preserve keyboard focus during the asynchronous read. Unlike a native
        // disabled button, aria-disabled does not blur; explicitly guard all clicks.
        if(!event.isTrusted || !active() || inspect.getAttribute('aria-disabled')==='true' || !inspect.isConnected)return;
        inspect.setAttribute('aria-disabled','true');info.textContent=bytes+'。正在读取本地视频属性…';
        const result=await localVideoMetadata(doc,record.file,record.ext,task.signal);
        if(!active() || result.kind==='cancel')return;
        if(result.kind==='ok'){
          const seconds=result.duration<0.001?'不足 0.001':String(Number(result.duration.toFixed(3)));
          info.textContent='浏览器报告：时长 '+seconds+' 秒 · 显示尺寸 '+result.w+' × '+result.h+' 像素 · 文件 '+bytes+
            '。未播放，也未分析帧率、编码参数或内容；不代表整段可播放。';
        } else {
          inspect.removeAttribute('aria-disabled');
          const reason=result.kind==='format'?'文件头与受支持的 MP4/WebM 格式不符。':
            result.kind==='timeout'?'等待本地浏览器超时。':'浏览器未能读出完整的视频属性（可能是格式、编码、音频文件或损坏）。';
          info.textContent=bytes+'。'+reason+'时长和显示尺寸未验证，未播放。';
        }
      });return;
    }
    info.textContent = '正在本地读取…';
    try {
      if (record.kind === 'text') {
        const truncated = record.file.size > LIMITS.text;
        const bytes = await readBlob(record.file.slice(0, LIMITS.text), task.signal);
        if (!active()) return;
        const pre = doc.createElement('pre');
        const decoded = decodeText(bytes, truncated);
        pre.textContent = decoded || '（空文件）';
        info.textContent = truncated ? '仅显示前 64 KiB，原文件未修改。' : '按 UTF-8 纯文本显示，原文件未修改。';
        if (record.ext === 'csv' || record.ext === 'tsv') {
          renderDelimitedPreview(doc, view, decoded, record.ext, info, pre, truncated);
        } else {
          view.append(pre);
          if (record.ext === 'md' || record.ext === 'markdown') renderDocumentOutline(doc, view, pre, decoded, truncated);
        }
        recordReceipt('file.textPreview');
        if (send) {
          if (truncated || decoded.length > INPUT_LIMIT) {
            handoffStatus.textContent = '只能发送完整且不超过 50,000 个 UTF-16 单元的文本；不会发送截断版。';
          } else if (decoded) {
            handoffText = decoded;
            for (const button of [send,sendB]) if (button) { button.hidden = false; button.disabled = false; }
            if (pairHelp) pairHelp.hidden = false;
          }
        }
      } else {
        const bytes = await readBlob(record.file, task.signal);
        if (!active()) return;
        let why = '';
        const mime = rasterMime(new Uint8Array(bytes), record.ext, (w,h) => {
          const over = [];
          if (w > LIMITS.side || h > LIMITS.side) over.push('单边 4,096 像素');
          if (w*h > LIMITS.pixels) over.push('总计 800 万像素');
          why = '文件头标注 ' + w + ' × ' + h + '，超过' + over.join('和') + '上限。未解码图片。' + phonePhotoCopyHint;
        });
        if (!mime) { info.textContent = why || '图片格式与扩展名不符、不是支持的静态图片或文件无效；未解码图片。'; return; }
        const url = await readBlob(new Blob([bytes], { type: mime }), task.signal, 'url');
        if (!active()) return;
        const img = doc.createElement('img');
        img.alt = '所选图片的本地预览';
        img.addEventListener('load', () => {
          if (active()) {
            info.textContent = '本地预览 · ' + img.naturalWidth + ' × ' + img.naturalHeight;
            appendPhotoPlan(doc, view, img, task.signal, active);
            recordReceipt('file.imagePreview');
          }
        }, { once: true });
        img.addEventListener('error', () => {
          if (active()) { view.replaceChildren(); info.textContent = '浏览器无法打开这张图片。'; }
        }, { once: true });
        view.append(img);
        img.src = url;
      }
    } catch {
      if (active()) info.textContent = record.kind === 'text' ? '文件不是有效的 UTF-8 纯文本，或无法读取。' : '无法读取这张图片。';
    }
  }
  function pick(input) {
    manifest.reset();
    source.clear();
    input.value = '';
    source.set(input, true);
    input.click();
  }
  async function accept(input, relative) {
    if (!source.delete(input)) { input.value = ''; return; }
    const files = input.files;
    if (!files?.length) { input.value = ''; return; }
    indexTask?.abort(); indexTask = null;
    clearPreview(); resetFilters();
    chosen = true; records = []; skipped = 0; statusOverride = '';
    resetDuplicates();
    let task = null;
    try {
      if (files.length > LIMITS.items) throw indexError(); // before snapshot or metadata access
      if (files.length <= 160) {
        ({ records, skipped } = indexFiles(files, relative)); input.value = '';
      } else {
        const snapshot = Array.from(files); // File references only: do not release the actual picker late
        input.value = '';
        task = new AbortController(); indexTask = task;
        const active = () => indexTask === task && !task.signal.aborted && root.open;
        const message = n => '正在整理已选文件信息：' + n + ' / ' + snapshot.length +
          '。完成后显示全部结果，可点「清空文件范围」取消。';
        statusOverride = message(0); draw();
        const result = await indexFilesInSlices(snapshot, relative, task.signal, done => {
          if (active()) { statusOverride = message(done); q('status').textContent = statusOverride; }
        });
        if (!active()) return;
        records = result.records; skipped = result.skipped; statusOverride = '';
      }
    } catch (error) {
      if (task && (indexTask !== task || task.signal.aborted || !root.open)) return;
      input.value = '';
      statusOverride = error instanceof RangeError ? error.message : '无法读取所选文件的基本信息。';
    } finally {
      if (indexTask === task) indexTask = null;
    }
    draw();
  }
  for (const [input, relative] of [[dir, true], [list, false]]) {
    input.addEventListener('change', () => accept(input, relative));
    input.addEventListener('cancel', () => source.delete(input));
  }
  const dirSupported = 'webkitdirectory' in dir;
  q('pick-dir').disabled = !dirSupported;
  if (!dirSupported) q('support').hidden = false;
  q('pick-dir').addEventListener('click', () => pick(dir));
  q('pick-list').addEventListener('click', () => pick(list));
  overviewToggle.addEventListener('click', () => { if (!overview.hidden) expandOverview(overviewBody.hidden); });
  selectReport.addEventListener('click', () => {
    if (!overview.hidden && !overviewBody.hidden && report.value) { report.focus(); report.select(); }
  });
  resetCriteria?.addEventListener('click', () => {
    if (!root.open || resetCriteria.disabled || resetCriteria.hidden) return;
    // Scope/duplicates/drafts live independently of the filters. Clear only the
    // old preview just as a manual filter edit does; no reads and no new chooser.
    clearPreview();
    resetFilters({collapseOverview:false});
    draw();
    search.focus(); // the reset button is now hidden
  });
  for (const input of [search, kind, from, to, band, order]) input.addEventListener('input', () => {
    clearPreview(); page = 0; draw();
  });
  prev.addEventListener('click', () => { clearPreview(); page = Math.max(0, page - 1); draw(false); });
  next.addEventListener('click', () => { clearPreview(); page++; draw(false); });
  for (const [button,slot] of [[send,'a'],[sendB,'b']]) button?.addEventListener('click', event => {
    if (!event.isTrusted || !root.open || button.hidden || button.disabled || handoffText === null || !selected) return;
    const result = handoffLocalText(doc.getElementById('local-text'), handoffText, slot, selected.ext === 'csv' || selected.ext === 'tsv');
    handoffStatus.textContent = result.message;
    if (result.ok) recordReceipt('file.textHandoff');
  });
  root.addEventListener('toggle', () => { if (!root.open) clear(); });
  duplicateRun?.addEventListener('click', event => { if (event.isTrusted) void scanDuplicates(); });
  duplicateCancel?.addEventListener('click', () => resetDuplicates('已取消检查。'));
  clearButton.addEventListener('click', clear);
  doc.addEventListener('skypilot:stop', clear);
  doc.defaultView.addEventListener('pagehide', clear);
  draw();
}
const root = typeof document !== 'undefined' && document.querySelector('#local-files');
if (root) mountLocalFiles(root);
