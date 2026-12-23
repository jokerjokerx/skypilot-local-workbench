import {test} from 'node:test';
import assert from 'node:assert/strict';
import {processLocalText as run, INPUT_LIMIT} from '../local-text.mjs';

test('fixed manual composition cleans five lines to four and keeps three distinct lines in order',()=>{
  const source='　 整理口播　\r\n \r\n核对  附件\r\n整理口播\r\n核对 附件 ';
  const expected='整理口播\n核对  附件\n核对 附件';
  assert.deepEqual(run('tidyunique',source,'unrelated draft B'),{text:expected,status:'输入 5 行；清理后 4 行；去重后 3 行。'});
  assert.equal(run('tidyunique',source).text,run('unique',run('tidy',source).text).text);
});

test('equals the two existing single modes on all 216 short line combinations',()=>{
  const variants=['','\t',' a ','A','核对  附件','核对 附件'];
  for(const a of variants)for(const b of variants)for(const c of variants){
    const s=[a,b,c].join('\n')+'\n';
    assert.equal(run('tidyunique',s).text,run('unique',run('tidy',s).text).text);
  }
  assert.deepEqual(run('tidyunique',' \n\t\n'),{text:'',status:'输入 2 行；清理后 0 行；去重后 0 行。'});
  assert.equal(run('tidyunique','é\ne\u0301\né').text,'é\ne\u0301');
  assert.equal(run('tidyunique','a\na\nA\na\ta\na a').text,'a\nA\na\ta\na a');
  assert.equal(run('tidyunique','x'.repeat(INPUT_LIMIT)).text.length,INPUT_LIMIT);
  assert.throws(()=>run('tidyunique','x'.repeat(INPUT_LIMIT+1)), RangeError);
});
