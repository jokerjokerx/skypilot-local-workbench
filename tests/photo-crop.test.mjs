import { test } from 'node:test';
import assert from 'node:assert/strict';
import { estimatePhotoCrop as crop } from '../web/local-files.mjs';
test('landscape can frame a portrait cover without scaling; odd trim assigned to right/bottom',()=>{
  assert.deepEqual(crop(601,401,'9:16'),
    {width:225,height:400,left:188,right:188,top:0,bottom:1});
  assert.deepEqual(crop(401,601,'16:9'),
    {width:400,height:225,left:0,right:1,top:188,bottom:188});
});
test('exact ratio preserves original; metadata is invalid or geometry cannot fit',()=>{
  assert.deepEqual(crop(1920,1080,'16:9'),{width:1920,height:1080,left:0,right:0,top:0,bottom:0});
  assert.deepEqual(crop(1,1,'1:1'),{width:1,height:1,left:0,right:0,top:0,bottom:0});
  for (const [w,h,r] of [[1,1,'16:9'],[0,9,'16:9'],[16,Infinity,'16:9'],
    [3.5,8,'1:1'],[5000,4,'1:1'],[4000,3000,'1:1'],[10,8,'__proto__'],[20,10,'unknown']]){
    assert.equal(crop(w,h,r),null);
  }
});
test('all supported framing ratios: integral, maximal, conserve both axes, centered within one pixel',()=>{
  for (const [a,b] of [[1,1],[4,5],[9,16],[16,9],[3,2],[4,3]]){
    for (let w=1; w<=79; w+=3) for (let h=1; h<=81; h+=5){
      const v=crop(w,h,a+':'+b);
      if (w<a || h<b) {assert.equal(v,null); continue;}
      assert.equal(v.width*b,v.height*a);
      assert.equal(w,v.width+v.left+v.right);
      assert.equal(h,v.height+v.top+v.bottom);
      assert.ok(v.right-v.left===0 || v.right-v.left===1);
      assert.ok(v.bottom-v.top===0 || v.bottom-v.top===1);
      assert.ok(v.width+a>w || v.height+b>h);
      assert.ok(Object.values(v).every(n=>Number.isInteger(n) && n>=0));
    }
  }
});
