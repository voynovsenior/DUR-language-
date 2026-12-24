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
  const handlers=new Map(),calls=[],dialogs=[],openQueue=[];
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
    },showMessageBoxSync:()=>0},
    ipcMain:{handle:(channel,fn)=>{assert.ok(!handlers.has(channel));handlers.set(channel,fn);}},
    session:{defaultSession:{setPermissionRequestHandler(){},webRequest:{onBeforeRequest(){}}}},
    Menu:{setApplicationMenu(){},buildFromTemplate:()=>[]}
  };
  let runner=async (binary,selected)=>({ok:true,status:'passed',report:{project:path.basename(selected)},stderr:'',elapsed:0});
  const realCore=require(path.join(studio,'core.cjs'));
  const core={...realCore,runProjectTests:(binary,selected,...extra)=>{
    calls.push({binary,selected,extra}); return runner(binary,selected,...extra);
  }};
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
  return {root,chosen,second,pinned,calls,dialogs,openQueue,handlers,event,invoke,choose,cancel,setRunner:f=>runner=f};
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

test('actual IPC denies renderer paths, foreign frames and pre-selection execution',async t=>{
  const h=await harness(t);
  assert.ok(h.handlers.has('dur:pickTestProject')&&h.handlers.has('dur:testProject'));
  await safeFailure(()=>h.invoke('testProject'));
  await safeFailure(()=>h.invoke('testProject',h.second));
  await safeFailure(()=>h.invoke('pickTestProject',h.second));
  await safeFailure(()=>h.handlers.get('dur:pickTestProject')({sender:{},senderFrame:h.event.senderFrame}));
  await safeFailure(()=>h.handlers.get('dur:testProject')({sender:h.event.sender,senderFrame:{url:h.event.senderFrame.url}}));
  assert.equal(h.dialogs.length,0); assert.equal(h.calls.length,0);
  assert.deepEqual((await fs.readdir(h.chosen)).sort(),['main.dur']);
});
test('native directory picker alone authorizes the canonical target; never auto-runs',async t=>{
  const h=await harness(t);
  h.choose(h.chosen);
  const picked=await h.invoke('pickTestProject');
  assert.equal(picked.selected,true);
  assert.equal(picked.name,path.basename(h.chosen));
  assert.deepEqual(Object.keys(picked).sort(),['name','selected']);
  assert.ok(!JSON.stringify(picked).includes(h.root));
  assert.ok(h.dialogs[0].properties.includes('openDirectory'));
  assert.equal(h.calls.length,0,'picker must not execute a test');
  await safeFailure(()=>h.invoke('testProject',h.second));
  assert.equal(h.calls.length,0);
  await h.invoke('testProject');
  assert.equal(h.calls.length,1);
  assert.equal(h.calls[0].selected,await fs.realpath(h.chosen));
  assert.equal(h.calls[0].binary,h.pinned);
  assert.deepEqual(h.calls[0].extra,[]);
  h.cancel();await h.invoke('pickTestProject');
  await safeFailure(()=>h.invoke('testProject'));
  assert.equal(h.calls.length,1,'cancel must invalidate prior choice');
  h.choose(h.second);await h.invoke('pickTestProject');
  assert.equal(h.calls.length,1);
  await h.invoke('testProject');
  assert.equal(h.calls[1].selected,await fs.realpath(h.second));
  h.choose(path.join(h.root,'missing'));await safeFailure(()=>h.invoke('pickTestProject'));
  await safeFailure(()=>h.invoke('testProject'));
  assert.equal(h.calls.length,2,'failed picker cannot retain prior target');
});
test('single-flight picker and test; late result cannot swap the selected folder',async t=>{
  const h=await harness(t);
  const d=deferred();h.openQueue.push(d.promise);
  const pending=h.invoke('pickTestProject');await settle();
  await safeFailure(()=>h.invoke('pickTestProject'));
  await safeFailure(()=>h.invoke('testProject'));
  assert.equal(h.dialogs.length,1);assert.equal(h.calls.length,0);
  d.resolve({canceled:false,filePaths:[h.chosen]});await pending;
  const gate=deferred();h.setRunner(()=>gate.promise);
  const running=h.invoke('testProject');await settle();
  for(let i=0;i<100&&h.calls.length===0;i++)await new Promise(r=>setTimeout(r,2));
  await safeFailure(()=>h.invoke('testProject'));
  await safeFailure(()=>h.invoke('pickTestProject'));
  assert.equal(h.calls.length,1);assert.equal(h.dialogs.length,1);
  gate.resolve({ok:true,status:'passed',report:{project:'first'},stderr:'',elapsed:0});await running;
  h.setRunner(async()=>({ok:true,status:'passed',report:{project:'second'},stderr:'',elapsed:0}));
  h.choose(h.second);await h.invoke('pickTestProject');await h.invoke('testProject');
  assert.equal(h.calls[1].selected,await fs.realpath(h.second));
});
test('selected directory replaced by symlink, dirty editor, and missing path fail safely',async t=>{
  const h=await harness(t);
  h.choose(h.chosen);await h.invoke('pickTestProject');
  await h.invoke('dirty',true);
  await safeFailure(()=>h.invoke('testProject'));assert.equal(h.calls.length,0);
  await h.invoke('dirty',false);
  h.choose(h.chosen);await h.invoke('pickTestProject');
  const moved=h.chosen+'-old';await fs.rename(h.chosen,moved);
  if(process.platform!=='win32'){
    await fs.symlink(h.second,h.chosen,'dir');
    await safeFailure(()=>h.invoke('testProject'));assert.equal(h.calls.length,0,'stale symlink not executed');
    await fs.unlink(h.chosen);
  }
  await safeFailure(()=>h.invoke('testProject'));assert.equal(h.calls.length,0,'missing directory not executed');
  // Same pathname, different directory object: canonical text alone is
  // insufficient and must not silently authorize a replacement.
  await fs.mkdir(h.chosen);h.choose(h.chosen);await h.invoke('pickTestProject');
  await fs.rename(h.chosen,h.chosen+'-replaced');await fs.mkdir(h.chosen);
  await safeFailure(()=>h.invoke('testProject'));
  assert.equal(h.calls.length,0,'replacement inode not executed');
});
test('raw compiler diagnostics and in-flight dirty changes are not exposed as valid reports',async t=>{
  const h=await harness(t);h.choose(h.chosen);await h.invoke('pickTestProject');
  h.setRunner(async()=>({ok:false,status:'error',report:null,stderr:'lock mismatch in '+h.chosen,elapsed:1}));
  const failed=await h.invoke('testProject');
  assert.equal(failed.status,'error');assert.equal(failed.report,null);
  assert.ok(!JSON.stringify(failed).includes(h.chosen),'raw diagnostic path leaked');
  const gate=deferred();h.setRunner(()=>gate.promise);
  const processing=h.invoke('testProject');
  for(let i=0;i<100&&h.calls.length<2;i++)await new Promise(r=>setTimeout(r,2));
  assert.equal(h.calls.length,2);
  await h.invoke('dirty',true);await h.invoke('dirty',false);
  gate.resolve({ok:true,status:'passed',report:{project:'must not show'},stderr:'',elapsed:0});
  const stale=await processing;
  assert.equal(stale.status,'error');assert.equal(stale.report,null);
});
test('actual preload exposes only the intended fixed test channels',()=>{
  let publicApi;
  const called=[];
  loadModule('preload.cjs',{electron:{contextBridge:{exposeInMainWorld:(name,api)=>{assert.equal(name,'studio');publicApi=api;}},
    ipcRenderer:{invoke:(...args)=>{called.push(args);return Promise.resolve(null);}}}});
  assert.equal(Object.isFrozen(publicApi),true);
  publicApi.pickTestProject();publicApi.testProject();
  assert.deepEqual(called,[['dur:pickTestProject'],['dur:testProject']]);
});

function report(status='passed'){
  const failed=status==='failed';
  return {profile:'genesis-project-test-v1',project:'sample',version:'0.1.0',status,
    total:1,passed:failed?0:1,failed:failed?1:0,max_tests:32,fuel_per_test:65536,fuel_used:1,
    tests:[{name:'test_a',status,outcome:'returned',value:failed?'1':'0',fuel_used:1}]};
}
test('core fixed execFile argv, strict validation and failure-vs-refusal',async t=>{
  // Main passes the picker-selected canonical directory identity. On Windows
  // the temporary directory can use a short DOS alias; mirror main rather
  // than passing an alias that the production runner intentionally rejects.
  const temporary=await fs.mkdtemp(path.join(os.tmpdir(),'studio-core-audit-'));
  t.after(()=>fs.rm(temporary,{recursive:true,force:true}));
  const root=await fs.realpath(temporary);
  const binary=path.join(root,'trusted-compiler');await fs.writeFile(binary,'fixture');
  const candidate=path.join(root,'project');await fs.mkdir(candidate);
  const selected=await fs.realpath(candidate);
  const encode=r=>Buffer.from(JSON.stringify(r)+'\n');
  const failureText=Buffer.from('DUR Genesis: DPM: project tests failed\n');
  let result={error:null,stdout:encode(report()),stderr:Buffer.alloc(0)};const observed=[];
  const core=loadModule('core.cjs',{'node:child_process':{execFile:(exe,args,opts,done)=>{
    observed.push({exe,args:[...args],opts});done(result.error,result.stdout,result.stderr);
  }}});
  let response=await core.runProjectTests(binary,selected);
  assert.equal(response.status,'passed',response.stderr);assert.equal(response.report.tests[0].value,'0');
  assert.equal(observed[0].exe,await fs.realpath(binary));
  assert.deepEqual(observed[0].args,['project','test',await fs.realpath(selected)]);
  assert.equal(observed[0].opts.shell,false);assert.equal(observed[0].opts.timeout,10000);
  assert.equal(observed[0].opts.maxBuffer,128*1024);
  assert.equal(observed[0].opts.cwd,path.dirname(await fs.realpath(binary)));
  if(process.platform!=='win32'){
    const alias=path.join(root,'selected-alias');
    await fs.symlink(selected,alias,'dir');
    const before=observed.length;
    const rejected=await core.runProjectTests(binary,alias);
    assert.equal(rejected.status,'error');assert.equal(rejected.report,null);
    assert.equal(observed.length,before,'noncanonical path cannot launch runner');
  }
  result={error:{code:1,message:'nonzero'},stdout:encode(report('failed')),stderr:failureText};
  response=await core.runProjectTests(binary,selected);
  assert.equal(response.status,'failed');assert.equal(response.report.tests[0].value,'1');
  for(const mutate of [
    r=>{r.profile='wrong';},r=>{r.extra=true;},r=>{r.total=2;},r=>{r.failed=1;},
    r=>{r.fuel_used=2;},r=>{r.tests[0].fuel_used=65537;},r=>{r.tests[0].value='9223372036854775808';},
    r=>{r.tests[0].value='-0';},r=>{r.tests[0].name='other';},r=>{r.tests[0].status='failed';},
    r=>{r.tests[0]={name:'test_a',status:'passed',outcome:'trapped',trap:{kind:'unknown',function:'x',pc:0,span:[0,1]},fuel_used:1};},
    r=>{r.tests=[r.tests[0],r.tests[0]];r.total=2;r.passed=2;r.fuel_used=2;},
  ]){
    const value=report();mutate(value);
    result={error:null,stdout:encode(value),stderr:Buffer.alloc(0)};
    response=await core.runProjectTests(binary,selected);
    assert.equal(response.status,'error',JSON.stringify(value));assert.equal(response.report,null);
  }
  for(const bad of [
    {error:{code:1,message:'refused'},stdout:Buffer.alloc(0),stderr:Buffer.from('lock mismatch')},
    {error:{code:1,message:'wrong exit'},stdout:encode(report()),stderr:Buffer.alloc(0)},
    {error:null,stdout:encode(report('failed')),stderr:Buffer.alloc(0)},
    {error:{code:1,message:'bad stderr'},stdout:encode(report('failed')),stderr:Buffer.from('wrong failure text')},
    {error:{code:null,signal:'SIGTERM',killed:true,message:'timeout'},stdout:encode(report()),stderr:Buffer.alloc(0)},
    {error:{code:'ERR_CHILD_PROCESS_STDIO_MAXBUFFER',message:'maxbuffer'},stdout:encode(report()),stderr:Buffer.alloc(0)},
    {error:null,stdout:Buffer.from('{partial'),stderr:Buffer.alloc(0)},
    {error:null,stdout:Buffer.from([0xff,0xfe]),stderr:Buffer.alloc(0)},
    {error:null,stdout:Buffer.from(JSON.stringify(report())),stderr:Buffer.alloc(0)},
    {error:null,stdout:Buffer.from(JSON.stringify(report()).replace('{"profile":','{"extra":1,"extra":2,"profile":')+'\n'),stderr:Buffer.alloc(0)},
  ]){
    result=bad;response=await core.runProjectTests(binary,selected);
    assert.equal(response.status,'error');assert.equal(response.report,null);
  }
});
test('actual Genesis locked project reports failed test, no implicit main and stale lock without writes',{skip:!genesis},async t=>{
  const temporary=await fs.mkdtemp(path.join(os.tmpdir(),'studio-real-dpm-audit-'));
  t.after(()=>fs.rm(temporary,{recursive:true,force:true}));
  const root=await fs.realpath(temporary);
  const candidate=path.join(root,'sample');execFileSync(genesis,['new',candidate]);
  const project=await fs.realpath(candidate);
  const source=path.join(project,'main.dur');
  await fs.writeFile(source,'int test_z(){return 0;} int test_a(){return 1/0;} int main(){return 1/0;}');
  execFileSync(genesis,['project','lock',project]);
  const before=Object.fromEntries(await Promise.all((await fs.readdir(project)).map(async n=>[n,await fs.readFile(path.join(project,n),'utf8')])));
  const core=require(path.join(studio,'core.cjs'));
  const response=await core.runProjectTests(genesis,project);
  assert.equal(response.status,'failed',response.stderr);
  assert.deepEqual(response.report.tests.map(x=>[x.name,x.status]),[['test_a','failed'],['test_z','passed']]);
  assert.equal(response.report.tests[0].trap.kind,'division_by_zero');
  assert.deepEqual(Object.fromEntries(await Promise.all((await fs.readdir(project)).map(async n=>[n,await fs.readFile(path.join(project,n),'utf8')]))),before);
  await fs.appendFile(source,'\n// stale');
  const stale=await core.runProjectTests(genesis,project);
  assert.equal(stale.status,'error');assert.equal(stale.report,null);
  assert.equal(await fs.readFile(path.join(project,'dur.lock'),'utf8'),before['dur.lock']);
});

function uiFixture(){
  class Element {
    constructor(){this.hidden=true;this.disabled=false;this.textContent='';this.className='';this.children=[];this.attrs={};}
    setAttribute(k,v){this.attrs[k]=v;}
    replaceChildren(...children){this.children=children;}
    append(...children){this.children.push(...children);}
    set innerHTML(_){throw Error('HTML injection sink');}
  }
  const elements=Object.fromEntries(['panel','toggle','pick','run','profileSelect','selectedLabel','status','results'].map(k=>[k,new Element()]));
  const requests=[];
  const api={
    pickTestProject:(...args)=>{assert.deepEqual(args,['legacy']);const task=deferred();requests.push({type:'pick',...task});return task.promise;},
    testProject:(...args)=>{assert.deepEqual(args,['legacy']);const task=deferred();requests.push({type:'run',...task});return task.promise;},
  };
  const {createDpmPanel}=require(path.join(studio,'dpm_panel.js'));
  const panel=createDpmPanel({api,...elements,document:{createElement:()=>new Element()}});
  return {...elements,controller:panel,requests};
}
test('actual renderer DPM panel explicitly picks and tests; cancel/failure clears stale report',async()=>{
  const f=uiFixture();f.controller.open();
  assert.equal(f.requests.length,0);assert.equal(f.run.disabled,true);
  const picked=f.pick.onclick();assert.equal(f.requests.length,1);assert.equal(f.pick.disabled,true);assert.equal(f.run.disabled,true);
  f.requests[0].resolve({profile:'legacy',selected:true,name:'project <img>'});await picked;
  assert.equal(f.selectedLabel.textContent,'project <img>');assert.equal(f.requests.length,1);assert.equal(f.run.disabled,false);
  const running=f.run.onclick();await f.run.onclick();await f.pick.onclick();assert.equal(f.requests.length,2);
  f.requests[1].resolve({profile:'legacy',ok:true,status:'passed',report:report(),stderr:'',elapsed:0});await running;
  assert.equal(f.status.className,'ok');assert.equal(f.results.children.length,2);
  const chooseAgain=f.pick.onclick();assert.equal(f.results.children.length,0);
  f.requests[2].resolve({profile:'legacy',selected:false});await chooseAgain;
  assert.equal(f.run.disabled,true);assert.equal(f.results.children.length,0);
  const select=f.pick.onclick();f.requests[3].resolve({profile:'legacy',selected:true,name:'fresh'});await select;
  const failed=f.run.onclick();f.requests[4].resolve({profile:'legacy',ok:false,status:'error',report:null,stderr:'lock mismatch'});await failed;
  assert.equal(f.status.className,'error');assert.equal(f.results.children.length,0);
});
test('actual renderer invalidates closed/dirty pending results and never auto-reexecutes',async()=>{
  const f=uiFixture();f.controller.open(); const p=f.pick.onclick();
  f.requests[0].resolve({profile:'legacy',selected:true,name:'old'});await p;
  const old=f.run.onclick();
  f.controller.close();f.controller.open();
  assert.equal(f.run.disabled,true);assert.equal(f.pick.disabled,true);assert.equal(f.results.children.length,0);
  f.requests[1].resolve({profile:'legacy',ok:true,status:'passed',report:report(),stderr:'',elapsed:0});await old;
  assert.equal(f.results.children.length,0);assert.equal(f.run.disabled,true);assert.equal(f.requests.length,2);
  const selected=f.pick.onclick();f.requests[2].resolve({profile:'legacy',selected:true,name:'new'});await selected;
  const active=f.run.onclick();f.controller.setDirty(true);
  f.requests[3].resolve({profile:'legacy',ok:true,status:'passed',report:report(),stderr:'',elapsed:0});await active;
  assert.equal(f.results.children.length,0);assert.equal(f.run.disabled,true);
  f.controller.setDirty(false);
  assert.equal(f.requests.length,4,'no automatic test');
});
