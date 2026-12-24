import test from 'node:test';
import assert from 'node:assert/strict';
import {decodeNote,assembleExcerpts,lineExcerpt} from '../web/core-document.mjs';
import {routeGoal} from '../web/core-guided.mjs';
const bytes=x=>new TextEncoder().encode(x);
const fails=(name,b,err)=>test(name,()=>assert.throws(()=>decodeNote(b),new RegExp(err)));
test('BOM and mixed newline styles canonicalize, whitespace and emoji preserved',()=>assert.equal(decodeNote(bytes('\ufeff# 会面\r\n  🌱\r尾\n')),'# 会面\n  🌱\n尾\n'));
test('links/HTML/code stay literal, surrounding characters not altered',()=>{const s='<img src="https://example.invalid/no"> [x](no) `test`';assert.equal(decodeNote(bytes(s)),s)});
test('30,000 UTF-16-unit exact limit accepts supplementary plane chars',()=>assert.equal(decodeNote(bytes('🌱'.repeat(15000))).length,30000));
fails('31k-unit notes reject without truncation',bytes('🌱'.repeat(15000)+'Z'),'note_length');
fails('zero bytes reject',new Uint8Array(),'note_size');
fails('over 128 KiB reject before decoding',new Uint8Array(131073),'note_size');
fails('reject UTF-16 LE file',Uint8Array.of(255,254,97,0),'note_encoding');
fails('reject non-canonical UTF-8',Uint8Array.of(0xc0,0xaf),'note_encoding');
fails('reject incomplete final codepoint',Uint8Array.of(65,0xf0,0x9f,0x98),'note_encoding');
fails('embedded NUL',bytes('A\0B'),'note_controls');
fails('direction override',bytes('A\u202eB'),'note_controls');
fails('in-band or second BOM',bytes('\ufeff\ufeffhello'),'note_controls');
fails('nonempty blank note',bytes(' \r\n\t'),'note_empty');
test('three excerpts retain order, identical selections and exact edges',()=>assert.equal(assembleExcerpts([' A ','B',' A ']),'【摘录 1】\n A \n\n【摘录 2】\nB\n\n【摘录 3】\n A '));
test('empty or fourth clip, blank clip, bad type/control/half-emoji return no composite',()=>{
 for(const a of [[],['a','b','c','d'],['a',' '],null,['a',null],['\uD800'],['\u0001']])assert.equal(assembleExcerpts(a),null)});
test('mandatory numbering and separator count toward exact UTF-16 total',()=>{
 const prefix=assembleExcerpts(['X','Y']).length-2; const middle='m'.repeat(8000-prefix-2);
 assert.equal(assembleExcerpts([middle,'🌱']).length,8000);assert.equal(assembleExcerpts([middle+'x','🌱']),null)});
test('excerpt line avoids excluded surrounding notes',()=>{const s=decodeNote(bytes('Private\r\nIncluded\r\nPrivate'));assert.equal(assembleExcerpts([lineExcerpt(s,'2','2').text]),'【摘录 1】\nIncluded')});
test('daily example and literal extensions route to supported local reader only',()=>{
 assert.deepEqual(routeGoal('把几份笔记整理成交班稿').steps,['document','draft']);
 for(const t of ['读取 Markdown','打开计划.md','读取 TXT'])assert.deepEqual(routeGoal(t).steps,['document']);
 assert.equal(routeGoal('把几份笔记整理并自动发送邮件').kind,'unsupported')});
