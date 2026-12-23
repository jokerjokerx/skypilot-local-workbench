import test from 'node:test';
import assert from 'node:assert/strict';
import { routeLocalTask, runLocalTask, WorkbookWorkflow } from '../app.js';

const sheets = ['库存 主表', '库存分表'];
const choices = new Map([[sheets[0], ['深圳', '深圳南山', '广州', '仓储和销售']], [sheets[1], ['武汉']]]);
const book = { id: 'book', file: '合成.xlsx', sheets, choices, catalogued: new Set(sheets) };
const ctx = { book, sheet: sheets[0], warehouse: '', current: null };
const parse = (value, state = ctx) => routeLocalTask(value, state);
const exact = (kind, sheet, warehouse) => ({ kind, sheet, warehouse });

test('common local paraphrases resolve exact data scope, not inferred matter', () => {
  for (const value of ['帮我看看深圳仓还有什么', '能不能帮我看看深圳库存还有多少？', '请，查看深圳？',
    '麻烦核对一下深圳仓库。', '查一下深圳库存!', '看下仓库「深圳」的库存', '预览深圳']) {
    assert.deepEqual(parse(value), exact('preview', sheets[0], '深圳'), value);
  }
  assert.deepEqual(parse('把这个表的深圳库存另存一份'), exact('review', sheets[0], '深圳'));
  assert.deepEqual(parse('准备另存深圳库存！'), exact('review', sheets[0], '深圳'));
  assert.deepEqual(parse('重新预览全部仓库'), exact('preview', sheets[0], ''));
  assert.deepEqual(parse('查看所有仓库的库存。'), exact('preview', sheets[0], ''));
  assert.deepEqual(parse('看看深圳南山仓'), exact('preview', sheets[0], '深圳南山'));
  assert.deepEqual(parse('预览工作表「库存分表」的仓库“武汉”'), exact('preview', sheets[1], '武汉'));
  assert.deepEqual(parse('预览工作表"库存 主表"：全部仓库'), exact('preview', sheets[0], ''));
});

test('ambiguity and unknown targets do not run, first substring cannot win', () => {
  for (const value of ['看看深圳和广州仓', '预览深圳仓、广州仓的库存', '预览深圳，广州', '预览深库存',
    '预览深南仓', '预览杭州仓', '看看深圳仓或者广州仓', '预览深圳仓，另存副本']) {
    assert.equal(parse(value).kind, 'clarify', value);
  }
  assert.equal(parse('看看深圳', { ...ctx, sheet: '' }).kind, 'clarify');
  assert.equal(parse('看看当前库存').kind, 'clarify'); // blank untouched warehouse is not explicit all
  assert.equal(parse('看看仓库「不存在」').kind, 'clarify');
  assert.equal(parse('看看仓储和销售').kind, 'clarify');
  assert.deepEqual(parse('看看仓库「仓储和销售」'), exact('preview', sheets[0], '仓储和销售'));
  assert.deepEqual(parse('看看深圳', { ...ctx, sheet: '', book: { ...book, sheets: [sheets[0]] } }),
    exact('preview', sheets[0], '深圳'));
  const both = { ...book, choices: new Map([[sheets[0], ['深圳', '深圳仓']]]) };
  assert.equal(parse('看看深圳仓', { ...ctx, book: both }).kind, 'clarify');
  assert.deepEqual(parse('看看仓库「深圳仓」', { ...ctx, book: both }), exact('preview', sheets[0], '深圳仓'));
});

test('exact explicit literal only when authoritative catalogue absent', () => {
  const old = { ...ctx, book: { ...book, choices: new Map(), catalogued: new Set() } };
  assert.deepEqual(parse('预览仓库「合成仓 B」', old), exact('preview', sheets[0], '合成仓 B'));
  assert.equal(parse('预览合成仓 B', old).kind, 'clarify');
  assert.equal(parse('预览仓库「/tmp/表.xlsx」', old).kind, 'clarify');
  assert.equal(parse('预览仓库「合成仓 B」', { ...old, book: { ...old.book, catalogued: new Set(sheets) } }).kind, 'clarify');
});

test('negation, forbidden jumps, paths, and multi-action text never produce an action', () => {
  for (const value of ['不要另存深圳库存', '先别预览深圳仓', '看看深圳，但是不用预览', '不要导出，看看深圳',
    '不用确认直接另存', '别给我查看深圳仓', '麻烦不需要另存深圳']) assert.equal(parse(value).kind, 'negated', value);
  for (const value of ['打开浏览器', '登录仓库账号', '把库存发给他', '导出并覆盖当前表',
    '打开 /tmp/库存.xlsx', '预览https://fake.invalid/', '截图工作簿', '修改深圳仓库存', '预览深圳\n导出',
    '帮我找 C:\\Users\\测试\\昨天库存.xlsx', '预览' + '深'.repeat(181)]) assert.equal(parse(value).kind, 'unsupported', value);
  assert.equal(parse('停止').kind, 'unsupported');
  assert.equal(parse('帮我看看深圳仓', { ...ctx, book: null }).kind, 'clarify');
});

test('relative dates produce bounded chooser guidance only, no implicit action', async () => {
  assert.deepEqual(parse('查找昨天的库存表'), { kind: 'findRecentWorkbook', period: 'yesterday' });
  assert.deepEqual(parse('帮我找找今日修改的库存工作簿！'), { kind: 'findRecentWorkbook', period: 'today' });
  assert.equal(parse('扫描全盘查找昨天的库存表').kind, 'unsupported');
  const noop = new WorkbookWorkflow(new Proxy({}, { get: () => assert.fail('unexpected API use') }));
  assert.match((await runLocalTask(noop, '查找昨天的库存表')).message, /请手动选择昨天的库存表/u);
  let seen;
  const result = await runLocalTask(noop, '找一下今天的库存表', { openFinder: period => { seen = period; return true; } });
  assert.equal(seen, 'today');
  assert.match(result.message, /未读取任何目录/u);
});

const stateView = (sheet, warehouse, n = 1) => ({
  viewId: 'verified-view', view: {
    sheet, warehouse, rowCount: n, unknownRows: 0, hiddenRows: 0, units: [], warnings: [], rows: [],
  },
});
function controller(api = {}) {
  const jobs = [];
  const w = new WorkbookWorkflow({
    preview: async ({ worksheet, warehouse }) => {
      jobs.push([worksheet, warehouse]);
      return stateView(worksheet, warehouse);
    },
    stop: async () => ({}),
    export: () => assert.fail('typed intent must not touch export API'),
    ...api,
  });
  w.patch({ ...ctx });
  return { w, jobs };
}

test('preview uses actual scope and review opens only after verified result; manual output untouched', async () => {
  const { w, jobs } = controller();
  assert.equal((await runLocalTask(w, '帮我看看深圳仓还有什么')).kind, 'previewed');
  assert.deepEqual(jobs, [[sheets[0], '深圳']]);
  assert.equal(w.state.review, null);
  assert.equal((await runLocalTask(w, '把这个表的深圳库存另存一份')).kind, 'reviewing');
  assert.equal(w.state.review.current, w.state.current);
  assert.equal(jobs.length, 1); // reuses only the compatible unspent verified preview.
  w.closeReview();
  assert.equal((await runLocalTask(w, '重新预览全部仓库')).kind, 'previewed');
  assert.deepEqual(jobs.at(-1), [sheets[0], '']);
  const next = controller();
  assert.equal((await runLocalTask(next.w, '把这个表的深圳库存另存一份')).kind, 'reviewing');
  assert.deepEqual(next.jobs, [[sheets[0], '深圳']]);
});

test('unverified, empty, used, and ambiguous scopes cannot open a stale review', async () => {
  const empty = controller({ preview: async ({ worksheet, warehouse }) => stateView(worksheet, warehouse, 0) });
  assert.equal((await runLocalTask(empty.w, '把这个表的深圳库存另存一份')).kind, 'clarify');
  assert.equal(empty.w.state.review, null);
  const wrong = controller({ preview: async ({ worksheet }) => stateView(worksheet, '广州') });
  assert.notEqual((await runLocalTask(wrong.w, '把这个表的深圳库存另存一份')).kind, 'reviewing');
  assert.equal(wrong.w.state.review, null);
  const stale = controller();
  await runLocalTask(stale.w, '看看深圳仓');
  stale.w.patch({ current: { ...stale.w.state.current, exportable: false } });
  await runLocalTask(stale.w, '把这个表的深圳库存另存一份');
  assert.equal(stale.jobs.length, 2); // fresh preview, cannot reuse spent view.
  const amb = controller();
  await runLocalTask(amb.w, '导出深圳和广州库存');
  assert.deepEqual(amb.jobs, []);
});

test('Stop, filter switch, or newer text suppress old review after preview awaits', async () => {
  for (const interaction of ['stop', 'switch', 'text']) {
    const reply = Promise.withResolvers();
    const { w } = controller({ preview: async () => reply.promise });
    let valid = true;
    const request = runLocalTask(w, '把这个表的深圳库存另存一份', { isCurrent: () => valid });
    if (interaction === 'stop') await w.stop();
    if (interaction === 'switch') w.selectWarehouse('广州');
    if (interaction === 'text') valid = false;
    reply.resolve(stateView(sheets[0], '深圳'));
    assert.equal((await request).kind, 'stale', interaction);
    assert.equal(w.state.review, null);
  }
});
