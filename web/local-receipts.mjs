// Only fixed outcome codes may enter this tab's volatile activity summary.
// No user/asset data, identifiers, timestamps, persistence or transport.
const LIMIT = 12;
const LABELS = Object.freeze({
  'file.manifestDelivered': '文件清单已交给浏览器下载，未核实保存',
  'file.textPreview': '已显示所选本机文本预览',
  'file.imagePreview': '已显示所选本机图片预览',
  'file.imageExportDelivered': '图片副本已交给浏览器，未核实保存',
  'file.textHandoff': '已将所选文件的完整文本送到文本工具',
  'text.exportDelivered': '已将文本副本交给浏览器下载，未核实是否保存到磁盘',
  'text.processed': '已完成本机文本处理',
  'file.duplicatesChecked': '已完成所选范围内符合读取条件的重复检查',
  'file.duplicatesPartial': '重复检查已返回部分结果；部分文件读取失败',
  'browser.exportDelivered': '已将库存副本交给浏览器下载，未核实是否保存到磁盘',
  'desktop.startRequested': '已向系统发出应用启动请求，未核实窗口是否打开',
});
const host = typeof document !== 'undefined' ? document.getElementById('local-receipts') : null;
const rows = host?.querySelector('[data-receipt-rows]');
const empty = host?.querySelector('[data-receipt-empty]');
const codes = [];
function render() {
  if (!rows || !empty) return;
  const items = codes.map(code => {
    const item = host.ownerDocument.createElement('li');
    item.textContent = LABELS[code];
    return item;
  });
  rows.replaceChildren(...items);
  empty.hidden = items.length !== 0;
}
export function recordReceipt(code) {
  if (!rows || typeof code !== 'string' || !Object.hasOwn(LABELS, code)) return;
  codes.unshift(code);
  if (codes.length > LIMIT) codes.length = LIMIT;
  render();
}
function clear() {
  codes.length = 0;
  render();
}
host?.ownerDocument.addEventListener('skypilot:stop', clear);
host?.ownerDocument.defaultView?.addEventListener('pagehide', clear);
