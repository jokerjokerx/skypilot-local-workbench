import { test } from 'node:test';
import assert from 'node:assert/strict';
import { processLocalText as run } from '../local-text.mjs';

test('exact dedup preserves the first occurrence and distinguishes case/space', () => {
  assert.deepEqual(run('unique','原文\r\n原文\r Test \rtest\rTest\r\n\r\n'), {
    text:'原文\n Test \ntest\nTest\n\n',status:'输入 6 行；移除 1 个重复行。'
  });
  assert.equal(run('unique',run('unique','A\n\n\n').text).text,'A\n\n');
});
test('tidy preserves tabs within the text and does not rewrite markup', () => {
  assert.equal(run('tidy','　alpha\tbeta \n   \n <b>原文</b> ').text,'alpha\tbeta\n<b>原文</b>');
});
test('statistics count Unicode code points and a final terminator correctly', () => {
  assert.equal(run('count','🤖\r\n\u0301\n\n').text,'Unicode 码点（含换行）：6\n逻辑行数：3\n空白行数：1');
  assert.equal(run('count','\n').text,'Unicode 码点（含换行）：1\n逻辑行数：1\n空白行数：1');
  assert.equal(run('count','').text,'Unicode 码点（含换行）：0\n逻辑行数：0\n空白行数：0');
});
test('compare reports multiset differences, distinguishing whitespace and duplicate counts', () => {
  assert.equal(run('compare','A\nA\nB\nC ','B\nA\n\tD\nC').text,
    'B 较 A 新增 2 行、减少 2 行（忽略重排）。\n−1 × "A"\n−1 × "C "\n+1 × "\\tD"\n+1 × "C"');
  assert.equal(run('compare','A\nB','B\rA\r').status,'B 较 A 新增 0 行、减少 0 行（忽略重排）。');
});
test('compare against empty input is supported', () => {
  assert.equal(run('compare','','something').text,'B 较 A 新增 1 行、减少 0 行（忽略重排）。\n+1 × "something"');
});
test('bounded processing rejects either oversize field; empty tidy has empty result', () => {
  assert.throws(() => run('tidy','x'.repeat(50_001)), RangeError);
  assert.throws(() => run('compare','test','x'.repeat(50_001)), RangeError);
  assert.equal(run('unique','x'.repeat(50_000)).text.length,50000);
  assert.equal(run('tidy','\u3000\n\t').text,'');
});
