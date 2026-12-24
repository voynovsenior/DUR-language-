'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {createHash}=require('node:crypto');
const {createProjectLock}=require('../core.cjs');
const {createDpmPanel}=require('../dpm_panel.js');
const bin=process.env.DUR_GENESIS_PATH;
async function fixture(t,version=2){
  const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'dur-lock-create-')));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const manifest='DURPROJECT '+version+'\nname sample\nversion 0.1.0\nprofile typed\nentry main.dur\n'+(version===3?'module alpha.dur\n':'');
  const files=[['dur.project',manifest],['main.dur',version===3?'int main(){return answer();}\n':'int main(){return 42;}\n']];
  if(version===3)files.push(['alpha.dur','int answer(){return 42;}\n']);
  for(const [name,text] of files)await fs.writeFile(path.join(root,name),text,{flag:'wx'});
  return {root,files};
}
test('real first-lock creation V2/V3 verifies exact inventory, refuses overwrite and leaves only requested output',{skip:!bin},async t=>{
  for(const version of [2,3]){
    const {root,files}=await fixture(t,version);
    const created=await createProjectLock(bin,root,()=>true);
    assert.equal(created.status,'created',created.stderr);
    assert.equal(created.report.manifest_format,version);
    assert.equal(created.report.lock_verified,true);
    const lock=await fs.readFile(path.join(root,'dur.lock'));
    assert.equal(created.report.lock_sha256,createHash('sha256').update(lock).digest('hex'));
    assert.equal((await createProjectLock(bin,root,()=>true)).status,'exists');
    assert.deepEqual(await fs.readFile(path.join(root,'dur.lock')),lock);
    for(const [name,text] of files)assert.equal(await fs.readFile(path.join(root,name),'utf8'),text);
    assert.deepEqual((await fs.readdir(root)).sort(),[...files.map(x=>x[0]),'dur.lock'].sort());
  }
});
test('existing symlink or regular lock is never overwritten, stale and invalid admission do not write',{skip:!bin},async t=>{
  const {root}=await fixture(t),lock=path.join(root,'dur.lock'),target=path.join(root,'target');
  await fs.writeFile(target,'keep me');
  try{await fs.symlink(target,lock,'file');assert.equal((await createProjectLock(bin,root,()=>true)).status,'exists');assert.equal(await fs.readFile(target,'utf8'),'keep me');assert.ok((await fs.lstat(lock)).isSymbolicLink());await fs.unlink(lock);}
  catch(e){if(!['EPERM','EACCES','ENOTSUP'].includes(e.code))throw e;t.diagnostic('Native symlink privilege unavailable; regular no-clobber still tested');}
  await fs.writeFile(lock,'prior');assert.equal((await createProjectLock(bin,root,()=>true)).status,'exists');assert.equal(await fs.readFile(lock,'utf8'),'prior');await fs.unlink(lock);
  assert.equal((await createProjectLock(bin,root,()=>false)).status,'error');
  await assert.rejects(fs.lstat(lock),{code:'ENOENT'});
  await fs.writeFile(path.join(root,'main.dur'),'invalid source');
  assert.equal((await createProjectLock(bin,root,()=>true)).status,'error');
  await assert.rejects(fs.lstat(lock),{code:'ENOENT'});
});
test('UI first-lock action is explicit Typed only; dirty, cancel and stale responses refuse',async()=>{
  const make=()=>({value:'',className:'',textContent:'',hidden:true,disabled:false,children:[],
    setAttribute(){},replaceChildren(...kids){this.children=kids;},append(...kids){this.children.push(...kids);}});
  const nodes=Object.fromEntries(['panel','toggle','pick','run','inventory','createLock','profileSelect','selectedLabel','status','results'].map(n=>[n,make()]));
  let calls=[],resolve;
  const panel=createDpmPanel({...nodes,document:{createElement:()=>make()},api:{
    pickTestProject:async profile=>({selected:true,profile,name:'sample'}),
    invalidateInventory:async()=>{},
    createProjectLock:(...args)=>{calls.push(args);return new Promise(r=>resolve=r);}
  }});
  panel.open();await nodes.pick.onclick();assert.equal(nodes.createLock.disabled,true);
  await nodes.createLock.onclick();assert.deepEqual(calls,[]);
  nodes.profileSelect.value='typed';nodes.profileSelect.onchange();await nodes.pick.onclick();assert.equal(nodes.createLock.disabled,false);
  panel.setDirty(true);await nodes.createLock.onclick();assert.deepEqual(calls,[]);panel.setDirty(false);
  let p=nodes.createLock.onclick();assert.deepEqual(calls,[['typed']]);resolve({ok:false,profile:'typed',status:'cancelled'});await p;
  assert.equal(nodes.status.textContent,'Создание отменено.');
  p=nodes.createLock.onclick();panel.close();resolve({ok:true,status:'created',profile:'typed',report:{lock_verified:true,profile:'genesis-typed-project-inventory-v1'},stderr:''});await p;
  assert.equal(nodes.results.children.length,0);assert.notEqual(nodes.status.className,'ok');
});
