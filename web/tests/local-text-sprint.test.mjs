import test from 'node:test';
import assert from 'node:assert/strict';
import { processLocalText as run } from '../local-text.mjs';

test('pretty JSON only changes layout, never number lexemes, duplicate names, string escapes, or key order',()=>{
  const raw=String.raw` {"2":1e999,"01":-0,"2":9007199254740993,"s":"a\"b\\c\/\u0041 , : {} [ ]","列表":[true,null,{},[]]} `;
  const expected=String.raw`{
  "2": 1e999,
  "01": -0,
  "2": 9007199254740993,
  "s": "a\"b\\c\/\u0041 , : {} [ ]",
  "列表": [
    true,
    null,
    {},
    []
  ]
}`;
  assert.equal(run('jsonformat',raw).text,expected);
  assert.equal(run('jsonformat',expected).text,expected);
  for (const s of ['[]','{}','""','-0','1.0000e-003','false','null','"x  y"'])assert.equal(run('jsonformat',' \t'+s+' \n').text,s);
});
test('invalid JSON and excessive nesting/expanded output fail clearly, not partially',()=>{
  for (const s of ['', ' ', '{"privateMarker":1,}', "'x'", '[true,//x\nfalse]', '[01]', '[NaN]','[1,]']) {
    assert.throws(()=>run('jsonformat',s),e=>e instanceof RangeError && /JSON/.test(e.message)&&!e.message.includes('privateMarker'));
  }
  assert.throws(()=>run('jsonformat','['.repeat(65)+'0'+']'.repeat(65)),/64/);
  assert.throws(()=>run('jsonformat','['.repeat(64)+'0,'.repeat(7000)+'0'+']'.repeat(64)),/250,000/);
  assert.throws(()=>run('jsonformat','1'.repeat(50001)),/50,000/);
  assert.equal(run('jsonformat','{"__proto__":1,"constructor":2}').text,'{\n  "__proto__": 1,\n  "constructor": 2\n}');
});
test('ordered diff reports exact positions, duplicate moves and final newline separately',()=>{
  const r=run('ordered','A\nB\nA\n尾\n','B\nA\nA\n尾');
  assert.match(r.status,/新增 1 行、减少 1 行/);
  assert.match(r.text,/− A1 "A"/);
  assert.match(r.text,/\+ B2 "A"/);
  assert.match(r.text,/末尾换行：A 有，B 无/);
  assert.match(run('ordered','相同\r\n','相同\n').status,/一致/);
  assert.match(run('ordered','x\n','x').text,/末尾换行/);
  assert.match(run('ordered','','\n').text,/\+ B1 ""/);
  assert.match(run('ordered','甲\r\n \n\t\n','甲\n\t\r\n').text,/− A2 " "/);
});
const alphabet=['苹果','', 'A','A\t','😊','【字】'];
let seed=0x9697130;const pick=n=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)>>>8)%n;
function rows(n){return Array.from({length:n},()=>alphabet[pick(alphabet.length)])}
const raw=a=>a.length?a.join('\n')+'\n':'';
function oracle(a,b){let d=Array.from({length:a.length+1},()=>Array(b.length+1).fill(0));for(let i=1;i<=a.length;i++)for(let j=1;j<=b.length;j++)d[i][j]=a[i-1]===b[j-1]?d[i-1][j-1]+1:Math.max(d[i-1][j],d[i][j-1]);return d.at(-1).at(-1);}
test('400 seeded cases: independent edit reconstruction and minimal insertion/deletion counts',()=>{
  for(let k=0;k<400;k++){
    const a=rows(pick(18)), b=rows(pick(18)), res=run('ordered',raw(a),raw(b)), removed=new Set,added=new Set;
    for(const x of res.text.split('\n')){
      const m=/^(− A|\+ B)(\d+) (.*)$/.exec(x); if(!m)continue;
      const del=m[1]==='− A', idx=Number(m[2])-1, set=del?removed:added;
      assert.equal(JSON.parse(m[3]),(del?a:b)[idx]);assert.ok(!set.has(idx));set.add(idx);
    }
    assert.deepEqual(a.filter((_,i)=>!removed.has(i)),b.filter((_,i)=>!added.has(i)));
    assert.equal(removed.size+added.size,a.length+b.length-2*oracle(a,b));
  }
});
test('long identical prefixes/suffixes do not consume matrix budget; large uncertain comparisons do not fabricate diffs',()=>{
  const part='A\n'.repeat(5500);
  assert.match(run('ordered',part+'X\n'+part,part+'Y\n'+part).text,/− A5501 "X"/);
  const big=Array.from({length:1200},(_,i)=>'x'+i);
  assert.throws(()=>run('ordered',raw(big),raw(big.slice().reverse())),/顺序比较/);
  assert.throws(()=>run('ordered','x','x'.repeat(50001)),/50,000/);
});

test('invisible bidi/zero-width controls are quoted without changing row data',()=>{
  const src='A\u202eZ\u200b';
  for(const mode of ['compare','ordered']){
    const displayed=run(mode,src,'Z').text;
    assert.ok(displayed.includes('A\\u202eZ\\u200b'));
    assert.ok(!displayed.includes(src));
  }
});
