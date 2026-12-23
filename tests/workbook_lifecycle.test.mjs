import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import test from "node:test";

const defaultApp=fileURLToPath(new URL("../web/app.js",import.meta.url));
const raw=await readFile(process.env.SKYPILOT_APP_JS||defaultApp);
const {WorkbookWorkflow}=await import("data:text/javascript;base64,"+raw.toString("base64"));
const baseline=process.env.SKYPILOT_EXPECT_BASELINE==="1";
const fname="合成.xlsx";
const book={bookId:"book",filename:fname,sheets:["库存"],warehousesBySheet:{"库存":["深圳","深圳 "]}};
const file={name:fname,size:40};
const result=(warehouse)=>({viewId:"view",view:{sheet:"库存",warehouse,rowCount:1,hiddenRows:0,unknownRows:0,rows:[
  {sourceRow:2,warehouse:warehouse||"深圳",product:"合成",unit:"箱",quantity:"7",note:""}],units:[],warnings:[]}});
function later(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};}
async function start(api={}) {
  const requests=[];
  const reset=async()=>{requests.push(["reset"]);return {ok:true};};
  const w=new WorkbookWorkflow({
    import:async f=>{requests.push(["import",f.name]);return book;},
    preview:async ({warehouse})=>{requests.push(["preview",warehouse]);return result(warehouse);},
    export:async()=>new Blob(["PKxx"]),
    stop:async()=>({ok:true}),
    resetWorkbook:reset,reset,discard:reset,clearWorkbook:reset,clear:reset,
    ...api,
  });
  await w.import(file);
  w.selectSheet("库存");
  return {w,requests};
}
test("only actual blank input means all warehouses",async()=>{
  const {w,requests}=await start();
  await w.preview();
  assert.deepEqual(requests.at(-1),["preview",""]);
  w.selectWarehouse("　 ");
  const n=requests.length;
  await w.preview();
  if(baseline){
    assert.deepEqual(requests.slice(n),[["preview",""]]);
    assert.equal(w.state.current.view.warehouse,"");
  }else{
    assert.equal(requests.length,n,"typed whitespace cannot request all warehouses");
    assert.equal(w.state.current,null);
  }
});
test("catalog-listed exact warehouse retains trailing whitespace",async()=>{
  const {w,requests}=await start();
  w.selectWarehouse("深圳 ");
  await w.preview();
  assert.deepEqual(requests.at(-1),["preview",baseline?"深圳":"深圳 "]);
  assert.equal(w.state.current.view.warehouse,baseline?"深圳":"深圳 ");
});
test("local invalid-file selection invalidates stale preview; backend-only clear is requested in candidate",async()=>{
  const {w,requests}=await start();
  await w.preview();
  w.review();
  await w.import({name:"不是表格.txt",size:12});
  assert.equal(w.state.current,null);
  assert.equal(w.state.review,null);
  assert.equal(w.state.book,null);
  assert.equal(w.state.error,true);
  assert.equal(requests.some(([op])=>op==="reset"),!baseline);
});
test("late completion after confirmed Stop can neither download nor claim delivery",async()=>{
  const exportPending=later();
  const {w}=await start({export:()=>exportPending.promise});
  await w.preview();
  w.review();
  let output=0;
  const download=w.download(()=>output++);
  await w.stop();
  const stopped=w.state.status;
  exportPending.resolve(new Blob(["PKxx"]));
  assert.equal(await download,false);
  assert.equal(output,0);
  assert.equal(w.state.status,stopped);
  assert.equal(w.state.current,null);
});
test("failed Stop stays blocked and an explicit retry recovers",async()=>{
  let stops=0, imports=0;
  const {w}=await start({
    stop:async()=>{if(++stops===1)throw new Error("offline synthetic");return {ok:true};},
    import:async()=>{imports++;return book;},
  });
  await w.stop();
  assert.equal(w.state.stopFailed,true);
  await w.import(file);
  assert.equal(imports,1,"a failed stop cannot be bypassed by importing");
  await w.stop();
  await w.import(file);
  assert.equal(imports,2);
});
