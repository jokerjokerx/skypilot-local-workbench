import { test } from 'node:test';
import assert from 'node:assert/strict';
import { planPhotoCover as cover } from '../web/local-files.mjs';
test('limit output geometry without upscaling or losing exact crop ratios',()=>{
  for (const [w,h] of [[1,1],[601,401],[1200,1900],[3000,2600],[4096,1953],[800,4096]]) {
    for (const [a,b] of [[1,1],[4,5],[9,16],[16,9],[3,2],[4,3]]) {
      const p=cover(w,h,a+':'+b);
      if (w<a || h<b) { assert.equal(p,null); continue; }
      assert.equal(p.width*b,p.height*a);
      assert.ok(p.width<=p.crop.width && p.height<=p.crop.height);
      assert.ok(Math.max(p.width,p.height)<=1920 && p.width*p.height<=2_073_600);
      assert.ok(p.width+a>p.crop.width || p.height+b>p.crop.height ||
        Math.max(p.width+a,p.height+b)>1920 || (p.width+a)*(p.height+b)>2_073_600);
    }
  }
});
test('phone cover 1080x1920; square bounded to 1440; floor odd crop, no upscaling',()=>{
  assert.deepEqual(cover(2304,3072,'9:16'), {crop:{width:1728,height:3072,left:288,right:288,top:0,bottom:0},width:1080,height:1920});
  assert.equal(cover(2500,2500,'1:1').width,1440);
  assert.equal(cover(601,401,'9:16').width,225); assert.equal(cover(601,401,'9:16').height,400);
  for (const [w,h,r] of [[5000,5,'1:1'],[4032,3024,'9:16'],[1,1,'9:16'],[10,10,'__proto__']]) assert.equal(cover(w,h,r),null);
});
