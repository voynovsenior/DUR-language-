'use strict';
// Exercise actual authenticated main handler with native chooser mock and
// real filesystem reads; core subprocess mocked so no code is executed.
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
async function harness(t){
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'studio-import-ipc-'));t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const resource=path.join(root,'resources'),pinned=path.join(resource,'compiler',process.platform==='win32'?'dur-genesis.exe':'dur-genesis');
  await fs.mkdir(path.dirname(pinned),{recursive:true});await fs.writeFile(pinned,'fixture');
  const source=path.join(root,'safe.c'),ir=path.join(root,'sidecar.durir'),wrong=path.join(root,'wrong.exe');
  await fs.writeFile(source,'source\r\n');await fs.writeFile(ir,'IR8\n');await fs.writeFile(wrong,'not a C file');
  const handlers=new Map(),calls=[],dialogs=[],queue=[],ready=deferred();let window;
  class FakeWindow {
    constructor(){this.webContents={mainFrame:{url:''},setWindowOpenHandler(){},on(){}};window=this;}
    on(){} async loadFile(file){this.webContents.mainFrame.url=pathToFileURL(file).href;} show(){ready.resolve();}
  }
  const electron={app:{isPackaged:true,whenReady:()=>Promise.resolve(),on(){},quit(){},exit(code){ready.reject(new Error('startup exit '+code));},getPath:()=>root},
    BrowserWindow:FakeWindow,dialog:{showOpenDialog:async(_w,opts)=>{dialogs.push(opts);assert.ok(queue.length,'unexpected picker');return await queue.shift();},showMessageBoxSync:()=>0},
    ipcMain:{handle:(channel,fn)=>handlers.set(channel,fn)},session:{defaultSession:{setPermissionRequestHandler(){},webRequest:{onBeforeRequest(){}}}},
    Menu:{setApplicationMenu(){},buildFromTemplate:()=>[]}};
  const real=require('../core.cjs'),core={...real,importTyped:async (...args)=>{calls.push(args);return {ok:true,status:'imported',mode:args[1],language:args[2],stdout:'int main(){return 42;}',stderr:'',elapsed:0};}};
  const fakeProcess={argv:[],platform:process.platform,resourcesPath:resource,env:{DUR_GENESIS_PATH:path.join(root,'untrusted')},cwd:()=>root};
  const filename=path.join(studio,'main.cjs'),local=createRequire(filename);
  vm.runInNewContext(sync.readFileSync(filename,'utf8'),{require:name=>name==='electron'?electron:name==='./core.cjs'?core:local(name),
    __dirname:studio,__filename:filename,process:fakeProcess,console,Buffer,TextDecoder,URL,setTimeout,clearTimeout,Date},{filename});
  await ready.promise;
  const event={sender:window.webContents,senderFrame:window.webContents.mainFrame};
  const invoke=(...args)=>handlers.get('dur:importTypedFiles')(event,...args);
  const pick=filename=>({canceled:false,filePaths:[filename]}),cancel={canceled:true,filePaths:[]};
  return {source,ir,wrong,pinned,handlers,event,invoke,pick,cancel,queue,calls,dialogs};
}
test('actual main blocks arbitrary path/flags and foreign frames before chooser',async t=>{
  const h=await harness(t);
  for(const args of [[],['source','c',h.source],['metadata',h.ir],['shell','c'],['source',{}]])await assert.rejects(h.invoke(...args));
  await assert.rejects(h.handlers.get('dur:importTypedFiles')({sender:{},senderFrame:h.event.senderFrame},'source','c'));
  assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);
});
test('actual main cancellation and wrong extension never launch, metadata snapshots independently selected',async t=>{
  const h=await harness(t);
  h.queue.push(h.cancel);assert.equal((await h.invoke('source','c')).status,'cancelled');
  h.queue.push(h.pick(h.source),h.cancel);assert.equal((await h.invoke('metadata','c')).status,'cancelled');
  h.queue.push(h.pick(h.wrong));assert.equal((await h.invoke('source','c')).status,'error');
  assert.equal(h.calls.length,0);
  h.queue.push(h.pick(h.source),h.pick(h.ir));const result=await h.invoke('metadata','c');
  assert.equal(result.ok,true);assert.equal(result.mode,'metadata');assert.equal(h.calls.length,1);
  const [binary,mode,language,src,sidecar]=h.calls[0];
  assert.equal(binary,h.pinned);assert.equal(mode,'metadata');assert.equal(language,'c');
  assert.deepEqual(src,Buffer.from('source\r\n'));assert.deepEqual(sidecar,Buffer.from('IR8\n'));
  assert.equal(h.dialogs.at(-2).properties[0],'openFile');assert.equal(h.dialogs.at(-2).filters[0].extensions[0],'c');
  assert.equal(h.dialogs.at(-1).filters[0].extensions[0],'durir');
  assert.equal(await fs.readFile(h.source,'utf8'),'source\r\n');assert.equal(await fs.readFile(h.ir,'utf8'),'IR8\n');
});
test('actual main blocks concurrent import and preserves selected snapshot while sidecar dialog open',async t=>{
  const h=await harness(t),second=deferred();
  h.queue.push(h.pick(h.source),second.promise);
  const ongoing=h.invoke('metadata','c');
  for(let i=0;i<100&&h.dialogs.length<2;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(h.dialogs.length,2);
  assert.equal((await h.invoke('source','c')).status,'error');
  await fs.writeFile(h.source,'new source');second.resolve(h.pick(h.ir));
  assert.equal((await ongoing).status,'imported');assert.equal(h.calls.length,1);
  assert.equal(h.calls[0][3].toString(),'source\r\n');
  h.queue.push(h.pick(h.source));assert.equal((await h.invoke('source','c')).ok,true);
  assert.equal(h.calls[1][3].toString(),'new source');
});

test('actual main native chooser admits .js and .mjs only for restricted JS source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),js=path.join(dir,'source.js'),mjs=path.join(dir,'source.mjs');
 await fs.writeFile(js,'annotated js\n');await fs.writeFile(mjs,'annotated mjs\n');
 await assert.rejects(h.invoke('metadata','javascript'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);
 h.queue.push(h.pick(js),h.pick(mjs),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','javascript')).ok,true);assert.equal((await h.invoke('source','javascript')).ok,true);
 assert.equal((await h.invoke('source','javascript')).status,'error');assert.equal((await h.invoke('source','javascript')).status,'cancelled');
 assert.equal(h.calls.length,2);assert.equal(h.calls[0][3].toString(),'annotated js\n');assert.equal(h.calls[1][3].toString(),'annotated mjs\n');
 for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['js','mjs']);
 for(const c of h.calls){assert.equal(c[0],h.pinned);assert.equal(c[1],'source');assert.equal(c[2],'javascript');assert.equal(c[4],null);}
});

test('actual main native chooser admits .java only for scalar Java source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),java=path.join(path.dirname(h.source),'source.java');await fs.writeFile(java,'scalar java\n');
 await assert.rejects(h.invoke('metadata','java'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);
 h.queue.push(h.pick(java),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','java')).ok,true);assert.equal((await h.invoke('source','java')).status,'error');assert.equal((await h.invoke('source','java')).status,'cancelled');
 assert.equal(h.calls.length,1);assert.equal(h.calls[0][3].toString(),'scalar java\n');assert.equal(h.calls[0][1],'source');assert.equal(h.calls[0][2],'java');assert.equal(h.calls[0][4],null);assert.equal(h.calls[0][5],'source.java');
 for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['java']);
});

test('actual main native chooser admits .ts/.mts only for scalar TypeScript source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),ts=path.join(dir,'source.ts'),mts=path.join(dir,'source.mts');
 await fs.writeFile(ts,'scalar ts\n');await fs.writeFile(mts,'scalar mts\n');
 await assert.rejects(h.invoke('metadata','typescript'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);
 h.queue.push(h.pick(ts),h.pick(mts),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','typescript')).ok,true);assert.equal((await h.invoke('source','typescript')).ok,true);
 assert.equal((await h.invoke('source','typescript')).status,'error');assert.equal((await h.invoke('source','typescript')).status,'cancelled');
 assert.equal(h.calls.length,2);assert.equal(h.calls[0][3].toString(),'scalar ts\n');assert.equal(h.calls[1][3].toString(),'scalar mts\n');
 for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['ts','mts']);
 for(const c of h.calls){assert.equal(c[0],h.pinned);assert.equal(c[1],'source');assert.equal(c[2],'typescript');assert.equal(c[4],null);}
});

test('actual main native chooser admits .kt only for Kotlin source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),kt=path.join(dir,'source.kt'),kts=path.join(dir,'source.kts');await fs.writeFile(kt,'scalar kotlin\n');await fs.writeFile(kts,'script\n');
 await assert.rejects(h.invoke('metadata','kotlin'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);h.queue.push(h.pick(kt),h.pick(kts),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','kotlin')).ok,true);assert.equal((await h.invoke('source','kotlin')).status,'error');assert.equal((await h.invoke('source','kotlin')).status,'error');assert.equal((await h.invoke('source','kotlin')).status,'cancelled');
 assert.equal(h.calls.length,1);assert.equal(h.calls[0][3].toString(),'scalar kotlin\n');assert.equal(h.calls[0][1],'source');assert.equal(h.calls[0][2],'kotlin');assert.equal(h.calls[0][4],null);for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['kt']);
});

test('actual main native chooser admits .cs only for C# source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),kt=path.join(dir,'source.cs'),kts=path.join(dir,'source.csx');await fs.writeFile(kt,'scalar csharp\n');await fs.writeFile(kts,'script\n');
 await assert.rejects(h.invoke('metadata','csharp'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);h.queue.push(h.pick(kt),h.pick(kts),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','csharp')).ok,true);assert.equal((await h.invoke('source','csharp')).status,'error');assert.equal((await h.invoke('source','csharp')).status,'error');assert.equal((await h.invoke('source','csharp')).status,'cancelled');
 assert.equal(h.calls.length,1);assert.equal(h.calls[0][3].toString(),'scalar csharp\n');assert.equal(h.calls[0][1],'source');assert.equal(h.calls[0][2],'csharp');assert.equal(h.calls[0][4],null);for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['cs']);
});

test('actual main native chooser admits .swift only for Swift source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),kt=path.join(dir,'source.swift'),kts=path.join(dir,'source.swiftinterface');await fs.writeFile(kt,'scalar swift\n');await fs.writeFile(kts,'script\n');
 await assert.rejects(h.invoke('metadata','swift'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);h.queue.push(h.pick(kt),h.pick(kts),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','swift')).ok,true);assert.equal((await h.invoke('source','swift')).status,'error');assert.equal((await h.invoke('source','swift')).status,'error');assert.equal((await h.invoke('source','swift')).status,'cancelled');
 assert.equal(h.calls.length,1);assert.equal(h.calls[0][3].toString(),'scalar swift\n');assert.equal(h.calls[0][1],'source');assert.equal(h.calls[0][2],'swift');assert.equal(h.calls[0][4],null);for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['swift']);
});

test('actual main native chooser admits .zig only for Zig source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),kt=path.join(dir,'source.zig'),kts=path.join(dir,'source.ziginterface');await fs.writeFile(kt,'scalar zig\n');await fs.writeFile(kts,'script\n');
 await assert.rejects(h.invoke('metadata','zig'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);h.queue.push(h.pick(kt),h.pick(kts),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','zig')).ok,true);assert.equal((await h.invoke('source','zig')).status,'error');assert.equal((await h.invoke('source','zig')).status,'error');assert.equal((await h.invoke('source','zig')).status,'cancelled');
 assert.equal(h.calls.length,1);assert.equal(h.calls[0][3].toString(),'scalar zig\n');assert.equal(h.calls[0][1],'source');assert.equal(h.calls[0][2],'zig');assert.equal(h.calls[0][4],null);for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['zig']);
});

test('actual main native chooser admits .cpp only for C++17 source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),kt=path.join(dir,'source.cpp'),kts=path.join(dir,'source.cppinterface');await fs.writeFile(kt,'scalar cpp\n');await fs.writeFile(kts,'script\n');
 await assert.rejects(h.invoke('metadata','cpp'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);h.queue.push(h.pick(kt),h.pick(kts),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','cpp')).ok,true);assert.equal((await h.invoke('source','cpp')).status,'error');assert.equal((await h.invoke('source','cpp')).status,'error');assert.equal((await h.invoke('source','cpp')).status,'cancelled');
 assert.equal(h.calls.length,1);assert.equal(h.calls[0][3].toString(),'scalar cpp\n');assert.equal(h.calls[0][1],'source');assert.equal(h.calls[0][2],'cpp');assert.equal(h.calls[0][4],null);for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['cpp']);
});

test('actual main native chooser admits .wat only for WAT source mode, metadata blocked before dialog',async t=>{
 const h=await harness(t),dir=path.dirname(h.source),kt=path.join(dir,'source.wat'),kts=path.join(dir,'source.watinterface');await fs.writeFile(kt,'scalar wat\n');await fs.writeFile(kts,'script\n');
 await assert.rejects(h.invoke('metadata','wat'));assert.equal(h.dialogs.length,0);assert.equal(h.calls.length,0);h.queue.push(h.pick(kt),h.pick(kts),h.pick(h.wrong),h.cancel);
 assert.equal((await h.invoke('source','wat')).ok,true);assert.equal((await h.invoke('source','wat')).status,'error');assert.equal((await h.invoke('source','wat')).status,'error');assert.equal((await h.invoke('source','wat')).status,'cancelled');
 assert.equal(h.calls.length,1);assert.equal(h.calls[0][3].toString(),'scalar wat\n');assert.equal(h.calls[0][1],'source');assert.equal(h.calls[0][2],'wat');assert.equal(h.calls[0][4],null);for(const d of h.dialogs)assert.deepEqual(Array.from(d.filters[0].extensions),['wat']);
});
