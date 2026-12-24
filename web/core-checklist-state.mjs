// Pure, page-local checklist reducer. No web platform action, storage, timers,
// system integration, network, model, file access, commands or markup interpretation.
export const limits=Object.freeze({items:50,units:240,inputUnits:65_536});
const freeze=Object.freeze;
const error=(code,details={})=>freeze({ok:false,code,...details});
const ok=(value)=>freeze({ok:true,...value});
const result=state=>ok({state});
const board=(items,nextId)=>freeze({items:freeze(items),nextId});
export const emptyChecklist=()=>board([],1);
const entry=(id,text,checked=false)=>freeze({id,text,checked});
const illFormed=/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u;
const invalid=/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F\u061C\u200E\u200F\u2028\u2029\u202A-\u202E\u2066-\u2069]/u;
const validUnicode=text=>!invalid.test(text)&&(typeof text.isWellFormed==='function'?text.isWellFormed():!illFormed.test(text));
function row(text,line){
  if(!validUnicode(text))return error('invalid_text',{line});
  if(!text.trim())return null; // Count blank physical lines; nonblank items retain ALL their text.
  return text.length>limits.units?error('item_too_long',{line,units:text.length}):true;
}

// Immutable preview provenance. No global registry holding past drafts/boards.
// The only reference to a received text after cancellation is the caller's own
// preview; UI must discard it on edit, Stop, clear, pagehide and completion.
const reviewKey=Symbol();
class Review{
  #board; #kind; #raw;
  constructor(key,base,kind,visible,raw){
    if(key!==reviewKey)throw new TypeError("unissued preview");
    this.#board=base;this.#kind=kind;this.#raw=raw;
    Object.assign(this,visible);freeze(this);
  }
  static verify(value,base,kind,raw){
    if(!value||typeof value!=='object'||!(#board in value)||value.#kind!==kind)return error('invalid_preview');
    if(value.#board!==base)return error('stale');
    if(value.#raw!==raw)return error('draft_changed');
    return null;
  }
}
export function previewAddition(state,text){
  if(typeof text!=='string')return error('input_type');
  if(text.length>limits.inputUnits)return error('input_too_large',{units:text.length});
  const lines=[];let blankLines=0,line=0;
  for(const raw of text.split(/\r\n|\r|\n/u)){
    line++;const valid=row(raw,line);
    if(valid===null){blankLines++;continue;}
    if(valid!==true)return valid;
    lines.push(raw);
  }
  if(!lines.length)return error('empty',{blankLines});
  const beforeCount=state.items.length,afterCount=beforeCount+lines.length;
  if(afterCount>limits.items)return error('capacity',{existing:beforeCount,incoming:lines.length});
  return ok({preview:new Review(reviewKey,state,'add',{lines:freeze(lines),blankLines,beforeCount,afterCount},text)});
}
export function confirmAddition(state,preview,currentText){
  const invalid=Review.verify(preview,state,'add',currentText);if(invalid)return invalid;
  // IDs are never reused in one board, even after removing or clearing a row.
  if(!Number.isSafeInteger(state.nextId+preview.lines.length))return error('ids_exhausted');
  const add=preview.lines.map((text,i)=>entry(state.nextId+i,text));
  return result(board([...state.items,...add],state.nextId+add.length));
}
const index=(state,id)=>Number.isSafeInteger(id)&&id>0?state.items.findIndex(item=>item.id===id):-1;
function replacing(state,i,value){
  const items=state.items.slice();items[i]=value;return result(board(items,state.nextId));
}
export function setChecked(state,id,checked){
  if(typeof checked!=='boolean')return error('invalid_checked');
  const i=index(state,id);if(i<0)return error('unknown_item');
  const item=state.items[i];return item.checked===checked?result(state):replacing(state,i,entry(item.id,item.text,checked));
}
export function editItem(state,id,text){
  const i=index(state,id);if(i<0)return error('unknown_item');
  if(typeof text!=='string')return error('input_type');
  if(text.length>limits.inputUnits)return error('input_too_large',{units:text.length});
  if(/[\r\n]/u.test(text))return error('multiline');
  const valid=row(text,1);
  if(valid===null)return error('empty');if(valid!==true)return valid;
  const item=state.items[i];return item.text===text?result(state):replacing(state,i,entry(id,text,item.checked));
}
export function removeItem(state,id){
  const i=index(state,id);if(i<0)return error('unknown_item');
  return result(board(state.items.filter((_,at)=>at!==i),state.nextId));
}
export function previewClear(state){
  if(!state.items.length)return error('empty');
  return ok({preview:new Review(reviewKey,state,'clear',{count:state.items.length},undefined)});
}
export function confirmClear(state,preview){
  const invalid=Review.verify(preview,state,'clear',undefined);return invalid||result(board([],state.nextId));
}
export function stopChecklist(){return emptyChecklist();}
export function exportPlainText(state){
  if(!state.items.length)return error('empty');
  const text=state.items.map(item=>(item.checked?'[x] ':'[ ] ')+item.text+'\n').join('');
  // Fresh UTF-8 bytes every time. This function cannot create a file/download by itself.
  return ok({filename:'SkyPilot-今日事项.txt',mediaType:'text/plain;charset=utf-8',bytes:new TextEncoder().encode(text)});
}

// Explicit hand-carried JSON snapshot, not a profile or persistent task store.
// Accept the one exported v1 representation (plus optional UTF-8 BOM and CRLF
// file newlines). Comparing to the canonical serialization after checking
// schema rejects duplicate keys and silent parser overwrites, not just extras.
export const snapshotMaxBytes=64*1024;
const format='skypilot-checklist',version=1;
const canonicalSnapshot=items=>JSON.stringify({format,version,items:items.map(({text,checked})=>({text,checked}))},null,2)+'\n';
const exactKeys=(o,keys)=>!!o&&typeof o==='object'&&!Array.isArray(o)&&
  Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));
function validSnapshotItem(x){
  return exactKeys(x,['text','checked'])&&typeof x.text==='string'&&typeof x.checked==='boolean'&&
    !/[\r\n]/u.test(x.text)&&row(x.text,1)===true;
}
export function exportChecklistSnapshot(state){
  if(!state.items.length)return error('empty');
  const bytes=new TextEncoder().encode(canonicalSnapshot(state.items));
  return bytes.length<=snapshotMaxBytes?ok({filename:'SkyPilot-今日事项.skypilot.json',
    mediaType:'application/json;charset=utf-8',bytes}):error('snapshot_size');
}
export function previewChecklistRestore(state,bytes){
  if(!(bytes instanceof Uint8Array)||bytes.length<1||bytes.length>snapshotMaxBytes)return error('snapshot_size');
  let raw,value;
  try{raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes).replace(/\r\n/gu,'\n');}
  catch{return error('snapshot_encoding');}
  try{value=JSON.parse(raw);}catch{return error('snapshot_schema');}
  if(!exactKeys(value,['format','version','items'])||value.format!==format||value.version!==version||
    !Array.isArray(value.items)||!value.items.length||value.items.length>limits.items||
    !value.items.every(validSnapshotItem))return error('snapshot_schema');
  if(canonicalSnapshot(value.items)!==raw)return error('snapshot_noncanonical');
  // Drop bytes/raw and reconstruct a new immutable list of exact reviewed fields.
  const items=freeze(value.items.map(x=>freeze({text:x.text,checked:x.checked})));
  return ok({preview:new Review(reviewKey,state,'restore',{items,beforeCount:state.items.length,
    afterCount:items.length,checkedCount:items.filter(x=>x.checked).length},undefined)});
}
export function confirmChecklistRestore(state,preview){
  const invalid=Review.verify(preview,state,'restore',undefined);if(invalid)return invalid;
  if(!Number.isSafeInteger(state.nextId+preview.items.length))return error('ids_exhausted');
  return result(board(preview.items.map((x,i)=>entry(state.nextId+i,x.text,x.checked)),state.nextId+preview.items.length));
}

// Local excerpt handoff carries only the literal user-checked one-line items.
// It is intentionally neither an AI summary nor an automatic reducer commit.
const eligibleExcerpt=t=>typeof t==='string'&&!/[\r\n]/u.test(t)&&row(t,1)===true;
export function selectedExcerptDraft(clips,checked){
  if(!Array.isArray(clips)||!Array.isArray(checked)||clips.length<1||clips.length>3||
      checked.length!==clips.length||!Array.from(checked).every(x=>typeof x==='boolean')||!checked.some(x=>x))return null;
  const lines=Array.from(clips).filter((_,i)=>checked[i]);
  return lines.length&&lines.every(eligibleExcerpt)?lines.join('\n'):null;
}
export function previewExcerptInput(state,text){
  if(typeof text!=='string')return error('input_type');
  if(text.length>limits.units*3+2)return error('input_too_large');
  const lines=text.split('\n');
  if(lines.length>3||!lines.every(eligibleExcerpt))return error('invalid_text');
  const checked=previewAddition(state,text);
  return checked.ok?ok({text}):checked;
}
