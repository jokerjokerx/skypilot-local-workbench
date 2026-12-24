import test from 'node:test';
import assert from 'node:assert/strict';
import {parseMaskRectangle,applyOpaqueMasks,checkMaskPngEnvelope} from '../web/vision-mask.mjs';
const rect=(x,y,w,h)=>({x,y,w,h});
const pixels=(w,h)=>Uint8ClampedArray.from({length:w*h*4},(_,i)=>(i*71+19)%256);
const black=[0,0,0,255];
const px=(a,w,x,y)=>Array.from(a.subarray((y*w+x)*4,(y*w+x)*4+4));
const same=(a,b)=>assert.deepEqual([...a],[...b]);

test('integer pixel fields use top-left, preserve exact extents, and return independent bounds',()=>{
  const fields={x:'00',y:'2',w:'04',h:'1'};const q=parseMaskRectangle(fields,4,3);
  assert.deepEqual(q,rect(0,2,4,1));fields.w='1';assert.equal(q.w,4);
});
test('missing, blank, fractional, exponential and coercible/non-decimal fields fail closed',()=>{
  for(const v of ['', ' ', '-1','1e0','.5','2px','0x1','１',NaN,Infinity,null,false,{},[],1.5,-1]){
    assert.throws(()=>parseMaskRectangle(rect(v,0,1,1),3,3));
  }
  for(const r of [null,{},[0,0,1,1],{x:0,y:0,w:1},rect(0,0,0,1),rect(0,0,1,0),{...rect(0,0,1,1),opacity:0}]){
    assert.throws(()=>parseMaskRectangle(r,3,3));
  }
});
test('reject off-image/oversized geometry rather than clipping or wrapping',()=>{
  for(const r of [rect(3,0,1,1),rect(0,2,1,1),rect(1,0,3,1),rect(0,1,1,2),rect(Number.MAX_SAFE_INTEGER,0,1,1)]){
    assert.throws(()=>parseMaskRectangle(r,3,2));
  }
  for(const [w,h] of [[0,1],[1,0],[2.5,2],[2049,1],[1,2049],[1,'2'],[2**30,2**30]]){
    assert.throws(()=>parseMaskRectangle(rect(0,0,1,1),w,h));
  }
  assert.deepEqual(parseMaskRectangle(rect(2047,2047,1,1),2048,2048),rect(2047,2047,1,1));
});
test('change exactly the selected pixel, preserving every other channel; original is unchanged',()=>{
  const original=pixels(3,2);original[3]=0;const originalCopy=original.slice();
  const out=applyOpaqueMasks(original,3,2,[rect(1,0,1,1)]);
  assert(out instanceof Uint8ClampedArray);assert.notEqual(out.buffer,original.buffer);
  for(let y=0;y<2;y++)for(let x=0;x<3;x++)assert.deepEqual(px(out,3,x,y),x===1&&y===0?black:px(original,3,x,y));
  same(original,originalCopy);out[0]=0;assert.equal(original[0],originalCopy[0]);
});
test('last row and last column are included fully; adjacent half-open interior is not overpainted',()=>{
  const src=pixels(5,4),out=applyOpaqueMasks(src,5,4,[rect(0,3,5,1),rect(4,0,1,4)]);
  for(let y=0;y<4;y++)for(let x=0;x<5;x++)assert.deepEqual(px(out,5,x,y),(y===3||x===4)?black:px(src,5,x,y));
});
test('overlaps, duplicate rectangles, touching intervals and input order give the same exact union',()=>{
  const src=pixels(6,5),rs=[rect(0,1,3,2),rect(2,2,4,2),rect(3,1,2,1)];
  const a=applyOpaqueMasks(src,6,5,rs),b=applyOpaqueMasks(src,6,5,[rs[2],rs[0],rs[0],rs[1]]);
  same(a,b);
  for(let y=0;y<5;y++)for(let x=0;x<6;x++){
    const was=rs.some(r=>x>=r.x&&x<r.x+r.w&&y>=r.y&&y<r.y+r.h);
    assert.deepEqual(px(a,6,x,y),was?black:px(src,6,x,y));
  }
});
test('deny empty/too many/sparse masks or partial invalid batch; input untouched; 32 exact masks accepted',()=>{
  const src=pixels(2,2),copy=src.slice(),r=rect(0,0,1,1);
  for(const invalid of [[],null,[r,rect(1,1,2,1)],Array(3),Array(33).fill(r)])assert.throws(()=>applyOpaqueMasks(src,2,2,invalid));
  assert.deepEqual(px(applyOpaqueMasks(src,2,2,Array(32).fill(r)),2,0,0),black);same(src,copy);
});
test('reject incorrect raster data, ignore adjacent bytes of a valid offset view',()=>{
  for(const src of [new Uint8Array(3),new Uint8Array(5),new DataView(new ArrayBuffer(4)),new Int8Array(4),[1,2,3,4]]){
    assert.throws(()=>applyOpaqueMasks(src,1,1,[rect(0,0,1,1)]));
  }
  const backing=Uint8Array.of(99,20,30,40,0,88),view=backing.subarray(1,5);
  const out=applyOpaqueMasks(view,1,1,[rect(0,0,1,1)]);same(out,black);same(backing,[99,20,30,40,0,88]);
});
test('transparent and translucent selected pixels become fully opaque; no RGB traces remain',()=>{
  const src=Uint8ClampedArray.of(7,8,9,0,90,80,70,128,9,10,11,1);
  const out=applyOpaqueMasks(src,3,1,[rect(0,0,2,1)]);same(out,[...black,...black,9,10,11,1]);
});
test('256 deterministic small-grid suites match independent bytewise union reference',()=>{
  let seed=0x21230;const rand=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n;};
  for(let i=0;i<256;i++){
    const w=rand(13)+1,h=rand(11)+1,src=pixels(w,h),rs=[];
    for(let n=rand(8)+1;n>0;n--){const x=rand(w),y=rand(h);rs.push(rect(x,y,rand(w-x)+1,rand(h-y)+1));}
    const expected=src.slice();
    for(const r of rs)for(let y=r.y;y<r.y+r.h;y++)for(let x=r.x;x<r.x+r.w;x++)expected.set(black,4*(y*w+x));
    same(applyOpaqueMasks(src,w,h,rs),expected);
  }
});
test('encoded output must be PNG, nonempty, <=1 MiB and identical dimensions; no automatic fallback',()=>{
  assert.equal(checkMaskPngEnvelope({type:'image/png',size:1},2,3,2,3),true);
  assert.equal(checkMaskPngEnvelope({type:'image/png',size:1<<20},4,2,4,2),true);
  for(const blob of [null,{type:'image/jpeg',size:24},{type:'image/png',size:0},{type:'image/png',size:1.5},{type:'image/png',size:(1<<20)+1}]){
    assert.throws(()=>checkMaskPngEnvelope(blob,2,3,2,3));
  }
  assert.throws(()=>checkMaskPngEnvelope({type:'image/png',size:10},2,3,3,2));
});
