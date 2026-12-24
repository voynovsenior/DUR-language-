'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {execFileSync}=require('node:child_process');
const {createHash}=require('node:crypto');
const {validProjectPin,validateProjectVerification,verifyProjectPinned}=require('../core.cjs');
const {createDpmPanel}=require('../dpm_panel.js');
const digest=text=>createHash('sha256').update(text).digest('hex');
const sha='a'.repeat(64);
const sample={profile:'genesis-typed-project-verified-v1',project:'sample',version:'0.1.0',manifest_format:2,lock_sha256:sha,
  ir_sha256:'b'.repeat(64),artifact_verified:true,scope:'pure typed IR; not authentication or OS isolation',function:'main',
  budget:2,max_fuel:2,max_call_depth:1,max_frame_stack:1,max_frame_locals:0,executed:false};
const wire=r=>JSON.stringify(r)+'\n';
test('exact canonical report requires independent pin, budget, read-only scope and bounded resources',()=>{
  assert.equal(validProjectPin(sha,'65536'),true);
  for(const [s,b] of [['A'.repeat(64),'2'],[sha+'\n','2'],[sha,'01'],[sha,'65537'],[sha,2],[sha,'0']])assert.equal(validProjectPin(s,b),false);
  assert.deepEqual(validateProjectVerification(wire(sample),sha,'2'),sample);
  for(const mutant of [{executed:true},{artifact_verified:false},{max_fuel:3},{max_call_depth:33},{max_frame_stack:4097},
    {max_frame_locals:-1},{budget:1},{lock_sha256:'b'.repeat(64)},{scope:'certified'},{outcome:'returned'},{project:'../../private'}])
    assert.throws(()=>validateProjectVerification(wire({...sample,...mutant}),sha,'2'));
  assert.throws(()=>validateProjectVerification(wire(sample).replace('"budget":2','"budget":2,"budget":2'),sha,'2'));
  assert.throws(()=>validateProjectVerification(wire(sample).trimEnd(),sha,'2'));
});
test('real compiler pinned verification refuses wrong pin, low budget, tampered build and stale choice; no writes',{skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const bin=path.resolve(process.env.DUR_GENESIS_PATH),root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'dur-pin-')));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const manifest='DURPROJECT 2\nname sample\nversion 0.1.0\nprofile typed\nentry main.dur\n',source='int main(){return 42;}\n';
  const ir='DURIR 8 i64-bool-checked\nfn main 18 20 i64\nconst 42\nret\nend\n';
  const lock='DURLOCK 2\nprofile typed\nmanifest '+digest(manifest)+'\nsource '+digest(source)+'\nir '+digest(ir)+'\n';
  await fs.writeFile(path.join(root,'dur.project'),manifest);await fs.writeFile(path.join(root,'main.dur'),source);
  execFileSync(bin,['typed','project','lock',root],{shell:false});
  assert.equal(await fs.readFile(path.join(root,'dur.lock'),'utf8'),lock);
  const pin=digest(lock);
  assert.equal((await verifyProjectPinned(bin,root,pin,'2',()=>true)).ok,false);
  execFileSync(bin,['typed','project','build',root],{shell:false});
  const result=await verifyProjectPinned(bin,root,pin,'2',()=>true);
  assert.equal(result.ok,true,result.stderr);assert.deepEqual(result.report,{...sample,lock_sha256:pin,ir_sha256:digest(ir)});
  for(const [p,b,fn] of [[sha,'2',()=>true],[pin,'1',()=>true],[pin,'2',()=>false]])assert.equal((await verifyProjectPinned(bin,root,p,b,fn)).ok,false);
  assert.equal(await fs.readFile(path.join(root,'project.durir'),'utf8'),ir);
  assert.equal(await fs.readFile(path.join(root,'dur.lock'),'utf8'),lock);
  await fs.writeFile(path.join(root,'project.durir'),ir.replace('42','41'));
  assert.equal((await verifyProjectPinned(bin,root,pin,'2',()=>true)).ok,false);
  assert.deepEqual((await fs.readdir(root)).sort(),['dur.lock','dur.project','main.dur','project.durir']);
});
test('renderer requires explicit pin and budget, never pre-fills from inventory, drops stale report',async()=>{
  const make=()=>({value:'',className:'',textContent:'',hidden:true,disabled:false,children:[],setAttribute(){},replaceChildren(...kids){this.children=kids;},append(...kids){this.children.push(...kids);}});
  const nodes=Object.fromEntries(['panel','toggle','pick','run','inventory','verifyControls','pinInput','budgetInput','verify','profileSelect','selectedLabel','status','results'].map(n=>[n,make()]));
  let calls=[],resolve;
  const panel=createDpmPanel({...nodes,document:{createElement:()=>make()},api:{
    pickTestProject:async profile=>({selected:true,profile,name:'sample'}),
    invalidateInventory:async()=>{},
    verifyProjectPinned:(...args)=>{calls.push(args);return new Promise(r=>resolve=r);}
  }});
  panel.open();nodes.profileSelect.value='typed';nodes.profileSelect.onchange();await nodes.pick.onclick();
  assert.equal(nodes.pinInput.value,'');assert.equal(nodes.budgetInput.value,'');assert.equal(nodes.verify.disabled,true);
  await nodes.verify.onclick();assert.deepEqual(calls,[]);
  nodes.pinInput.value=sha;nodes.pinInput.oninput();nodes.budgetInput.value='2';nodes.budgetInput.oninput();
  assert.equal(nodes.verify.disabled,false);let pending=nodes.verify.onclick();assert.deepEqual(calls,[['typed',sha,'2']]);
  resolve({ok:true,status:'verified',profile:'typed',report:sample,stderr:''});await pending;
  assert.equal(nodes.status.className,'ok');assert.equal(nodes.results.children.length,10);
  nodes.budgetInput.value='3';nodes.budgetInput.oninput();assert.equal(nodes.results.children.length,0);
  pending=nodes.verify.onclick();panel.close();resolve({ok:true,status:'verified',profile:'typed',report:{...sample,budget:3},stderr:''});await pending;
  assert.equal(nodes.results.children.length,0);assert.equal(nodes.pinInput.value,'');
});
