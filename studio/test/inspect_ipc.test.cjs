'use strict';
// Exercise actual authenticated main handler, with the trusted compiler
// invocation mocked only to measure arguments/interlock. No code executes.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const sync=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const vm=require('node:vm');
const {createRequire}=require('node:module');
const {pathToFileURL}=require('node:url');
const studio=path.resolve(__dirname,'..');
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};}
test('actual inspect IPC requires exact mode/source, packaged compiler, authenticated frame and busy interlock',async t=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'studio-inspect-ipc-'));t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const resource=path.join(root,'resources'),pinned=path.join(resource,'compiler',process.platform==='win32'?'dur-genesis.exe':'dur-genesis');
  await fs.mkdir(path.dirname(pinned),{recursive:true});await fs.writeFile(pinned,'fixture');
  const handlers=new Map(),calls=[],saveQueue=[],saveCalls=[],ready=deferred(),pending=deferred();let window;
  class FakeWindow {
    constructor(){this.webContents={mainFrame:{url:''},setWindowOpenHandler(){},on(){}};window=this;}
    on(){} async loadFile(file){this.webContents.mainFrame.url=pathToFileURL(file).href;} show(){ready.resolve();}
  }
  const electron={app:{isPackaged:true,whenReady:()=>Promise.resolve(),on(){},quit(){},exit(code){ready.reject(new Error('startup exit '+code));},getPath:()=>root},
    BrowserWindow:FakeWindow,dialog:{showOpenDialog:async()=>{throw Error('no chooser expected');},showMessageBoxSync:()=>0,showSaveDialog:async(_w,opts)=>{saveCalls.push(opts);return await saveQueue.shift();}},
    ipcMain:{handle:(channel,fn)=>handlers.set(channel,fn)},session:{defaultSession:{setPermissionRequestHandler(){},webRequest:{onBeforeRequest(){}}}},
    Menu:{setApplicationMenu(){},buildFromTemplate:()=>[]}};
  const real=require('../core.cjs'),core={...real,inspectTyped:async (...args)=>{calls.push(args);if(args[1]==='ir')return {ok:true,mode:'ir',stdout:'DURIR 8 i64-bool-checked\nfn main 0 1 i64\nconst 42\nret\nend\n',stderr:'',elapsed:0};return await pending.promise;}};
  const fakeProcess={argv:[],platform:process.platform,resourcesPath:resource,env:{DUR_GENESIS_PATH:path.join(root,'untrusted')},cwd:()=>root};
  const filename=path.join(studio,'main.cjs'),local=createRequire(filename);
  vm.runInNewContext(sync.readFileSync(filename,'utf8'),{require:name=>name==='electron'?electron:name==='./core.cjs'?core:local(name),
    __dirname:studio,__filename:filename,process:fakeProcess,console,Buffer,TextDecoder,URL,setTimeout,clearTimeout,Date},{filename});
  await ready.promise;
  const event={sender:window.webContents,senderFrame:window.webContents.mainFrame};
  const invoke=(...args)=>handlers.get('dur:inspectTyped')(event,...args);
  const source='int main(){return 42;}';
  for(const args of [[],['ir',source,'/tmp/out'],['shell',source],['ir',{}],['ir','x'.repeat(65537)]])
    await assert.rejects(invoke(...args));
  await assert.rejects(handlers.get('dur:inspectTyped')({sender:{},senderFrame:event.senderFrame},'ir',source));
  assert.equal(calls.length,0);
  const ongoing=invoke('arm64-linux',source);
  for(let i=0;i<100&&calls.length===0;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(calls.length,1);assert.deepEqual(calls[0],[pinned,'arm64-linux',source]);
  assert.equal((await invoke('ir',source)).ok,false);
  await assert.rejects(handlers.get('dur:execute')(event,'run',source,'legacy'));
  await assert.rejects(handlers.get('dur:morphPreview')(event,'c',source));
  const result={ok:true,mode:'arm64-linux',stdout:'; DUR Genesis Turbo IR8 typed v1\nsource_filename = "genesis_typed"\ntarget triple = "aarch64-unknown-linux-gnu"\n',stderr:'',elapsed:0};
  pending.resolve(result);const first=await ongoing;assert.equal(first.ok,true);assert.equal(first.stdout,result.stdout);assert.equal(first.sourceSpans.length,0);assert.match(first.receipt,/^[a-f0-9-]{36}$/);
  const ir=await invoke('ir',source);assert.equal(ir.ok,true);assert.equal(ir.sourceSpans.length,1);assert.equal(ir.sourceSpans[0].name,'main');
  const save=(...args)=>handlers.get('dur:saveInspection')(event,...args);
  const invalidate=(...args)=>handlers.get('dur:invalidateInspection')(event,...args);
  await assert.rejects(save(ir.receipt,root));await assert.rejects(invalidate(root));
  assert.equal((await save(first.receipt)).ok,false);assert.equal(saveCalls.length,0);
  saveQueue.push({canceled:true});assert.equal((await save(ir.receipt)).status,'cancelled');
  const output=path.join(root,'module.durir');saveQueue.push({canceled:false,filePath:output});
  assert.equal((await save(ir.receipt)).status,'saved');assert.equal(await fs.readFile(output,'utf8'),ir.stdout);
  saveQueue.push({canceled:false,filePath:output});assert.equal((await save(ir.receipt)).status,'error');
  assert.equal(await fs.readFile(output,'utf8'),ir.stdout);
  const held=deferred();saveQueue.push(held.promise);const late=save(ir.receipt);
  for(let i=0;i<100&&saveCalls.length<4;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(saveCalls.length,4);await invalidate();
  const stale=path.join(root,'stale.durir');held.resolve({canceled:false,filePath:stale});
  assert.equal((await late).status,'error');await assert.rejects(fs.stat(stale));
  assert.equal((await save(ir.receipt)).ok,false);assert.equal(saveCalls.length,4);
});
