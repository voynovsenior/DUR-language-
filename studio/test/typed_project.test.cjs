'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {execFileSync}=require('node:child_process');
const core=require('../core.cjs');
const typed='genesis-typed-project-test-v1',legacy='genesis-project-test-v1';
const failure='DUR Genesis: DPM: typed project tests failed\n';
const base={profile:typed,project:'typed-sample',version:'0.1.0',status:'passed',total:1,passed:1,failed:0,max_tests:32,fuel_per_test:65536,fuel_used:2,tests:[{name:'test_a',status:'passed',outcome:'returned',value:'0',fuel_used:2}]};
const raw=r=>JSON.stringify(r)+'\n';
test('typed suite must explicitly match profile, canonical report and exit code',()=>{
  const text=raw(base);
  assert.deepEqual(core.validateProjectTestReport(text,'typed'),base);
  assert.throws(()=>core.validateProjectTestReport(text));
  assert.throws(()=>core.validateProjectTestReport(text,'legacy'));
  assert.throws(()=>core.validateProjectTestReport(text,'auto'));
  assert.throws(()=>core.validateProjectTestReport(raw({...base,profile:legacy}),'typed'));
  assert.equal(core.classifyProjectTestResult(0,text,'','typed').status,'passed');
  assert.equal(core.classifyProjectTestResult(0,text,'').status,'error');
  assert.equal(core.classifyProjectTestResult(1,text,failure,'typed').status,'error');
  assert.equal(core.classifyProjectTestResult(0,text,'unexpected','typed').status,'error');
  const fail={...base,status:'failed',passed:0,failed:1,tests:[{...base.tests[0],status:'failed',value:'7'}]};
  assert.equal(core.classifyProjectTestResult(1,raw(fail),failure,'typed').status,'failed');
  assert.equal(core.classifyProjectTestResult(1,raw(fail),'DUR Genesis: DPM: project tests failed\n','typed').status,'error');
  assert.equal(core.classifyProjectTestResult(0,raw(fail),'','typed').status,'error');
});
test('typed suite rejects malformed or contradictory data including Bool test returns',()=>{
  for(const entry of [{...base.tests[0],value:{bool:true}},{...base.tests[0],value:'9223372036854775808'},
    {...base.tests[0],value:'1'},{...base.tests[0],fuel_used:0},{...base.tests[0],extra:true}]) {
    assert.throws(()=>core.validateProjectTestReport(raw({...base,tests:[entry]}),'typed'));
  }
  for(const r of [{...base,fuel_used:3},{...base,total:2},{...base,passed:0},{...base,profile:'genesis-typed-vm-v1'}])
    assert.throws(()=>core.validateProjectTestReport(raw(r),'typed'));
  assert.throws(()=>core.validateProjectTestReport(raw(base).replace('"total":1','"total":1,"total":1'),'typed'));
  assert.throws(()=>core.validateProjectTestReport('x'.repeat(131073),'typed'));
});
test('typed project fixed argv, refusal no retry, invalid profile no execution',{skip:process.platform==='win32'},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-typed-project-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const root=await fs.realpath(dir),binary=path.join(root,'compiler'),log=path.join(root,'log');
  await fs.writeFile(binary,'#!/usr/bin/env node\n'+
    'const fs=require("node:fs"),a=process.argv.slice(2);'+
    'fs.appendFileSync('+JSON.stringify(log)+',JSON.stringify(a)+"\\n");'+
    'if(a[0]==="typed")process.stdout.write('+JSON.stringify(raw(base))+');else process.stdout.write('+JSON.stringify(raw({...base,profile:legacy}))+');\n',{mode:0o700});
  assert.equal((await core.runProjectTests(binary,root,'typed')).status,'passed');
  assert.equal((await core.runProjectTests(binary,root,'legacy')).status,'passed');
  assert.equal((await core.runProjectTests(binary,root,'--out')).status,'error');
  const args=(await fs.readFile(log,'utf8')).trim().split('\n').map(JSON.parse);
  assert.deepEqual(args,[['typed','project','test',root],['project','test',root]]);
});
test('real typed v2 and legacy v1 read-only suite and cross-profile refusal',{skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const bin=path.resolve(process.env.DUR_GENESIS_PATH);
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-typed-dpm-real-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const root=await fs.realpath(dir);
  const snapshot=async folder=>Object.fromEntries(await Promise.all((await fs.readdir(folder)).sort().map(async name=>[name,await fs.readFile(path.join(folder,name),'utf8')])));
  async function make(name,isTyped,src){
    const folder=path.join(root,name);await fs.mkdir(folder);
    const manifest=(isTyped?'DURPROJECT 2':'DURPROJECT 1')+'\nname '+name+'\nversion 0.1.0\n'+(isTyped?'profile typed\n':'')+'entry main.dur\n';
    await fs.writeFile(path.join(folder,'dur.project'),manifest);await fs.writeFile(path.join(folder,'main.dur'),src);
    execFileSync(bin,[...(isTyped?['typed']:[]),'project','lock',folder],{shell:false});
    return folder;
  }
  const scalar='int main(){return 42;} int test_a(){return 0;}';
  const bool='bool gate(bool b){return !b;} int main(){return 42;} int test_a(){if(gate(false)){return 0;}else{return 1;}}';
  const old=await make('legacy',false,scalar), fresh=await make('typed',true,bool), failing=await make('typed-fail',true,bool+' int test_bad(){return 1/0;}');
  for(const [folder,p,other,status,id] of [[old,'legacy','typed','passed',legacy],[fresh,'typed','legacy','passed',typed],[failing,'typed','legacy','failed',typed]]){
    const before=await snapshot(folder);
    const result=await core.runProjectTests(bin,folder,p);
    assert.equal(result.status,status,result.stderr);assert.equal(result.report.profile,id);
    if(status==='failed')assert.equal(result.report.tests[1].trap.kind,'division_by_zero');
    const reject=await core.runProjectTests(bin,folder,other);
    assert.equal(reject.status,'error');assert.equal(reject.report,null);
    assert.deepEqual(await snapshot(folder),before);
  }
  const before=await snapshot(fresh);
  await fs.writeFile(path.join(fresh,'main.dur'),bool+'\n');
  const modified=await snapshot(fresh);
  assert.equal((await core.runProjectTests(bin,fresh,'typed')).status,'error');
  assert.deepEqual(await snapshot(fresh),modified);assert.equal(modified['dur.lock'],before['dur.lock']);
});
