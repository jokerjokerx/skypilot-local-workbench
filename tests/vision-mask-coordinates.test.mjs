import test from 'node:test';
import assert from 'node:assert/strict';
import {projectMaskPoint as point,rectangleBetweenMaskPoints as both} from '../web/vision-mask.mjs';
test('downsampled preview covers the entire selected CSS pixel incl. final row/column',()=>{
  const b={left:0,top:0,width:320,height:200};
  assert.deepEqual(point(b,319.6,199.8,960,600),{x:957,y:597,w:3,h:3});
  assert.deepEqual(both(point(b,0,0,960,600),point(b,319,199,960,600),960,600),{x:0,y:0,w:960,h:600});
});
test('scale >=1 and nonzero/negative scroll positions project in viewport coordinates',()=>{
  const b={left:-112,top:37,width:960,height:600};
  assert.deepEqual(point(b,60,50,960,600),{x:172,y:13,w:1,h:1});
  assert.deepEqual(point({left:0,top:0,width:200,height:200},99.5,199.8,100,100),{x:49,y:99,w:1,h:1});
});
test('fractional content bounds round out instead of dropping a selected source pixel',()=>{
  const b={left:4.75,top:-.25,width:7.5,height:5};
  assert.deepEqual(point(b,5.1,2.3,15,10),{x:0,y:4,w:3,h:3});
  assert.deepEqual(point(b,12.20,4.70,15,10),{x:14,y:8,w:1,h:2});
});
test('reverse/same clicks resolve to a valid inclusive selection',()=>{
  const p={x:3,y:4,w:2,h:2},q={x:0,y:1,w:1,h:1};
  assert.deepEqual(both(p,q,8,8),both(q,p,8,8));
  assert.deepEqual(both(p,p,8,8),p);
});
test('outside preview, nonfinite/empty geometry, and tampered anchors fail closed',()=>{
  const b={left:0,top:0,width:8,height:8};
  for(const [x,y] of [[-1,0],[0,-1],[8,0],[0,8],[NaN,2],[0,Infinity]])assert.throws(()=>point(b,x,y,8,8));
  assert.throws(()=>point({...b,width:0},0,0,8,8));assert.throws(()=>both({x:0,y:0,w:1,h:1},{x:8,y:0,w:1,h:1},8,8));
});
