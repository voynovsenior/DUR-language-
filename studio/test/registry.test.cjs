'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{createHash}=require('node:crypto'),R=require('../registry_core.cjs'),{createRegistryPanel}=require('../registry_panel.js');
const digest=b=>createHash('sha256').update(b).digest('hex');
test('real registry publish, verify, explicit VM, refusal and no clobber', {skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const dir=await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()),'registry-test-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const bin=process.env.DUR_GENESIS_PATH,cli=args=>execFileSync(bin,args,{encoding:'utf8'}),project=path.join(dir,'registry-test'),root=path.join(dir,'registry');
  await fs.mkdir(root);cli(['typed','new',project]);await fs.writeFile(path.join(project,'main.dur'),'int main(){return 42;}');
  await fs.unlink(path.join(project,'dur.lock')).catch(()=>{});cli(['typed','project','lock',project]);cli(['typed','project','build',project]);
  cli(['typed','project','pack',project,'--lock-sha256',digest(await fs.readFile(path.join(project,'dur.lock'))),'--budget','100']);
  const file=path.join(project,'project.durpkg'),bytes=await fs.readFile(file),pin=digest(bytes);
  const r=await R.identity(root,'root'),f=await R.identity(file,'package'),call=(mode,sha=pin,budget='100')=>R.runRegistry(bin,mode,r,f,sha,budget,()=>true);
  assert.equal((await call('verify')).ok,false);assert.deepEqual(await fs.readdir(root),[]);
  const inventory=()=>R.registryInventory(bin,r,'100',()=>true);
  const empty=await inventory();assert.equal(empty.report.entry_count,0);assert.equal(empty.report.total_bytes,0);assert.equal(empty.report.executed,false);
  assert.equal((await call('publish','0'.repeat(64))).ok,false);assert.deepEqual(await fs.readdir(root),[]);
  const published=await call('publish');assert.equal(published.report.action,'registry-published');assert.equal(published.report.executed,false);
  const object=path.join(root,pin+'.durpkg');assert.deepEqual(await fs.readFile(object),bytes);
  const discovered=await inventory();assert.equal(discovered.report.entry_count,1);assert.equal(discovered.report.total_bytes,bytes.length);
  assert.equal(discovered.report.signature_verified,false);assert.equal(discovered.report.executed,false);
  assert.equal(discovered.report.entries[0].action,'self-consistent-local-object');assert.equal(discovered.report.entries[0].package_sha256,pin);
  assert.equal((await R.registryInventory(bin,r,'1',()=>true)).ok,false);
  await fs.writeFile(path.join(root,'unrelated.txt'),'bad');assert.equal((await inventory()).ok,false);
  await fs.unlink(path.join(root,'unrelated.txt'));assert.deepEqual(await fs.readFile(object),bytes);
  assert.equal((await call('publish')).ok,false);assert.deepEqual(await fs.readFile(object),bytes);
  assert.equal((await call('verify')).report.executed,false);assert.equal((await call('run-verified')).report.value.int,'42');
  assert.equal((await call('run-verified',pin,'1')).ok,false);assert.deepEqual(await fs.readdir(root),[pin+'.durpkg']);
  const parent=await R.identity(dir,'root');
  const restore=(name,sha=pin,budget='100')=>R.runRegistry(bin,'restore',r,null,sha,budget,()=>true,{parent,name});
  assert.equal((await restore('../escape')).ok,false);assert.equal((await restore('con')).ok,false);
  assert.equal((await restore('refused','0'.repeat(64))).ok,false);
  await assert.rejects(fs.lstat(path.join(dir,'refused')));
  assert.equal((await restore('low-budget',pin,'1')).ok,false);
  const restored=await restore('restored');assert.equal(restored.report.action,'registry-restored');assert.equal(restored.report.executed,false);
  assert.deepEqual(restored.restoredFiles,['dur.lock','dur.project','main.dur','project.durir']);
  for(const name of restored.restoredFiles)assert.deepEqual(await fs.readFile(path.join(dir,'restored',name)),await fs.readFile(path.join(project,name)));
  assert.equal((await restore('restored')).ok,false);
  assert.equal((await R.runRegistry(bin,'restore',r,null,pin,'100',()=>true,{parent:r,name:'inside'})).ok,false);
  assert.deepEqual(await fs.readdir(root),[pin+'.durpkg']);
  assert.deepEqual(await fs.readFile(object),bytes);await fs.writeFile(file,'tamper');
  assert.equal(await R.same(f,'package'),false);assert.equal((await call('publish')).ok,false);assert.deepEqual(await fs.readFile(object),bytes);
});
test('canonical registry report does not imply execution or signature',()=>{
  const pin='a'.repeat(64),r={profile:'genesis-typed-package-v1',action:'registry-published',project:'sample',version:'0.1.0',manifest_format:2,source_count:1,package_sha256:pin,lock_sha256:pin,ir_sha256:pin,budget:100,max_fuel:4,max_call_depth:1,max_frame_stack:2,max_frame_locals:0,executed:false};
  const json=x=>JSON.stringify(x)+'\n';assert.deepEqual(R.validateRegistry(json(r),'publish',pin,'100'),r);
  for(const delta of [{action:'verified'},{executed:true},{signature_verified:true},{max_fuel:101},{package_sha256:'b'.repeat(64)},{source_count:2}])
    assert.throws(()=>R.validateRegistry(json({...r,...delta}),'publish',pin,'100'));
  assert.throws(()=>R.validateRegistry(json(r)+'\n','publish',pin,'100'));
});
function node(){return {textContent:'',value:'',children:[],setAttribute(){},addEventListener(n,f){this[n]=f;},replaceChildren(){this.children=[];},append(...x){this.children.push(...x);}};}
test('panel requires explicit independent inputs, clears stale result and never auto-publishes',async()=>{
  const ids=['panel','toggle','rootPick','rootName','packagePick','packageName','pin','budget','publish','inventory','verify','run','parentPick','parentName','restoreName','restore','status','results'];
  const els=Object.fromEntries(ids.map(n=>[n,node()]));const calls=[];let resolve;
  const api={invalidateRegistry(){},async pickRegistryRoot(){return {selected:true,name:'root'};},async pickRegistryPackage(){return {selected:true,name:'package.durpkg'};},registryAction(...args){calls.push(args);return new Promise(r=>resolve=r);}};
  const panel=createRegistryPanel({...els,api,doc:{createElement:node}});panel.open();assert.equal(els.publish.disabled,true);
  await els.rootPick.onclick();await els.packagePick.onclick();assert.equal(els.pin.value,'');assert.equal(calls.length,0);
  els.pin.value='a'.repeat(64);els.pin.input();els.budget.value='100';els.budget.input();assert.equal(calls.length,0);assert.equal(els.publish.disabled,false);
  const pending=els.publish.onclick();assert.deepEqual(calls[0],['publish','a'.repeat(64),'100']);panel.close();
  resolve({ok:true,status:'registry-published',report:{package_sha256:'a'.repeat(64),budget:100,executed:false,action:'registry-published'}});
  await pending;assert.equal(els.results.children.length,0);assert.equal(els.panel.hidden,true);
});

test('registry discovery receipts never assert authority, execution or unsorted hashes',()=>{
  const pin='a'.repeat(64),entry={profile:'genesis-typed-package-v1',action:'self-consistent-local-object',project:'sample',version:'0.1.0',manifest_format:2,source_count:1,package_sha256:pin,lock_sha256:pin,ir_sha256:pin,budget:100,max_fuel:4,max_call_depth:1,max_frame_stack:2,max_frame_locals:0,executed:false};
  const r={profile:'genesis-typed-registry-inventory-v1',scope:'local self-consistency only; no trusted external pins',signature_verified:false,executed:false,entry_count:1,total_bytes:42,entries:[entry]};
  const raw=x=>JSON.stringify(x)+'\n';assert.deepEqual(R.validateRegistryInventory(raw(r),'100'),r);
  for(const delta of [{signature_verified:true},{executed:true},{scope:'trusted'},{entry_count:2},{total_bytes:4194305},{entries:[{...entry,action:'verified'}]},{entries:[{...entry,executed:true}]}])
    assert.throws(()=>R.validateRegistryInventory(raw({...r,...delta}),'100'));
  assert.throws(()=>R.validateRegistryInventory(raw({...r,entry_count:2,entries:[{...entry,package_sha256:'b'.repeat(64)},entry]}),'100'));
});
