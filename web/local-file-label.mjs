// Display-only, shared by the three explicitly selected local document/backup
// pickers. No file handle, persistent ID, path, storage, network or provenance
// assertion. Same basename in two directories can still look identical.
const MARK='（名称已缩短）',MAX=88,HEAD=47,TAIL=32;
// Preserve legitimate ZWNJ/ZWJ and combining marks. Replace invalid UTF-16
// and direction/control/separator characters rather than hiding them.
const controls=/[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u200b\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff\uD800-\uDFFF]/gu;
const units=t=>Array.from(t).length;
function wholeEdge(parts,limit,tail=false){
  let out='',n=0;
  for(let k=0;k<parts.length;k++){
    const t=parts[tail?parts.length-1-k:k],width=units(t);
    if(n+width>limit)break;
    out=tail?t+out:out+t;n+=width;
  }
  return out;
}
function conservativeEdges(s){
  // No Intl.Segmenter: only retain ASCII edge runs. Leave a guard character at
  // a non-ASCII adjacency rather than claiming to understand its grapheme.
  // No surrogate or combining/ZWJ sequence can be cut or fabricated.
  const a=s.match(/^[\x20-\x7e]*/u)[0],b=s.match(/[\x20-\x7e]*$/u)[0];
  const prefix=a.length>HEAD?a.slice(0,HEAD):a.slice(0,-1);
  const suffix=b.length>TAIL?b.slice(-TAIL):b.slice(1);
  return [prefix,suffix];
}
export function localFileLabel(name){
  const raw=typeof name==='string'?name.split(/[\\/]/u).at(-1):'';
  const label=(raw||'选定文件').replace(controls,'�');
  if(units(label)<=MAX)return label;
  let edges;
  try{
    if(typeof globalThis.Intl?.Segmenter==='function'){
      const parts=Array.from(new Intl.Segmenter(undefined,{granularity:'grapheme'}).segment(label),x=>x.segment);
      edges=[wholeEdge(parts,HEAD),wholeEdge(parts,TAIL,true)];
    }
  }catch{/* Conservatively preserve safe ASCII suffixes on unsupported engines. */}
  const [prefix,suffix]=edges||conservativeEdges(label);
  return prefix+'…'+suffix+MARK;
}
