import test from 'node:test';
import assert from 'node:assert/strict';
import { parseDelimitedPreview as parse, decodeText } from '../local-files.mjs';
const vals = s => s.rows.map(row => row.map(c => c.text));
test('records, not physical lines: escaped quotes, UTF-8, embedded CR/LF and empty fields', () => {
  const raw = '名称,备注,数量\r\n"茶,叶","第1行\r\n第2行：""好""",007\r\n,,""\r\n';
  const result = parse(raw, ',');
  assert.equal(result.count, 3);
  assert.deepEqual(vals(result), [['名称','备注','数量'], ['茶,叶','第1行\r\n第2行："好"','007'],['','','']]);
  assert.equal(result.uneven, 0);
});
test('empty file vs blank records, uneven rows, dangling separator and line-ending dialects', () => {
  assert.deepEqual(vals(parse('', ',')), []);
  assert.deepEqual(vals(parse('\n', ',')), [['']]);
  assert.deepEqual(vals(parse('\r\n\r\n', ',')), [[''],['']]);
  const v = parse('a,b\r,,,,\n\nX,', ',');
  assert.deepEqual(vals(v), [['a','b'],['','','','',''],[''],['X','']]);
  assert.equal(v.maxWidth, 5); assert.equal(v.uneven, 2);
});
test('complete BOM decoded UTF8; delimiter is specified by caller, not sniffed', () => {
  const text = decodeText(new TextEncoder().encode('\ufeffx\ty\r\n"a\tb"\t0'), false);
  assert.deepEqual(vals(parse(text,'\t')), [['x','y'],['a\tb','0']]);
  assert.deepEqual(vals(parse('A;B\n1;02',',')),[['A;B'],['1;02']]);
  assert.throws(() => parse('1;2',';'), TypeError);
});
test('invalid quotes are reported with logical location and no partial table', () => {
 for (const [text, record, column] of [
   ['a,"open',1,2], ['ok\nx""',2,1], ['"a\n" ,"b"',1,1],
   ['""X,4',1,1], ['a\r\n0, r"\r\n',2,2], ['"a""',1,1],
   [Array(42).fill('a,b').join('\n')+'\n,"x',43,2],
   [Array(13).fill('x').join(',')+',b"x',1,14],
 ]) assert.deepEqual(parse(text,','), {ok:false, record, column});
});
test('width/depth cap only affects visible grid, record count, irregularity and syntax still exact', () => {
 const grid = Array.from({length:49}, (_,i) => Array.from({length:i===44?19:14},(_,j)=>`${i}:${j}`).join(',')).join('\n');
 const v = parse(grid, ',');
 assert.equal(v.count,49); assert.equal(v.maxWidth,19);assert.equal(v.uneven,1);
 assert.equal(v.rows.length,40); assert.equal(v.rows[39].length,12);assert.equal(v.rows[39][11].text,'39:11');
 assert.equal(parse('x'.repeat(65536),',').rows[0][0].text.length,160);
 assert.throws(() => parse('x'.repeat(65537),','),RangeError);
});
test('bounded field clipping by Unicode code point, no partial surrogate or evaluated fields', () => {
 const txt='🌿'.repeat(160)+'X', v=parse('=1+1,'+txt+',<script>,https://not-a-link.invalid,001',',');
 assert.deepEqual(vals(v)[0],['=1+1','🌿'.repeat(160),'<script>','https://not-a-link.invalid','001']);
 assert.equal(v.clipped,1); assert.equal(v.rows[0][1].clipped,true);
});
test('many empty fields and bare blank records have bounded preview and exact counts', () => {
 const a=parse(','.repeat(65536),','); assert.equal(a.maxWidth,65537); assert.equal(a.rows[0].length,12);
 const b=parse('\n'.repeat(65536),','); assert.equal(b.count,65536); assert.equal(b.rows.length,40);
});
test('seeded independently encoded round trips, comma and tab with non-uniform rows', () => {
 let seed=5284993;
 const rand=n=>(seed=(Math.imul(seed,1664525)+1013904223)>>>0)%n;
 const atoms=['001','中文',' ','\r','\n','A','\t',',','🌿','"','<','>', '=B2','\u0301'];
 for (let k=0;k<600;k++) {
   const sep=k%2?',':'\t', end=k%3===0?'\r':'\r\n';
   const data=Array.from({length:rand(8)+1},()=>Array.from({length:rand(8)+1},()=>Array.from({length:rand(7)},()=>atoms[rand(atoms.length)]).join('')));
   const quote=s=>'"'+s.split('"').join('""')+'"';
   const raw=data.map(r=>r.map(f=>/[",\t\n\r]/u.test(f)||!f.length||rand(3)===1?quote(f):f).join(sep)).join(end)+(k%3?end:'');
   const p=parse(raw,sep);
   assert.equal(p.ok,true); assert.deepEqual(vals(p),data);
 }
});
