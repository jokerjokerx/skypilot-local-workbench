import test from 'node:test';
import assert from 'node:assert/strict';
import { markdownOutline as outline } from '../local-files.mjs';

test('mixed line endings, repeats, blank headings and original UTF-16 offsets', () => {
 const s='🌿\r\n# 同名 ###\n x\r   ### 同名\r\n#\t### \r\n';
 const r=outline(s);
 assert.equal(r.total,3);
 assert.deepEqual(r.items.map(x=>[x.line,x.level,x.label,s.slice(x.start,x.end)]),[
  [2,1,'同名','# 同名 ###'],[4,3,'同名','   ### 同名'],[5,1,'','#\t### ']
 ]);
});
test('backtick and tilde top-level fences of matching direction/length are skipped', () => {
 const s=['# before','````js','# not source','```','## still code','~~~~', ' ## still code2','````','### after',
 '   ~~~ sample','## not source','   ~~~ not closing','# still ignored','   ~~~~~ ','###### final'].join('\n');
 assert.deepEqual(outline(s).items.map(h=>h.line),[1,9,15]);
});
test('no setext, nested, too many markers, inline or indented-code titles',()=>{
 const lines=['Title','======','    # code','> # quoted','\\# escaped','####### h','##absent space','* # nested',
              '### C#','  # Tags###','# Valid \u2028separator',' \t## no'];
 assert.deepEqual(outline(lines.join('\n')).items.map(x=>x.label),['C#','Tags###','Valid \u2028separator']);
});
test('does not invent an unfinished end-of-preview heading; a full last line may count',()=>{
 assert.deepEqual(outline('# ok\n## may',true).items.map(x=>x.label),['ok']);
 assert.equal(outline('# ok\n## may',false).total,2);
 assert.equal(outline('# ok\r\n',true).total,1);
 assert.equal(outline('',true).total,0);
});
test('labels capped by Unicode code points, controls neutralised only in label, raw intact', ()=>{
 const s='# '+'🌿'.repeat(71)+'\r\n## 左\u202e右 \u2069结束';
 const r=outline(s);
 assert.equal(r.items[0].label,'🌿'.repeat(70)+'…');
 assert.equal(r.items[1].label,'左 右  结束'); assert.ok(s.slice(r.items[1].start,r.items[1].end).includes('\u202e'));
});
test('scale caps, stable counts, no implicit rendering or evaluation',()=>{
 const payload=Array.from({length:120},(_,i)=>'# line '+i).join('\n');
 const r=outline(payload);assert.equal(r.total,120);assert.equal(r.items.length,80);assert.equal(r.items.at(-1).line,80);
 assert.throws(()=>outline('x'.repeat(65537)),RangeError);
 assert.equal(outline('#'+ ' '.repeat(65000)+'x').items[0].label,'x');
});
