import test from 'node:test';
import assert from 'node:assert/strict';
import {locateQuote} from '../web/quote-locator.mjs';
const expect=(s,q,status,matchCount,ranges)=>assert.deepEqual(locateQuote(s,q),{status,matchCount,ranges});
test('unique literal Chinese match returns half-open offsets in the submitted excerpt',()=>expect('午休。周五拟交付；周一已确认。','周五拟交付','unique',1,[[3,8]]));
test('not present; do not infer a proposition from claims sharing words',()=>expect('周五拟交付。','周五已交付','missing',0,[]));
test('identical quote in two places is ambiguous rather than a first hit',()=>expect('同意\n同意','同意','ambiguous',2,[[0,2],[3,5]]));
test('overlapping occurrences count separately',()=>expect('aaaa','aa','ambiguous',3,[[0,2],[1,3],[2,4]]));
test('all hits counted, only first five returned, no early uniqueness',()=>expect('a'.repeat(8000),'a','ambiguous',8000,[[0,1],[1,2],[2,3],[3,4],[4,5]]));
test('astral symbol expressed in UTF-16 offsets, including final character',()=>expect('甲😀乙🚀','🚀','unique',1,[[4,6]]));
test('only exact decomposed form matches, no normalization',()=>{expect('cafe\u0301','e\u0301','unique',1,[[3,5]]);expect('cafe\u0301','é','missing',0,[])});
test('ZWJ emoji is preserved',()=>expect('a👩‍💻b','👩‍💻','unique',1,[[1,6]]));
test('case, width and newline spelling never normalized',()=>{expect('ABC','abc','missing',0,[]);expect('Ｆ','F','missing',0,[]);expect('A\r\nB','A\nB','missing',0,[]);expect('A\r\nB','A\r\nB','unique',1,[[0,4]])});
test('keep surrounding whitespace of nonblank quotes',()=>{expect('a X b',' X ','unique',1,[[1,4]]);expect('X',' X ','missing',0,[])});
test('source bounds and invalid type, no implicit toString or text from an external object',()=>{for(const s of [null,undefined,4,[],{toString(){throw Error('no coercion')}},'', ' \t\n','a'.repeat(8001)])expect(s,'a','invalid',0,[])});
test('quote bounds, blank and wrong type result in invalid',()=>{for(const q of [null,undefined,[],7,'','　\r\n','q'.repeat(401)])expect('abc',q,'invalid',0,[])});
test('surrogate errors rejected in either input, never split a valid pair',()=>{for(const v of ['\ud83d','\udc96','z\ud83d!','\udc96\ud83d']){expect(v,'z','invalid',0,[]);expect('😀',v,'invalid',0,[])}});
test('400 UTF-16 limit, not 400 code points',()=>{const q='💾'.repeat(200);expect('X'+q,q,'unique',1,[[1,401]]);expect('X'+q,q+'Y','invalid',0,[])});
test('exact input limit including last position',()=>expect('x'.repeat(7999)+'Q','Q','unique',1,[[7999,8000]]));
test('no escape-following, markup, evaluation or source echo in returned data',()=>{const q='https://example.invalid/a?x=<tag>';const out=locateQuote(q,q);assert.deepEqual(out,{status:'unique',matchCount:1,ranges:[[0,q.length]]});assert.ok(!JSON.stringify(out).includes('example.invalid'))});
test('each result is independent and invalid input is fail-closed',()=>{const a=locateQuote('aba','a');a.ranges.pop();expect('aba','a','ambiguous',2,[[0,1],[2,3]]);expect('',null,'invalid',0,[])});
test('only the supplied excerpt is considered; canary cannot transfer across independent calls',()=>{locateQuote('秘密哨兵','秘密');expect('公开选段','秘密','missing',0,[])});
test('literal regex symbols and zero-width joiner are never treated as a search expression',()=>{expect('A.*B A1B','.*','unique',1,[[1,3]]);expect('A\u200dB','AB','missing',0,[])});

test('purely invisible quote is not usable evidence; controls inside otherwise meaningful literal are not changed',()=>{for(const q of ['\u200b','\u200d','\0'])expect('A'+q+'B',q,'invalid',0,[]);expect('A\tB','A\tB','unique',1,[[0,3]])});
test('bounded seeded differential with independent slice oracle incl overlap',()=>{
 const t=['a','a','甲','🍄','e\u0301','A',' '];let seed=0x536b7950;
 const next=n=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed%n};
 for(let i=0;i<300;i++){
   const s=Array.from({length:1+next(32)},()=>t[next(t.length)]).join('')+'Z';
   const q=Array.from({length:1+next(4)},()=>t[next(t.length)]).join('');
   if(!/\S/u.test(q))continue;
   const hits=[]; for(let j=0;j+q.length<=s.length;j++){if(s.slice(j,j+q.length)===q)hits.push([j,j+q.length]);}
   expect(s,q,hits.length===0?'missing':hits.length===1?'unique':'ambiguous',hits.length,hits.slice(0,5));
 }
});
