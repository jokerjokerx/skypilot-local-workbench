import {test} from 'node:test';
import assert from 'node:assert/strict';
import * as mod from '../web/ai-assistant.mjs';
const enc=new TextEncoder(),dec=new TextDecoder('utf-8',{fatal:true});
const fixture={task:'  核对交班草稿 🌿\n',source:'第一段\n\n保留尾部空格  \n中文\t与备注'};
const canonical=d=>JSON.stringify({format:'skypilot-ai-draft',version:1,task:d.task,source:d.source},null,2)+'\n';
const ok=r=>{assert.equal(r.ok,true,JSON.stringify(r));return r;};
const bad=r=>{assert.equal(r.ok,false,JSON.stringify(r));assert.equal(Object.hasOwn(r,'draft'),false);};
test('strict v1 snapshot preserves exact two fields and valid UTF8; no profile/response or source metadata',()=>{
 const exp=ok(mod.prepareDraftBackup(fixture.task,fixture.source));assert.equal(dec.decode(exp.bytes),canonical(fixture));assert.deepEqual(exp.draft,fixture);assert.deepEqual(Object.keys(JSON.parse(dec.decode(exp.bytes))),['format','version','task','source']);const restored=ok(mod.readDraftBackup(exp.bytes));assert.deepEqual(restored.draft,fixture);
 assert(Object.isFrozen(exp.draft));assert(Object.isFrozen(restored.draft));exp.bytes.fill(0);assert.deepEqual(restored.draft,fixture);
});
test('partial unfinished task or partial source can be backed up verbatim; both empty/blank reject',()=>{
 for(const f of [{task:'未写正文',source:''},{task:'',source:' 已起草的部分正文\n'},{task:' ',source:'有原文'}])assert.deepEqual(ok(mod.readDraftBackup(ok(mod.prepareDraftBackup(f.task,f.source)).bytes)).draft,f);
 for(const [t,s] of [['',''],[' \n','\t']])bad(mod.prepareDraftBackup(t,s));
});
test('limits and invalid text are all-or-nothing; no truncation or replacement characters',()=>{
 const max={task:'a'.repeat(240),source:'旅'.repeat(8000)};assert.deepEqual(ok(mod.readDraftBackup(ok(mod.prepareDraftBackup(max.task,max.source)).bytes)).draft,max);
 for(const [t,s] of [[max.task+'x','a'],['a',max.source+'x'],['a','x\u0000y'],['a','x\ud800y'],['a','x\rY'],['a','x\u202Ey'],['a',null]])bad(mod.prepareDraftBackup(t,s));
});
test('format/version/key exactness and canonical review rejects duplicate/unknown fields, not JSON guess',()=>{
 const c=canonical(fixture);for(const raw of [c.replace('"version": 1','"version": 2'),c.replace('"format": "skypilot-ai-draft"','"format": "other"'),c.replace('"version": 1','"version": 5,\n  "version": 1'),c.replace('"task":','"configuration": {"model":"fixture"},\n  "task":'),c.replace('"source":','"key": "unusable-placeholder",\n  "source":'),JSON.stringify(JSON.parse(c)),'null','[]','{}'])bad(mod.readDraftBackup(enc.encode(raw)));
 bad(mod.readDraftBackup(enc.encode(c.replace('"source":','"source": 3,\n  "source":'))));
});
test('strict UTF-8, size bounds; optional BOM and line ending wrapper only',()=>{
 assert.deepEqual(ok(mod.readDraftBackup(enc.encode('\ufeff'+canonical(fixture).replaceAll('\n','\r\n')))).draft,fixture);
 for(const x of [new Uint8Array(32769),Uint8Array.of(255,254,0),new Uint8Array(),null,'plain draft'])bad(mod.readDraftBackup(x));
});
