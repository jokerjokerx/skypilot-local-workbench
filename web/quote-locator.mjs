// Exact positions in the single user-reviewed string submitted with this answer.
// All offsets are JavaScript UTF-16 half-open [start,end) offsets, not Word page
// or grapheme positions. A match is not an endorsement of any surrounding claim.
const meaningful=/[^\s\p{Cc}\p{Cf}]/u;
function valid(value,max) {
  if(typeof value!=='string'||value.length===0||value.length>max||!meaningful.test(value))return false;
  for(let i=0;i<value.length;i++) {
    const n=value.charCodeAt(i);
    if(n>=0xd800&&n<=0xdbff){
      if(++i>=value.length)return false;
      const low=value.charCodeAt(i);
      if(low<0xdc00||low>0xdfff)return false;
    }else if(n>=0xdc00&&n<=0xdfff)return false;
  }
  return true;
}
export function locateQuote(source,quote) {
  if(!valid(source,8000)||!valid(quote,400))return {status:'invalid',matchCount:0,ranges:[]};
  const ranges=[];
  let matchCount=0, at=-1;
  // Advance one UTF-16 unit to count overlapping occurrences. Because both
  // inputs are well-formed, neither boundary of an actual match splits a pair.
  while((at=source.indexOf(quote,at+1))!==-1){
    matchCount++;
    if(ranges.length<5)ranges.push([at,at+quote.length]);
  }
  return {status:matchCount===0?'missing':matchCount===1?'unique':'ambiguous',matchCount,ranges};
}
