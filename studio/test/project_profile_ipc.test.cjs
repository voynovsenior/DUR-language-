'use strict';
// Independent headless qualification of the actual main/preload source.
// Fake Electron replaces only the OS window/dialog. Filesystem and IPC
// handler bodies are real. No renderer-selected command is ever executed.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const sync=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const vm=require('node:vm');
const {createRequire}=require('node:module');
const {pathToFileURL}=require('node:url');
const {execFileSync}=require('node:child_process');
const studio=path.resolve(__dirname,'..');
const genesis=process.env.DUR_GENESIS_PATH && path.resolve(process.env.DUR_GENESIS_PATH);
const settle=()=>new Promise(resolve=>setImmediate(resolve));

function deferred(){
  let resolve,reject; const promise=new Promise((a,b)=>{resolve=a;reject=b;});
  return {promise,resolve,reject};
}
function loadModule(filename,override){
  const filenameAbs=path.join(studio,filename);
  const local=createRequire(filenameAbs);
  const module={exports:{}};
  const context={module,exports:module.exports,require:name=>Object.hasOwn(override,name)?override[name]:local(name),
    __dirname:studio,__filename:filenameAbs,process,console,Buffer,TextDecoder,Date,
    setTimeout,clearTimeout,URL};
  vm.runInNewContext(sync.readFileSync(filenameAbs,'utf8'),context,{filename:filenameAbs});
  return module.exports;
}
async function harness(t){
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'studio-ipc-audit-'));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const chosen=path.join(root,'project A'); const second=path.join(root,'project B');
  await fs.mkdir(chosen);await fs.mkdir(second);
  // Only test project metadata; the mocked core is not allowed to launch.
  await fs.writeFile(path.join(chosen,'main.dur'),'int main(){return 42;}');
  await fs.writeFile(path.join(second,'main.dur'),'int main(){return 0;}');
  const handlers=new Map(),calls=[],inventoryCalls=[],previewCalls=[],lockCalls=[],verificationCalls=[],traceCalls=[],diagnosticCalls=[],confirmations=[],dialogs=[],openQueue=[];
  const ready=deferred(); let window;
  class FakeWindow {
    constructor(){
      const frame={url:''};
      this.webContents={mainFrame:frame,setWindowOpenHandler(){},on(){}};
      window=this;
    }
    on(){}
    async loadFile(file){ this.webContents.mainFrame.url=pathToFileURL(file).href; }
    show(){ready.resolve();}
  }
  const fakeElectron={
    app:{isPackaged:true,whenReady:()=>Promise.resolve(),on(){},quit(){},exit(code){ready.reject(new Error('startup exit '+code));},
      getPath:()=>root},
    BrowserWindow:FakeWindow,
    dialog:{showOpenDialog:async(_w,opts)=>{
      dialogs.push(opts); assert.ok(openQueue.length,'unexpected picker');
      return await openQueue.shift();
    },showMessageBox:async(_w,opts)=>{dialogs.push(opts);assert.ok(confirmations.length);return await confirmations.shift();},showMessageBoxSync:()=>0},
    ipcMain:{handle:(channel,fn)=>{assert.ok(!handlers.has(channel));handlers.set(channel,fn);}},
    session:{defaultSession:{setPermissionRequestHandler(){},webRequest:{onBeforeRequest(){}}}},
    Menu:{setApplicationMenu(){},buildFromTemplate:()=>[]}
  };
  let runner=async (binary,selected)=>({ok:true,status:'passed',report:{project:path.basename(selected)},stderr:'',elapsed:0});
  let inventoryRunner=async()=>({ok:true,status:'locked',report:{profile:'genesis-typed-project-inventory-v1'},stderr:'',elapsed:0});
  let previewRunner=async()=>({ok:true,status:'previewed',file:'main.dur',sha256:'d'.repeat(64),text:'int main(){return 42;}',stderr:'',elapsed:0});
  let traceRunner=async()=>({ok:true,profile:"typed",report:{trace:[]},stderr:"",elapsed:1});
  let diagnosticRunner=async()=>({profile:"typed",status:"valid",message:"OK",byte:null,functions:1,elapsed:1});
  const realCore=require(path.join(studio,'core.cjs'));
  const core={...realCore,runProjectTests:(binary,selected,...extra)=>{
    calls.push({binary,selected,extra}); return runner(binary,selected,...extra);
  },runProjectInventory:(binary,selected,...extra)=>{inventoryCalls.push({binary,selected,extra});return inventoryRunner(binary,selected);},previewProjectSource:(...args)=>{previewCalls.push(args);return previewRunner(...args);},createProjectLock:async(...args)=>{lockCalls.push(args);return {ok:true,status:"created",report:{lock_verified:true},stderr:"",elapsed:1};},verifyProjectPinned:async(...args)=>{verificationCalls.push(args);return {ok:true,status:"verified",report:{executed:false},stderr:"",elapsed:1};},recordTypedTimeline:async(...args)=>{traceCalls.push(args);return traceRunner(...args);},diagnoseTyped:async(...args)=>{diagnosticCalls.push(args);return diagnosticRunner(...args);}};
  // Actual packaged path; malicious development override must be ignored.
  const fakeProcess={argv:[],platform:process.platform,resourcesPath:path.join(root,'resources'),
    env:{DUR_GENESIS_PATH:path.join(root,'untrusted-compiler')},cwd:()=>root};
  await fs.mkdir(path.join(fakeProcess.resourcesPath,'compiler'),{recursive:true});
  const pinned=path.join(fakeProcess.resourcesPath,'compiler',process.platform==='win32'?'dur-genesis.exe':'dur-genesis');
  await fs.writeFile(pinned,'fixture only');
  const filename=path.join(studio,'main.cjs'),local=createRequire(filename);
  vm.runInNewContext(sync.readFileSync(filename,'utf8'),{
    require:name=>name==='electron'?fakeElectron:name==='./core.cjs'?core:local(name),
    __dirname:studio,__filename:filename,process:fakeProcess,console,Buffer,TextDecoder,URL,
    setTimeout,clearTimeout,Date,
  },{filename});
  await ready.promise;
  const event={sender:window.webContents,senderFrame:window.webContents.mainFrame};
  const invoke=(name,...args)=>handlers.get('dur:'+name)(event,...args);
  const choose=(folder)=>openQueue.push({canceled:false,filePaths:[folder]});
  const cancel=()=>openQueue.push({canceled:true,filePaths:[]});
  return {root,chosen,second,pinned,calls,inventoryCalls,previewCalls,lockCalls,verificationCalls,traceCalls,diagnosticCalls,confirmations,dialogs,openQueue,handlers,event,invoke,choose,cancel,setRunner:f=>runner=f,setInventoryRunner:f=>inventoryRunner=f,setPreviewRunner:f=>previewRunner=f,setTraceRunner:f=>traceRunner=f,setDiagnosticRunner:f=>diagnosticRunner=f};
}
async function safeFailure(action){
  try{
    const result=await action();
    assert.ok(result===null||result===false||(result&&(
      result.ok===false||result.selected===false||result.status==='error'||result.error)), 'expected safe refusal');
  }catch(error){
    if(error && error.code==='ERR_ASSERTION') throw error;
  }
}

test('explicit typed IPC binds picker profile; wrong enum/path or mismatched selection cannot launch',async t=>{
  const h=await harness(t);
  await safeFailure(()=>h.invoke('pickTestProject','unknown'));
  await safeFailure(()=>h.invoke('pickTestProject',h.second));
  await safeFailure(()=>h.invoke('pickTestProject','typed',h.second));
  await safeFailure(()=>h.invoke('testProject','typed'));
  assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);
  h.choose(h.chosen);const picked=await h.invoke('pickTestProject','typed');
  assert.equal(picked.profile,'typed');assert.equal(picked.selected,true);
  assert.equal(picked.name,path.basename(h.chosen));assert.equal(h.calls.length,0);
  assert.ok(!JSON.stringify(picked).includes(h.root));
  await safeFailure(()=>h.invoke('testProject','legacy'));
  await safeFailure(()=>h.invoke('testProject','typed')); // mismatch invalidates choice
  assert.equal(h.calls.length,0);
  h.choose(h.second);await h.invoke('pickTestProject','typed');
  h.setRunner(async()=>({ok:true,status:'passed',report:{profile:'genesis-typed-project-test-v1'},stderr:'',elapsed:0}));
  const result=await h.invoke('testProject','typed');
  assert.equal(result.profile,'typed');assert.equal(result.ok,true);assert.equal(h.calls.length,1);
  assert.equal(h.calls[0].selected,await fs.realpath(h.second));
  assert.equal(h.calls[0].binary,h.pinned);assert.deepEqual(h.calls[0].extra,['typed']);
  h.cancel();const canceled=await h.invoke('pickTestProject','typed');
  assert.equal(canceled.profile,'typed');assert.equal(canceled.selected,false);
  await safeFailure(()=>h.invoke('testProject','typed'));assert.equal(h.calls.length,1);
});
test('explicit legacy uses only legacy and preserves single-flight and dirty invalidation across profiles',async t=>{
  const h=await harness(t);
  h.choose(h.chosen);await h.invoke('pickTestProject','legacy');
  h.setRunner(async()=>({ok:true,status:'passed',report:{profile:'genesis-project-test-v1'},stderr:'',elapsed:0}));
  const result=await h.invoke('testProject','legacy');assert.equal(result.profile,'legacy');assert.equal(result.status,'passed');
  assert.equal(h.calls.length,1);
  const gate=deferred();h.setRunner(()=>gate.promise);const pending=h.invoke('testProject','legacy');
  for(let i=0;i<100&&h.calls.length<2;i++)await new Promise(r=>setTimeout(r,2));
  assert.equal(h.calls.length,2);
  await safeFailure(()=>h.invoke('pickTestProject','typed'));
  await safeFailure(()=>h.invoke('testProject','typed'));
  assert.equal(h.dialogs.length,1);assert.equal(h.calls.length,2);
  await h.invoke('dirty',true);await h.invoke('dirty',false);
  gate.resolve({ok:true,status:'passed',report:{profile:'genesis-project-test-v1'},stderr:'',elapsed:0});
  const stale=await pending;assert.equal(stale.status,'error');assert.equal(stale.report,null);assert.equal(stale.profile,'legacy');
});
test('actual preload allows only profile enum arguments, no path or extra arguments',async()=>{
  let publicApi;const calls=[];
  loadModule('preload.cjs',{electron:{contextBridge:{exposeInMainWorld:(name,api)=>{assert.equal(name,'studio');publicApi=api;}},
    ipcRenderer:{invoke:(...args)=>{calls.push(args);return Promise.resolve(null);}}}});
  await publicApi.pickTestProject('typed');await publicApi.testProject('typed');
  await publicApi.pickTestProject('legacy');await publicApi.testProject('legacy');
  assert.deepEqual(calls,[['dur:pickTestProject','typed'],['dur:testProject','typed'],['dur:pickTestProject','legacy'],['dur:testProject','legacy']]);
  await safeFailure(()=>publicApi.pickTestProject('/private/path'));
  await safeFailure(()=>publicApi.testProject('typed','--out'));
  assert.equal(calls.length,4);
  await publicApi.createProjectLock("typed");
  await safeFailure(()=>publicApi.createProjectLock("legacy"));
  await safeFailure(()=>publicApi.createProjectLock("typed","/private/path"));
  await safeFailure(()=>publicApi.createProjectLock());
  assert.deepEqual(calls.at(-1),["dur:createProjectLock","typed"]);assert.equal(calls.length,5);
  await publicApi.verifyProjectPinned("typed","a".repeat(64),"2");
  await safeFailure(()=>publicApi.verifyProjectPinned("typed","a".repeat(64),"2","/private/path"));
  await safeFailure(()=>publicApi.verifyProjectPinned("legacy","a".repeat(64),"2"));
  await safeFailure(()=>publicApi.verifyProjectPinned("typed","a".repeat(64),"65537"));
  assert.deepEqual(calls.at(-1),["dur:verifyProjectPinned","typed","a".repeat(64),"2"]);assert.equal(calls.length,6);
  await publicApi.traceTyped("int main(){return 42;}");
  await safeFailure(()=>publicApi.traceTyped("x","--trace"));await safeFailure(()=>publicApi.traceTyped());
  await publicApi.invalidateTrace();await safeFailure(()=>publicApi.invalidateTrace("path"));
  assert.deepEqual(calls.slice(-2),[["dur:traceTyped","int main(){return 42;}"],["dur:invalidateTrace"]]);assert.equal(calls.length,8);
  await publicApi.diagnoseTyped("int main(){return 42;}");
  await safeFailure(()=>publicApi.diagnoseTyped("x","--run"));await safeFailure(()=>publicApi.diagnoseTyped());
  await publicApi.invalidateDiagnostics();await safeFailure(()=>publicApi.invalidateDiagnostics("path"));
  assert.deepEqual(calls.slice(-2),[["dur:diagnoseTyped","int main(){return 42;}"],["dur:invalidateDiagnostics"]]);assert.equal(calls.length,10);
});

test('actual inventory IPC requires typed picker, selected canonical path, single flight and fresh disk snapshot',async t=>{
  const h=await harness(t);
  await safeFailure(()=>h.invoke('inventoryProject','typed'));
  await safeFailure(()=>h.invoke('inventoryProject','legacy'));
  await safeFailure(()=>h.invoke('inventoryProject','typed',h.second));
  await safeFailure(()=>h.handlers.get('dur:inventoryProject')({sender:{},senderFrame:h.event.senderFrame},'typed'));
  assert.equal(h.inventoryCalls.length,0);
  h.choose(h.chosen);await h.invoke('pickTestProject','legacy');await safeFailure(()=>h.invoke('inventoryProject','typed'));
  assert.equal(h.inventoryCalls.length,0);
  h.choose(h.second);await h.invoke('pickTestProject','typed');
  await h.invoke('dirty',true);await safeFailure(()=>h.invoke('inventoryProject','typed'));await h.invoke('dirty',false);
  assert.equal(h.inventoryCalls.length,0);
  const ok=await h.invoke('inventoryProject','typed');assert.equal(ok.status,'locked');assert.equal(ok.profile,'typed');
  assert.equal(h.inventoryCalls.length,1);assert.equal(h.inventoryCalls[0].binary,h.pinned);
  assert.equal(h.inventoryCalls[0].selected,await fs.realpath(h.second));assert.deepEqual(h.inventoryCalls[0].extra,[]);
  assert.equal(h.calls.length,0);assert.ok(!JSON.stringify(ok).includes(h.root));
  const gate=deferred();h.setInventoryRunner(()=>gate.promise);const pending=h.invoke('inventoryProject','typed');
  for(let i=0;i<100&&h.inventoryCalls.length<2;i++)await new Promise(r=>setTimeout(r,2));
  assert.equal(h.inventoryCalls.length,2);
  await safeFailure(()=>h.invoke('testProject','typed'));
  await safeFailure(()=>h.invoke('inventoryProject','typed'));
  await safeFailure(()=>h.invoke('pickTestProject','typed'));
  await h.invoke('dirty',true);await h.invoke('dirty',false);
  gate.resolve({ok:true,status:'locked',report:{profile:'genesis-typed-project-inventory-v1'},stderr:'',elapsed:0});
  const stale=await pending;assert.equal(stale.status,'error');assert.equal(stale.report,null);
  assert.equal(h.calls.length,0);
});

test('actual source preview IPC uses retained report/index, rejects forgery and stale receipt during read',async t=>{
  const h=await harness(t);
  const report={profile:'genesis-typed-project-inventory-v1',project:'sample',version:'0.1.0',manifest_format:2,lock_verified:true,
    manifest_sha256:'a'.repeat(64),ir_sha256:'b'.repeat(64),lock_sha256:'c'.repeat(64),sources:[{file:'main.dur',sha256:'d'.repeat(64)}]};
  h.setInventoryRunner(async()=>({ok:true,status:'locked',report,stderr:'',elapsed:0}));
  h.choose(h.chosen);await h.invoke('pickTestProject','typed');
  const inventory=await h.invoke('inventoryProject','typed');assert.equal(inventory.ok,true);
  const receipt=inventory.receipt;assert.match(receipt,/^[a-f0-9-]{36}$/);
  for(const args of [[receipt,'main.dur'],[receipt,0,h.second],[receipt,8],['12345678-1234-1234-1234-123456789abc',0],[receipt,1]])
    await safeFailure(()=>h.invoke('previewInventorySource',...args));
  await safeFailure(()=>h.handlers.get('dur:previewInventorySource')({sender:{},senderFrame:h.event.senderFrame},receipt,0));
  assert.equal(h.previewCalls.length,0);
  const result=await h.invoke('previewInventorySource',receipt,0);assert.equal(result.ok,true);assert.equal(result.receipt,receipt);
  assert.equal(h.previewCalls.length,1);assert.equal(h.previewCalls[0][0],h.pinned);assert.equal(h.previewCalls[0][1],await fs.realpath(h.chosen));
  assert.deepEqual(h.previewCalls[0][2],report);assert.equal(h.previewCalls[0][3],0);assert.equal(typeof h.previewCalls[0][4],'function');
  const gate=deferred();h.setPreviewRunner(()=>gate.promise);const pending=h.invoke('previewInventorySource',receipt,0);
  for(let i=0;i<100&&h.previewCalls.length<2;i++)await new Promise(r=>setTimeout(r,2));
  assert.equal(h.previewCalls.length,2);
  await safeFailure(()=>h.invoke('inventoryProject','typed'));await safeFailure(()=>h.invoke('previewInventorySource',receipt,0));
  await h.invoke('invalidateInventory');gate.resolve({ok:true,status:'previewed',file:'main.dur',sha256:'d'.repeat(64),text:'secret old',stderr:'',elapsed:0});
  const stale=await pending;assert.equal(stale.ok,false);assert.equal(stale.text,'');
  await safeFailure(()=>h.invoke('previewInventorySource',receipt,0));assert.equal(h.previewCalls.length,2);
  const fresh=await h.invoke('inventoryProject','typed');assert.notEqual(fresh.receipt,receipt);
  await h.invoke('dirty',true);await safeFailure(()=>h.invoke('previewInventorySource',fresh.receipt,0));
  assert.equal(h.previewCalls.length,2);
});
test('first lock IPC uses canonical root only, native confirmation defaults cancel; stale/dirty/existing rejected',async t=>{
  const h=await harness(t);
  await assert.rejects(h.invoke('createProjectLock',h.chosen));
  await assert.rejects(h.invoke('createProjectLock','typed',h.chosen));
  assert.equal((await h.invoke('createProjectLock','typed')).status,'error');
  h.choose(h.chosen);await h.invoke('pickTestProject','legacy');
  assert.equal((await h.invoke('createProjectLock','typed')).status,'error');
  h.choose(h.chosen);await h.invoke('pickTestProject','typed');
  assert.equal(h.lockCalls.length,0);
  await h.invoke('dirty',true);assert.equal((await h.invoke('createProjectLock','typed')).status,'error');await h.invoke('dirty',false);
  h.confirmations.push({response:0});assert.equal((await h.invoke('createProjectLock','typed')).status,'cancelled');
  assert.equal(h.lockCalls.length,0);assert.equal(h.dialogs.at(-1).defaultId,0);assert.equal(h.dialogs.at(-1).cancelId,0);
  assert.match(h.dialogs.at(-1).detail,/dur.lock|lock/);
  const lock=path.join(h.chosen,'dur.lock');await fs.writeFile(lock,'prior');
  assert.equal((await h.invoke('createProjectLock','typed')).status,'exists');assert.equal(await fs.readFile(lock,'utf8'),'prior');await fs.unlink(lock);
  const confirmation=deferred();h.confirmations.push(confirmation.promise);
  const pending=h.invoke('createProjectLock','typed');
  while(h.confirmations.length)await settle();
  await h.invoke('invalidateInventory');confirmation.resolve({response:1});
  assert.equal((await pending).status,'error');assert.equal(h.lockCalls.length,0);
  h.confirmations.push({response:1});const created=await h.invoke('createProjectLock','typed');
  assert.equal(created.status,'created');
  assert.equal(h.lockCalls[0][0],h.pinned);assert.equal(h.lockCalls[0][1],await fs.realpath(h.chosen));
  assert.equal(typeof h.lockCalls[0][2],'function');
});
test('pinned verify IPC accepts only explicit independent digest/budget and canonical typed selection',async t=>{
  const h=await harness(t),sha='a'.repeat(64);
  for(const args of [['typed',sha,'2',h.chosen],['legacy',sha,'2'],['typed',sha,'0'],['typed','!', '2']])
    await assert.rejects(h.invoke('verifyProjectPinned',...args));
  assert.equal((await h.invoke('verifyProjectPinned','typed',sha,'2')).status,'error');
  h.choose(h.chosen);await h.invoke('pickTestProject','legacy');
  assert.equal((await h.invoke('verifyProjectPinned','typed',sha,'2')).status,'error');
  h.choose(h.chosen);await h.invoke('pickTestProject','typed');
  await h.invoke('dirty',true);assert.equal((await h.invoke('verifyProjectPinned','typed',sha,'2')).status,'error');await h.invoke('dirty',false);
  assert.equal(h.verificationCalls.length,0);
  const r=await h.invoke('verifyProjectPinned','typed',sha,'2');assert.equal(r.status,'verified');assert.equal(r.profile,'typed');
  assert.deepEqual(h.verificationCalls[0].slice(0,4),[h.pinned,await fs.realpath(h.chosen),sha,'2']);
  assert.equal(typeof h.verificationCalls[0][4],'function');
  assert.equal(h.lockCalls.length,0);assert.equal(h.calls.length,0);
});
test('Time Machine IPC sets fixed compiler and source only; concurrent or stale record refused',async t=>{
  const h=await harness(t),src='int main(){return 42;}';
  await assert.rejects(h.invoke('traceTyped',src,'--trace','4096'));await assert.rejects(h.invoke('traceTyped',null));
  const result=await h.invoke('traceTyped',src);assert.equal(result.ok,true);assert.deepEqual(h.traceCalls[0],[h.pinned,src]);
  const gate=deferred();h.setTraceRunner(()=>gate.promise);const pending=h.invoke('traceTyped',src);
  while(h.traceCalls.length<2)await settle();
  assert.equal((await h.invoke('traceTyped',src)).ok,false);
  await h.invoke('invalidateTrace');gate.resolve({ok:true,profile:'typed',report:{trace:[]},stderr:'',elapsed:1});
  assert.equal((await pending).ok,false);
  assert.equal(h.traceCalls.length,2);
});
test('live diagnostics IPC fixed compiler and source only, stale or concurrent check refused',async t=>{
  const h=await harness(t),src='int main(){return 42;}';
  await assert.rejects(h.invoke('diagnoseTyped',src,'--run'));await assert.rejects(h.invoke('diagnoseTyped',null));
  const result=await h.invoke('diagnoseTyped',src);assert.equal(result.status,'valid');assert.deepEqual(h.diagnosticCalls[0],[h.pinned,src]);
  const gate=deferred();h.setDiagnosticRunner(()=>gate.promise);const pending=h.invoke('diagnoseTyped',src);
  while(h.diagnosticCalls.length<2)await settle();
  assert.equal((await h.invoke('diagnoseTyped',src)).status,'unavailable');
  await h.invoke('invalidateDiagnostics');gate.resolve({profile:'typed',status:'valid',message:'OK',byte:null,functions:1,elapsed:1});
  assert.equal((await pending).status,'unavailable');
  assert.equal(h.diagnosticCalls.length,2);
});
