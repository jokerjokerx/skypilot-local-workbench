import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { collectWorkbookChoices, filterWorkbookChoices, FOLDER_LIMITS, localYesterdayBounds,
  mountFolderWorkbooks, takeAuthorizedWorkbook, validateRelativePath, WORKBOOK_SELECTED } from '../web/folder-workbooks.mjs';

function file(relative, {name = relative.split('/').at(-1), modified = Date.now(), size = 5} = {}) {
  const f = new File([new Uint8Array(Math.min(size, 8))], name, { lastModified: modified });
  Object.defineProperties(f, {
    webkitRelativePath: { value: relative },
    size: { value: size },
    arrayBuffer: { value: () => { throw new Error('discovery read file content'); }},
    stream: { value: () => { throw new Error('discovery read file content'); }},
    text: { value: () => { throw new Error('discovery read file content'); }},
    bytes: { value: () => { throw new Error('discovery read file content'); }},
    slice: { value: () => { throw new Error('discovery read file content'); }},
  });
  return f;
}

test('inventory discovery retains exact real File plus complete Chinese / whitespace relative paths', () => {
  const sameA = file('选定目录/小组 A/库存表.xlsx');
  const sameB = file('选定目录/小组 B/库存表.xlsx');
  const unrelated=new File(['ignored'],'截图.png');
  Object.defineProperty(unrelated,'webkitRelativePath',{get(){throw new Error('read non-XLSX relative path');}});
  const picked = collectWorkbookChoices([sameB, unrelated, sameA, file('选定目录/数量.XLSX')]);
  assert.deepEqual(picked.rows.map(r => r.path), ['选定目录/小组 A/库存表.xlsx', '选定目录/小组 B/库存表.xlsx', '选定目录/数量.XLSX']);
  assert.equal(picked.rows[0].file, sameA);
  assert.equal(picked.rows[1].file, sameB);
  assert.equal(picked.ignored, 0);
});
test('malformed/traversal/bidi/deep/ambiguous or multiple-root data fail closed', () => {
  for (const relative of ['../库存.xlsx', '/库/库存.xlsx', 'C:/库存.xlsx', '库/../库存.xlsx', '库/./库存.xlsx',
    '库//库存.xlsx', '库\\库存.xlsx', '库/占\u202e位.xlsx', '库/占\u0000位.xlsx', '库/空\n格.xlsx',
    '库/空\u2028格.xlsx', '库/空\uD800格.xlsx', '库/库存.xlsx ', '库/库存.xlsx/',
    '库存.xlsx', '库/'+'深/'.repeat(22)+'库存.xlsx', '库/'+'长'.repeat(181)+'.xlsx']) {
    assert.equal(validateRelativePath(relative, relative.split('/').at(-1)), null, relative);
    assert.throws(() => collectWorkbookChoices([file(relative,{name: '库存.xlsx'})]), {code:'scope'});
  }
  assert.throws(() => collectWorkbookChoices([file('库/库存.xlsx',{name:'名称变化.xlsx'})]), {code:'scope'});
  assert.throws(() => collectWorkbookChoices([file('库/库存.xlsx'),file('库/外部.xlsx'),file('其他/库存.xlsx')]), {code:'scope'});
  assert.throws(() => collectWorkbookChoices([file('库/A.xlsx'),file('库/A.xlsx')]), {code:'duplicate'});
  assert.throws(() => collectWorkbookChoices([file('库/café.xlsx'),file('库/cafe\u0301.xlsx')]), {code:'duplicate'});
  assert.throws(() => collectWorkbookChoices([{webkitRelativePath:'库/伪造.xlsx',name:'伪造.xlsx',size:100}]), {code:'invalid'});
});
test('caps apply before reading hostile-sized lists; no partial results on candidate cap', () => {
  let read = false;
  assert.throws(() => collectWorkbookChoices({ length: FOLDER_LIMITS.files+1, get 0(){read=true;return null;} }), {code:'limit'});
  assert.equal(read,false);
  assert.throws(() => collectWorkbookChoices(Array.from({length:FOLDER_LIMITS.workbooks+1},(_,n)=>file(`库/${n}.xlsx`))), {code:'limit'});
  const result = collectWorkbookChoices([file('库/空.xlsx',{size:0}),file('库/太大.xlsx',{size:FOLDER_LIMITS.fileBytes+1}),file('库/宏.xlsm')]);
  assert.equal(result.ignored,2);
  assert.equal(result.rows.length,0);
});
test('natural-day exact half-open boundaries and no filename guessing', () => {
  const now=new Date(2026,9,23,18,13,42);
  const [start,end]=localYesterdayBounds(now);
  assert.equal(start,new Date(2026,9,22,0,0,0).getTime());assert.equal(end,new Date(2026,9,23,0,0,0).getTime());
  const rows = collectWorkbookChoices([
    file('库/此前.xlsx',{modified:start-1}),file('库/昨日清单.xlsx',{modified:start}),
    file('库/昨日库存.xlsx',{modified:end-1}),file('库/今天.xlsx',{modified:end})]).rows;
  assert.deepEqual(filterWorkbookChoices(rows, ' XLSX ', true, now).map(r=>r.name), ['昨日库存.xlsx','昨日清单.xlsx']);
  assert.deepEqual(filterWorkbookChoices(rows, '库', true, now).map(r=>r.name), ['昨日库存.xlsx']);
  assert.deepEqual(filterWorkbookChoices(rows, '库存仓', true, now), []);
});
test('America/New_York yesterday calendar day has both 23h and 25h DST transitions', () => {
  const program = `import assert from "node:assert/strict";
    import { localYesterdayBounds } from ${JSON.stringify(new URL('../web/folder-workbooks.mjs',import.meta.url).href)};
    for (const [now, expectedStart, expectedEnd] of [
      ["2026-03-09T15:37Z", "2026-03-08T05:00Z", "2026-03-09T04:00Z"],
      ["2026-11-02T15:37Z", "2026-11-01T04:00Z", "2026-11-02T05:00Z"]])
      assert.deepEqual(localYesterdayBounds(new Date(now)), [Date.parse(expectedStart),Date.parse(expectedEnd)]);`;
  const result=spawnSync(process.execPath,['--input-type=module','-e',program],{env:{...process.env,TZ:'America/New_York'},encoding:'utf8'});
  assert.equal(result.status,0,result.stderr);
});

// Deliberate Node DOM harness for state transitions; isTrusted is injected only here.
// Physical source/DOM action and Chromium showPicker are exercised separately by chromium.test.mjs.
class Element {
  constructor(doc, tag, real=true) {
    this.ownerDocument=doc; this.tag=tag; this.listeners = new Map(); this.children=[];
    this.parent=null; this.disabled=false; this.checked=false; this._value=''; this.textContent='';
    this.files=null; this.chooserCount=0;
    if (tag==='input'&&real) this.webkitdirectory=false;
  }
  get isConnected(){return this===this.ownerDocument || (this.parent?.isConnected??false);}
  get value(){return this._value;}
  set value(v){this._value=v;if(v===''&&this.type==='file')this.files=[];}
  append(...items) {
    for (const x of items) {
      if(x.tag==='#fragment'){this.append(...x.children);x.children=[];continue;}
      x.parent=this;this.children.push(x);
    }
  }
  replaceChildren(){for(const x of this.children)x.parent=null;this.children=[];}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);this.parent=null;}
  setAttribute(){}
  showPicker(){this.chooserCount+=1;}
  addEventListener(kind,f,{signal}={}) {
    if(!this.listeners.has(kind))this.listeners.set(kind,[]);
    this.listeners.get(kind).push({f,signal});
  }
  send(type,values={}) {return this.dispatchEvent({type,isTrusted:true,...values});}
  dispatchEvent(event){
    for (const {f, signal} of this.listeners.get(event.type)??[]) if(!signal?.aborted)f(event);
    return true;
  }
}
function dom({ secure=true, host='127.0.0.1', real=true, iframe=false, before }={}) {
  const doc=new Element(null,'#document');
  doc.ownerDocument=doc;
  doc.createElement=tag=>new Element(doc,tag,real);
  doc.createDocumentFragment=()=>doc.createElement('#fragment');
  doc.defaultView=Object.assign(doc.createElement('#window'),{isSecureContext:secure,location:{hostname:host},CustomEvent:globalThis.CustomEvent});
  doc.defaultView.top=iframe?doc.createElement('#otherwindow'):doc.defaultView;
  const controls = Object.fromEntries(['pick','clear','query','yesterday','results','accept','status'].map(name=>[name,doc.createElement(name)]));
  const panel=doc.createElement('details');
  panel.open=true;
  panel.querySelector=q=>controls[q.split('data-folder-')[1].slice(0,-1)];
  panel.append(...Object.values(controls));doc.append(panel);
  const events=[];
  if(before)doc.addEventListener(WORKBOOK_SELECTED,before.bind(null,doc));
  const consume = event => events.push({event, file:takeAuthorizedWorkbook(event), repeat:takeAuthorizedWorkbook(event)});
  doc.addEventListener(WORKBOOK_SELECTED,consume);
  const mounted=mountFolderWorkbooks(panel);
  function choose(f) {
    controls.pick.send('click');
    const input=panel.children.find(x=>x.type==='file');
    assert.equal(input.chooserCount,1);
    if(f===undefined)return input;
    input.files=f;input.send('change');return input;
  }
  function check(i) {
    const r=controls.results.children[i].children[0];
    r.checked=true;r.send('change');return r;
  }
  return {doc,panel,controls,choose,check,events,mounted};
}
test('browser-only gesture chain: no default selection, real single File one-shot, no file/path in event',()=>{
  const h=dom(), [a,b]=['库/A/同名.xlsx','库/B/同名.xlsx'].map(x=>file(x));
  const input=h.choose([a,b]);
  assert.equal(input.isConnected,false);
  assert.deepEqual(input.files,[]);
  assert.equal(h.events.length,0);
  assert.equal(h.controls.accept.disabled,true);
  assert.equal(h.controls.results.children.length,2);
  h.check(1);h.controls.accept.send('click',{isTrusted:false});
  assert.equal(h.events.length,0);
  h.controls.accept.send('click');
  assert.equal(h.events.length,1);assert.equal(h.events[0].file,b);
  assert.equal(h.events[0].event.detail,null);assert.equal(h.events[0].repeat,null);
  assert.equal(h.controls.results.children.length,0);
  assert.equal(takeAuthorizedWorkbook(h.events[0].event),null);
});
test('cancel, global Stop, re-choose, panel folding and pagehide invalidate old/late input',()=>{
  for (const way of ['cancel','stop','clear','fold','pagehide']) {
    const h=dom(), old=h.choose();
    if (way==='cancel')old.send('cancel');
    if (way==='stop')h.doc.send('skypilot:stop');
    if (way==='clear')h.controls.clear.send('click');
    if (way==='fold'){h.panel.open=false;h.panel.send('toggle');}
    if (way==='pagehide')h.doc.defaultView.send('pagehide');
    assert.equal(old.isConnected,false,way);
    old.files=[file('库/过期.xlsx')];old.send('change');
    assert.equal(h.controls.results.children.length,0,way);
    assert.equal(h.controls.accept.disabled,true,way);
    assert.equal(h.events.length,0,way);
  }
  const h = dom();
  h.choose([file('库/旧.xlsx')]);h.check(0);h.choose();
  assert.equal(h.controls.accept.disabled,true);
});
test('filter, malicious relative-path or forged event cannot resurrect stale selection',()=>{
  const h=dom();
  h.choose([file('库/过时.xlsx')]);const old=h.check(0);
  h.controls.query.value='no match';h.controls.query.send('input');
  old.send('change');h.controls.accept.send('click');
  assert.equal(h.events.length,0);
  assert.equal(h.controls.accept.disabled,true);
  h.choose([file('库/../malformed.xlsx')]);
  assert.equal(h.controls.results.children.length,0);
  assert.match(h.controls.status.textContent,/相对路径/);
  const other = new CustomEvent(WORKBOOK_SELECTED,{detail:{file:file('库/forged.xlsx')}});
  h.doc.dispatchEvent(other);assert.equal(h.events[0].file,null);
});
test('listener-side Stop revokes capability before downstream claim',()=>{
  const h=dom({before:doc=>doc.send('skypilot:stop')});
  h.choose([file('库/只选.xlsx')]);h.check(0);h.controls.accept.send('click');
  assert.equal(h.events.length,1);
  assert.equal(h.events[0].file,null);
  assert.match(h.controls.status.textContent,/停止/);
});
test('unsupported, remote or embedded page has no directory chooser fallback',()=>{
  for (const options of [{secure:false},{host:'example.invalid'},{real:false},{iframe:true}]) {
    const h=dom(options);
    assert.equal(h.controls.pick.disabled,true);
    h.controls.pick.send('click');
    assert.equal(h.panel.children.filter(x=>x.type==='file').length,0);
  }
});
test('module and markup add no content reader, remote reference, upload handler or storage',()=>{
  const module=readFileSync(new URL('../web/folder-workbooks.mjs',import.meta.url),'utf8');
  const page=readFileSync(new URL('../web/index.html',import.meta.url),'utf8');
  const markup=page.match(/<details[^>]*id="folder-workbooks"[\s\S]*?<\/details>/)?.[0];
  assert.ok(markup,'integrated folder panel is present');
  assert.doesNotMatch(module,/\b(?:fetch|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage|indexedDB|FileReader|showOpenFilePicker|showDirectoryPicker|createObjectURL)\b|\.arrayBuffer\(|\.stream\(|\.bytes\(|\.text\(/);
  assert.doesNotMatch(markup,/<(?:script|a|form|iframe|img|object)\b|https?:/i);
});
