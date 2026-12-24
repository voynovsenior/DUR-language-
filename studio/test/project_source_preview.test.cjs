'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const sync=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const {createHash}=require('node:crypto');
const core=require('../core.cjs');
const {createDpmPanel}=require('../dpm_panel.js');
const digest=text=>createHash('sha256').update(text).digest('hex');
const text='// Привет 🌌\r\nint main(){return 42;}\r\n';
const base={profile:'genesis-typed-project-inventory-v1',project:'sample',version:'0.1.0',manifest_format:2,lock_verified:true,
  manifest_sha256:'a'.repeat(64),ir_sha256:'b'.repeat(64),lock_sha256:'c'.repeat(64),
  sources:[{file:'main.dur',sha256:digest(text)}]};
const receipt='12345678-1234-1234-1234-123456789abc';
async function temp(t){const d=await fs.mkdtemp(path.join(os.tmpdir(),'studio-source-preview-test-'));t.after(()=>fs.rm(d,{recursive:true,force:true}));return await fs.realpath(d);}
test('strict index/receipt metadata cannot introduce path, invalid digest or extra file',async()=>{
  for(const [report,index] of [[base,-1],[base,1],[base,'0'],[{...base,sources:[{file:'../private.dur',sha256:'a'.repeat(64)}]},0],
    [{...base,sources:[{file:'main.dur',sha256:'0'.repeat(63)}]},0],[{...base,lock_verified:false},0]])
    assert.equal((await core.previewProjectSource('unused','/unused',report,index,()=>true)).ok,false);
});
test('exact two inventory replays and raw SHA-bound UTF8 snapshot; TOCTOU/stale digest refused',{skip:process.platform==='win32'},async t=>{
  const dir=await temp(t),project=path.join(dir,'project'),binary=path.join(dir,'fixture'),log=path.join(dir,'log');
  await fs.mkdir(project);const source=path.join(project,'main.dur');await fs.writeFile(source,text);
  await fs.writeFile(binary,'#!/usr/bin/env node\n'+
    'const fs=require("node:fs"),a=process.argv.slice(2),log='+JSON.stringify(log)+';fs.appendFileSync(log,JSON.stringify(a)+"\\n");'+
    'const n=fs.readFileSync(log,"utf8").trim().split("\\n").length;'+
    'const report='+JSON.stringify(base)+';if(fs.existsSync(a[3]+"/changed")&&n%2===0)report.lock_sha256="f".repeat(64);'+
    'process.stdout.write(JSON.stringify(report)+"\\n");\n',{mode:0o700});
  const result=await core.previewProjectSource(binary,project,base,0,()=>true);
  assert.equal(result.ok,true,result.stderr);assert.equal(result.text,text);assert.equal(result.sha256,digest(text));
  assert.deepEqual((await fs.readFile(log,'utf8')).trim().split('\n').map(JSON.parse),Array(2).fill(['typed','project','inventory',project]));
  assert.equal(await fs.readFile(source,'utf8'),text);
  await fs.writeFile(path.join(project,'changed'),'yes');
  const stale=await core.previewProjectSource(binary,project,base,0,()=>true);
  assert.equal(stale.ok,false);assert.equal(stale.text,'');assert.equal(stale.file,null);assert.equal(stale.sha256,null);
  await fs.rm(path.join(project,'changed'));
  await fs.writeFile(source,'different');const mismatch=await core.previewProjectSource(binary,project,base,0,()=>true);
  assert.equal(mismatch.ok,false);assert.equal(mismatch.text,'');assert.equal(await fs.readFile(source,'utf8'),'different');
});
test('preload permits only opaque receipt and ordinal, invalidation no args',()=>{
  let publicApi;const calls=[];
  vm.runInNewContext(sync.readFileSync(path.join(__dirname,'../preload.cjs'),'utf8'),{require:name=>{
    assert.equal(name,'electron');return {contextBridge:{exposeInMainWorld:(_name,api)=>{publicApi=api;}},ipcRenderer:{invoke:(...args)=>{calls.push(args);}}};
  }});
  publicApi.previewInventorySource(receipt,0);publicApi.invalidateInventory();
  for(const args of [[],[receipt,'main.dur'],[receipt,0,'/private/path'],['/private/path',0],[receipt,8],[receipt,-1]])assert.throws(()=>publicApi.previewInventorySource(...args));
  assert.throws(()=>publicApi.invalidateInventory(receipt));
  assert.deepEqual(calls,[['dur:previewInventorySource',receipt,0],['dur:invalidateInventory']]);
});
test('actual inventory renderer explicit preview receipt/ordinal, text only and stale clearing',async()=>{
  const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,children:[],
    setAttribute(){},replaceChildren(...kids){this.children=kids;},append(...kids){this.children.push(...kids);}});
  const obj=Object.fromEntries(['panel','toggle','pick','run','inventory','profileSelect','selectedLabel','status','results'].map(n=>[n,make()]));
  const calls=[];let resolve;
  const panel=createDpmPanel({...obj,document:{createElement:()=>make()},api:{
    pickTestProject:async profile=>({selected:true,profile,name:'sample'}),
    inventoryProject:async()=>({ok:true,status:'locked',profile:'typed',report:base,receipt}),
    invalidateInventory:async()=>{calls.push(['invalidate']);},
    previewInventorySource:(...args)=>{calls.push(args);return new Promise(r=>{resolve=r;});}
  }});
  panel.open();obj.profileSelect.value='typed';obj.profileSelect.onchange();await obj.pick.onclick();await obj.inventory.onclick();
  const row=()=>obj.results.children.find(x=>x.className==='dpm-inventory-source');
  const button=()=>row().children.find(x=>x.className==='dpm-preview-button');
  const result={ok:true,status:'previewed',file:'main.dur',sha256:digest(text),text,stderr:'',receipt,profile:'typed'};
  assert.equal(calls.length,0);const show=button().onclick();assert.deepEqual(calls[0],[receipt,0]);resolve(result);await show;
  assert.equal(obj.results.children.find(x=>x.className==='dpm-source-preview').children[1].textContent,text);
  const stale=button().onclick();panel.close();resolve(result);await stale;assert.equal(obj.results.children.length,0);
  assert.ok(calls.some(x=>x[0]==='invalidate'));
  panel.open();await obj.pick.onclick();await obj.inventory.onclick();const fail=button().onclick();
  resolve({...result,sha256:'0'.repeat(64)});await fail;assert.equal(obj.results.children.length,0);assert.equal(obj.status.className,'error');
});
test('actual compiler V3 preview verifies full lock even if selected main unchanged; relock requires new inventory',{skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const bin=path.resolve(process.env.DUR_GENESIS_PATH),dir=await temp(t);
  const manifest='DURPROJECT 3\nname source-preview\nversion 0.1.0\nprofile typed\nentry main.dur\nmodule alpha.dur\n';
  const main='// Привет 🌌\r\nint main(){return answer();}\r\n',alpha='int answer(){return 42;}\n';
  for(const [f,s] of [['dur.project',manifest],['main.dur',main],['alpha.dur',alpha]])await fs.writeFile(path.join(dir,f),s);
  const lock=()=>execFileSync(bin,['typed','project','lock',dir],{shell:false});
  lock();const report=(await core.runProjectInventory(bin,dir)).report;
  const before=await fs.readFile(path.join(dir,'dur.lock'),'utf8');
  for(const [i,s] of [main,alpha].entries()){
    const result=await core.previewProjectSource(bin,dir,report,i,()=>true);
    assert.equal(result.ok,true,result.stderr);assert.equal(result.text,s);assert.equal(result.sha256,digest(s));
  }
  assert.equal(await fs.readFile(path.join(dir,'dur.lock'),'utf8'),before);
  await fs.writeFile(path.join(dir,'alpha.dur'),'int answer(){return 41;}\n');
  const stale=await core.previewProjectSource(bin,dir,report,0,()=>true);
  assert.equal(stale.ok,false);assert.equal(stale.text,'');assert.equal(await fs.readFile(path.join(dir,'main.dur'),'utf8'),main);
  assert.equal(await fs.readFile(path.join(dir,'dur.lock'),'utf8'),before);
  await fs.rm(path.join(dir,'dur.lock'));lock();
  assert.equal((await core.previewProjectSource(bin,dir,report,0,()=>true)).ok,false);
  const renewed=(await core.runProjectInventory(bin,dir)).report;
  assert.equal((await core.previewProjectSource(bin,dir,renewed,0,()=>true)).text,main);
});
