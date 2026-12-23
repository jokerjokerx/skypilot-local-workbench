import test from 'node:test';
import assert from 'node:assert/strict';
import { WorkbookWorkflow, makeApi, loopback } from '../app.js';

const file = new File(['fixture'], '仅供测试.xlsx');
const book = { ok: true, bookId: 'b-1', filename: file.name, sheets: ['一号表', '二号表'],
  warehousesBySheet: { '一号表': ['甲仓', '未出现在预览里的仓'], '二号表': ['乙仓'] } };
const view = (sheet = '一号表', warehouse = '甲仓', n = 1) => ({
  ok: true, viewId: 'v-1', view: { sheet, warehouse, rowCount: n, unknownRows: n, hiddenRows: 0, units: [], rows:
    n ? [{ sourceRow: 4, warehouse, product: '合成商品', unit: '箱', quantity: null, note: '' }] : [], warnings: [] },
});
const defer = () => Promise.withResolvers();
const blob = new Blob([Buffer.from([80, 75, 3, 4])]);
const api = (extra = {}) => ({
  import: async () => book,
  preview: async () => view(),
  export: async () => blob,
  clear: async () => ({ ok: true }),
  revokeView: async () => ({ ok: true }),
  stop: async () => ({ ok: true }),
  ...extra,
});
async function choose(w) {
  await w.import(file);
  w.selectSheet('一号表');
  w.selectWarehouse('甲仓');
}

test('requires file and exact worksheet; supplies complete warehouse options', async () => {
  const w = new WorkbookWorkflow(api());
  await w.import(new File(['x'], 'not-excel.txt'));
  assert.equal(w.state.book, null);
  await w.import(file);
  w.selectSheet('猜的工作表');
  assert.equal(w.state.sheet, '');
  w.selectSheet('一号表');
  assert.deepEqual(w.state.suggestions, ['甲仓', '未出现在预览里的仓']);
  w.selectSheet('二号表');
  assert.deepEqual(w.state.suggestions, ['乙仓']);
});
test('one explicit review required, no duplicate while pending', async () => {
  const exportReply = defer();
  let calls = 0, downloads = 0;
  const w = new WorkbookWorkflow(api({ export: ({ bookId, viewId }) => {
    assert.deepEqual([bookId, viewId], ['b-1', 'v-1']);
    calls++;
    return exportReply.promise;
  } }));
  await choose(w);
  await w.preview();
  assert.equal(await w.download(() => { throw new Error(); }), false);
  w.review();
  const pending = w.download((bytes, name) => {
    assert.equal(bytes, blob);
    assert.equal(name, 'SkyPilot-库存结果.xlsx');
    downloads++;
  });
  assert.equal(await w.download(() => { throw new Error(); }), false);
  exportReply.resolve(blob);
  assert.equal(await pending, true);
  assert.deepEqual([calls, downloads, w.state.review], [1, 1, null]);
  w.review();
  assert.equal(w.state.review, null);
  await w.preview();
  w.review();
  assert.ok(w.state.review);
});
test('review cancel makes late export response inert', async () => {
  const reply = defer();
  let signal;
  const w = new WorkbookWorkflow(api({ export: (_, sig) => { signal = sig; return reply.promise; } }));
  await choose(w); await w.preview(); w.review();
  const pending = w.download(() => assert.fail('unexpected download'));
  w.closeReview();
  assert.equal(signal.aborted, true);
  reply.resolve(blob);
  assert.equal(await pending, false);
  assert.equal(w.state.current.id, 'v-1');
  assert.equal(w.state.current.exportable, false);
});
test('Stop clears current state immediately and ignores a late export', async () => {
  const reply = defer(), stopped = defer();
  const w = new WorkbookWorkflow(api({ export: () => reply.promise, stop: () => stopped.promise }));
  await choose(w); await w.preview(); w.review();
  const pending = w.download(() => assert.fail('unexpected download'));
  const stopping = w.stop();
  assert.deepEqual([w.state.book, w.state.current, w.state.review, w.state.sheet, w.state.warehouse],
    [null, null, null, '', '']);
  await w.import(file);
  assert.equal(w.state.book, null);
  reply.resolve(blob);
  assert.equal(await pending, false);
  stopped.resolve({ ok: true });
  await stopping;
  assert.equal(w.blocked, false);
});
test('stale preview after filter change cannot appear or export', async () => {
  const reply = defer();
  const w = new WorkbookWorkflow(api({ preview: (_, signal) => {
    signal.addEventListener('abort', () => reply.resolve(view()), { once: true });
    return reply.promise;
  } }));
  await choose(w);
  const earlier = w.preview();
  w.selectWarehouse('乙仓');
  await earlier;
  assert.equal(w.state.current, null);
  w.review();
  assert.equal(w.state.review, null);
});
test('reject mismatched worksheet or empty results at the export boundary', async () => {
  let result = view('二号表');
  const w = new WorkbookWorkflow(api({ preview: async () => result }));
  await choose(w);
  await w.preview();
  assert.equal(w.state.error, true);
  result = view('一号表', '甲仓', 0);
  await w.preview();
  assert.equal(w.state.current.view.rowCount, 0);
  w.review();
  assert.equal(w.state.review, null);
});
test('failed server Stop keeps new uploads blocked until separately re-confirmed', async () => {
  let tries = 0;
  const w = new WorkbookWorkflow(api({ stop: async () => { if (tries++ === 0) throw Error('fake'); } }));
  await choose(w);
  await w.stop();
  assert.equal(w.blocked, true);
  assert.equal(w.state.book, null);
  await w.import(file);
  assert.equal(w.state.book, null);
  await w.stop();
  assert.equal(w.blocked, false);
});
test('transport posts raw file/relative JSON under same origin; non-XLSX response rejects', async () => {
  const sent = [];
  const client = makeApi('test-session', async (path, opts) => {
    sent.push([path, opts]);
    return new Response(JSON.stringify({ ok: true }), { headers: { 'Content-Type': 'application/json' } });
  });
  await client.import(file);
  await client.preview({ bookId: 'b-1', worksheet: '一号表', warehouse: '' });
  await assert.rejects(client.export({ bookId: 'b-1', viewId: 'v-1' }), /XLSX/);
  await client.stop();
  assert.deepEqual(sent.map(([path]) => path), [
    '/api/workbook/import', '/api/workbook/preview', '/api/workbook/export', '/api/stop',
  ]);
  assert.ok(sent.every(([, o]) => o.mode === 'same-origin' && o.cache === 'no-store' &&
    o.redirect === 'error' && o.headers['X-SkyPilot-Session'] === 'test-session'));
  assert.equal(sent[0][1].body, file);
  assert.equal(decodeURIComponent(sent[0][1].headers['X-SkyPilot-Filename']), file.name);
  assert.equal(loopback('example.test'), false);
  assert.equal(loopback('127.0.0.1'), true);
});
