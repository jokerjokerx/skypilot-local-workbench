// Pure helpers for manual privacy masks on ONE previously normalized image.
// Coordinates are integer pixels, not CSS/display pixels. Origin is top-left.
// Throws on any invalid rectangle: callers must not use original bytes as fallback.
export const MASK_MAX_SIDE=2048,MASK_MAX_COUNT=32,MASK_MAX_BYTES=1024*1024;
const keys=['x','y','w','h'];
const black=new Uint32Array(Uint8Array.of(0,0,0,255).buffer)[0]; // native byte order
const fail=tag=>{throw new RangeError(tag);};
function geometry(w,h){
  if(!Number.isSafeInteger(w)||!Number.isSafeInteger(h)||w<1||h<1||w>MASK_MAX_SIDE||h>MASK_MAX_SIDE)fail('mask_dimensions');
}
function integer(v){
  if(typeof v==='string'){if(!/^[0-9]{1,8}$/u.test(v))fail('mask_integer');v=Number(v);}
  if(!Number.isSafeInteger(v)||v<0)fail('mask_integer');return v;
}
export function parseMaskRectangle(r,width,height){
  geometry(width,height);
  if(!r||typeof r!=='object'||Array.isArray(r)||Object.keys(r).length!==4||!keys.every(k=>Object.hasOwn(r,k)))fail('mask_rectangle');
  const x=integer(r.x),y=integer(r.y),w=integer(r.w),h=integer(r.h);
  if(!w||!h||x>=width||y>=height||w>width-x||h>height-y)fail('mask_bounds');
  return Object.freeze({x,y,w,h});
}
export function applyOpaqueMasks(source,width,height,rectangles){
  geometry(width,height);
  if(!(source instanceof Uint8Array||source instanceof Uint8ClampedArray)||source.length!==width*height*4||
    (typeof SharedArrayBuffer!=='undefined'&&source.buffer instanceof SharedArrayBuffer))fail('mask_pixels');
  if(!Array.isArray(rectangles)||!rectangles.length||rectangles.length>MASK_MAX_COUNT)fail('mask_count');
  const rs=[];for(const r of rectangles)rs.push(parseMaskRectangle(r,width,height));
  // Fresh owned copy; preserve unselected values including RGB on transparent input.
  const out=new Uint8ClampedArray(source),words=new Uint32Array(out.buffer);
  rs.sort((a,b)=>a.x-b.x||a.w-b.w);
  for(let y=0;y<height;y++){
    let lo=-1,hi=0;const row=y*width;
    for(const r of rs){
      if(y<r.y||y>=r.y+r.h)continue;
      if(lo<0){lo=r.x;hi=r.x+r.w;continue;}
      if(r.x<=hi){hi=Math.max(hi,r.x+r.w);continue;}
      words.fill(black,row+lo,row+hi);lo=r.x;hi=r.x+r.w;
    }
    if(lo>=0)words.fill(black,row+lo,row+hi);
  }
  return out;
}
// Check a browser encoder's envelope. This is not a general PNG decoder or
// proof of the encoder's pixels. Browser integration must compare actual pixels.
export function checkMaskPngEnvelope(blob,width,height,expectedWidth,expectedHeight){
  geometry(expectedWidth,expectedHeight);
  if(width!==expectedWidth||height!==expectedHeight||!blob||blob.type!=='image/png'||
    !Number.isSafeInteger(blob.size)||blob.size<1||blob.size>MASK_MAX_BYTES)fail('mask_png');
  return true;
}

// A click identifies its CSS pixel footprint, rather than a device pixel.
// At fit-to-width this can cover multiple source pixels; round OUTWARD so a
// right/bottom edge or a pixel underneath the pointer isn't quietly left out.
export function projectMaskPoint(box,clientX,clientY,width,height){
  geometry(width,height);
  if(!box||![box.left,box.top,box.width,box.height,clientX,clientY].every(Number.isFinite)||
      box.width<=0||box.height<=0||clientX<box.left||clientX>=box.left+box.width||
      clientY<box.top||clientY>=box.top+box.height)fail('mask_pointer');
  const axis=(pos,origin,span,n)=>{
    const lo=Math.max(0,Math.min(n-1,Math.floor((Math.floor(pos)-origin)*n/span)));
    const hi=Math.max(lo+1,Math.min(n,Math.ceil((Math.floor(pos)+1-origin)*n/span)));
    return [lo,hi];
  };
  const [x,right]=axis(clientX,box.left,box.width,width),[y,bottom]=axis(clientY,box.top,box.height,height);
  return Object.freeze({x,y,w:right-x,h:bottom-y});
}
export function rectangleBetweenMaskPoints(first,second,width,height){
  const a=parseMaskRectangle(first,width,height),b=parseMaskRectangle(second,width,height);
  const x=Math.min(a.x,b.x),y=Math.min(a.y,b.y);
  return Object.freeze({x,y,w:Math.max(a.x+a.w,b.x+b.w)-x,h:Math.max(a.y+a.h,b.y+b.h)-y});
}
