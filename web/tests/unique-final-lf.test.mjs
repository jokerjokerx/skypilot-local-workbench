import {test} from 'node:test';
import assert from 'node:assert/strict';
import {processLocalText as run} from '../local-text.mjs';

test('ordinary dedup retains record terminators and normalizes CR or CRLF without fusing concatenated lists',()=>{
  const uniq=s=>run('unique',s).text;
  for(const [s,want] of [
    ['',''],['x','x'],['x\n','x\n'],['x\r','x\n'],['x\r\ny\r\n','x\ny\n'],
    ['x\ny','x\ny'],['x\ny\nx','x\ny'],['x\r\ny\rx\r','x\ny\n'],
    ['\n','\n'],['\r\n\r\n','\n'],['x\n\n','x\n\n'],['x\n\n\n','x\n\n'],
    ['\nx\n','\nx\n'],['x\n\nx\n','x\n\n'],
  ]) { assert.equal(uniq(s),want,JSON.stringify(s));assert.equal(uniq(want),want); }
  assert.equal(uniq('定时间\n核对附件\n')+uniq('访谈名单\n'),'定时间\n核对附件\n访谈名单\n');
  assert.deepEqual(run('unique','甲\n乙\n'),{text:'甲\n乙\n',status:'输入 2 行；移除 0 个重复行。'});
  assert.equal(run('tidy',' 甲 \r\n\r\n').text,'甲');
  assert.equal(run('tidyunique','甲\n甲\n').text,'甲');
});
