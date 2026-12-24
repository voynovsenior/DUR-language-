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
const base={profile:'genesis-typed-project-inventory-v1',project:'sample',version:'0.1.0',manifest_format:3,
  lock_verified:true,manifest_sha256:'a'.repeat(64),ir_sha256:'b'.repeat(64),lock_sha256:'c'.repeat(64),
  sources:[{file:'main.dur',sha256:'d'.repeat(64)},{file:'alpha.dur',sha256:'e'.repeat(64)},{file:'beta.dur',sha256:'f'.repeat(64)}]};
const raw=r=>JSON.stringify(r)+'\n';
async function temp(t){const d=await fs.mkdtemp(path.join(os.tmpdir(),'studio-inventory-test-'));t.after(()=>fs.rm(d,{recursive:true,force:true}));return await fs.realpath(d);}
test('strict canonical verified inventory schema, ordered files and digests',()=>{
  assert.deepEqual(core.validateProjectInventory(raw(base)),base);
  const single={...base,manifest_format:2,sources:base.sources.slice(0,1)};
  assert.deepEqual(core.validateProjectInventory(raw(single)),single);
  for(const bad of [{...base,profile:'genesis-project-test-v1'},{...base,lock_verified:false},{...base,manifest_format:1},{...base,manifest_format:2},
    {...base,manifest_sha256:'A'.repeat(64)},{...base,ir_sha256:'0'.repeat(63)},{...base,lock_sha256:'g'.repeat(64)},
    {...base,sources:[base.sources[0]]},{...base,sources:[...base.sources,...base.sources]},
    {...base,sources:[base.sources[0],base.sources[2],base.sources[1]]},{...base,sources:[base.sources[0],{file:'../x.dur',sha256:'a'.repeat(64)}]},
    {...base,sources:[base.sources[0],{file:'con.dur',sha256:'a'.repeat(64)}]},
    {...base,sources:[base.sources[0],{...base.sources[1],path:'/private/path'}]},{...base,extra:true}])
    assert.throws(()=>core.validateProjectInventory(raw(bad)));
  assert.throws(()=>core.validateProjectInventory(raw(base).replace('"manifest_format":3','"manifest_format":3,"manifest_format":3')));
  assert.throws(()=>core.validateProjectInventory('x'.repeat(16385)));
});
test('fixed typed project inventory argv and canonical root, refusal hides private diagnostics',{skip:process.platform==='win32'},async t=>{
  const dir=await temp(t),binary=path.join(dir,'fixture'),log=path.join(dir,'log'),project=path.join(dir,'project');
  await fs.mkdir(project);
  await fs.writeFile(binary,'#!/usr/bin/env node\n'+
    'const fs=require("node:fs"),a=process.argv.slice(2);fs.appendFileSync('+JSON.stringify(log)+',JSON.stringify(a)+"\\n");'+
    'if(fs.existsSync(a[3]+"/refuse")){process.stdout.write("partial");process.stderr.write("/private/path");process.exit(1);}'+
    'process.stdout.write('+JSON.stringify(raw(base))+');\n',{mode:0o700});
  const result=await core.runProjectInventory(binary,project);assert.equal(result.ok,true,result.stderr);assert.deepEqual(result.report,base);
  await fs.writeFile(path.join(project,'refuse'),'yes');const fail=await core.runProjectInventory(binary,project);
  assert.equal(fail.status,'error');assert.equal(fail.report,null);assert.ok(!fail.stderr.includes('/private/path'));
  const alias=path.join(dir,'alias');await fs.symlink(project,alias);
  assert.equal((await core.runProjectInventory(binary,alias)).status,'error');
  const args=(await fs.readFile(log,'utf8')).trim().split('\n').map(JSON.parse);
  assert.deepEqual(args,[['typed','project','inventory',project],['typed','project','inventory',project]]);
});
test('preload inventory accepts only explicit typed profile and no path',()=>{
  let publicApi;const calls=[];
  vm.runInNewContext(sync.readFileSync(path.join(__dirname,'../preload.cjs'),'utf8'),{require:name=>{
    assert.equal(name,'electron');return {contextBridge:{exposeInMainWorld:(_name,api)=>{publicApi=api;}},ipcRenderer:{invoke:(...args)=>{calls.push(args);}}};
  }});
  publicApi.inventoryProject('typed');
  for(const args of [[],['legacy'],['typed','/private/path'],['typed --out'],[{}]])assert.throws(()=>publicApi.inventoryProject(...args));
  assert.deepEqual(calls,[['dur:inventoryProject','typed']]);
});
test('inventory UI explicitly selected, profile/dirty/stale gating and report rendering',async()=>{
  const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,children:[],
    setAttribute(){},replaceChildren(...kids){this.children=kids;},append(...kids){this.children.push(...kids);}});
  const obj=Object.fromEntries(['panel','toggle','pick','run','inventory','profileSelect','selectedLabel','status','results'].map(n=>[n,make()]));
  const calls=[];let resolve;
  const panel=createDpmPanel({...obj,document:{createElement:()=>make()},api:{
    pickTestProject:async profile=>{calls.push(['pick',profile]);return {selected:true,profile,name:'sample'};},
    inventoryProject:profile=>{calls.push(['inventory',profile]);return new Promise(r=>{resolve=r;});}
  }});
  panel.open();assert.equal(obj.inventory.disabled,true);await obj.pick.onclick();assert.equal(obj.inventory.disabled,true);
  obj.profileSelect.value='typed';obj.profileSelect.onchange();await obj.pick.onclick();assert.equal(obj.inventory.disabled,false);
  assert.equal(calls.filter(c=>c[0]==='inventory').length,0);
  let p=obj.inventory.onclick();resolve({ok:true,status:'locked',profile:'typed',report:base});await p;
  assert.equal(obj.status.className,'ok');assert.equal(obj.results.children.filter(e=>e.className==='dpm-inventory-source').length,3);
  assert.equal(obj.results.children.filter(e=>e.className==='dpm-inventory-source')[1].children[0].textContent,'Module · alpha.dur');
  p=obj.inventory.onclick();panel.setDirty(true);resolve({ok:true,status:'locked',profile:'typed',report:base});await p;
  assert.equal(obj.results.children.length,0);assert.equal(obj.inventory.disabled,true);
  panel.setDirty(false);p=obj.inventory.onclick();resolve({ok:true,status:'locked',profile:'typed',report:{...base,lock_verified:false}});await p;
  assert.equal(obj.status.className,'error');assert.equal(obj.results.children.length,0);
  obj.profileSelect.value='legacy';obj.profileSelect.onchange();assert.equal(obj.inventory.disabled,true);
  panel.close();assert.equal(obj.inventory.disabled,true);
});
test('real typed V2/V3 inventory SHA digests ordered, stale refusal and unchanged project files',{skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const bin=path.resolve(process.env.DUR_GENESIS_PATH),dir=await temp(t);
  const cli=(...args)=>execFileSync(bin,args,{encoding:'utf8',shell:false});
  async function snapshot(folder){return Object.fromEntries(await Promise.all((await fs.readdir(folder)).sort().map(async f=>[f,await fs.readFile(path.join(folder,f),'utf8')])));}
  async function fixture(name,version,files){
    const folder=path.join(dir,name);await fs.mkdir(folder);
    const manifest='DURPROJECT '+version+'\nname '+name+'\nversion 0.1.0\nprofile typed\nentry '+files[0][0]+'\n'+
      (version===3?files.slice(1).map(([f])=>'module '+f+'\n').join(''):'');
    for(const [f,text] of [['dur.project',manifest],...files])await fs.writeFile(path.join(folder,f),text);
    cli('typed','project','lock',folder);return await fs.realpath(folder);
  }
  const v2=await fixture('single',2,[['main.dur','int main(){return 42;}\n']]);
  const v3=await fixture('multi',3,[['main.dur','int main(){return answer();}\n'],['alpha.dur','int answer(){return 42;}\n'],['beta.dur','int test_ok(){return 0;}\n']]);
  for(const [folder,version,files] of [[v2,2,['main.dur']],[v3,3,['main.dur','alpha.dur','beta.dur']]]){
    const before=await snapshot(folder);
    const result=await core.runProjectInventory(bin,folder);assert.equal(result.ok,true,result.stderr);
    const report=result.report;assert.equal(report.manifest_format,version);assert.equal(report.lock_verified,true);
    assert.deepEqual(report.sources,files.map(file=>({file,sha256:digest(before[file])})));
    assert.equal(report.manifest_sha256,digest(before['dur.project']));assert.equal(report.lock_sha256,digest(before['dur.lock']));
    assert.equal(report.ir_sha256,before['dur.lock'].match(/\nir ([a-f0-9]{64})\n/)[1]);
    assert.deepEqual(await snapshot(folder),before);
  }
  await fs.writeFile(path.join(v3,'alpha.dur'),'int answer(){return 41;}\n');
  const before=await snapshot(v3),stale=await core.runProjectInventory(bin,v3);
  assert.equal(stale.status,'error');assert.equal(stale.report,null);assert.deepEqual(await snapshot(v3),before);
});
