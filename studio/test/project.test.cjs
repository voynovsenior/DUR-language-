'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const core = require('../core.cjs');

const failure = 'DUR Genesis: DPM: project tests failed\n';
const json = value => JSON.stringify(value)+'\n';
function report() {
  return {
    profile:'genesis-project-test-v1',project:'demo',version:'0.1.0',status:'failed',
    total:2,passed:1,failed:1,max_tests:32,fuel_per_test:65536,fuel_used:4,
    tests:[
      {name:'test_a',status:'passed',outcome:'returned',value:'0',fuel_used:1},
      {name:'test_z',status:'failed',outcome:'trapped',
        trap:{kind:'overflow',function:'helper',pc:2,span:[10,20]},fuel_used:3}
    ]
  };
}
function passReport() {
  const r=report();
  r.status='passed';r.total=1;r.passed=1;r.failed=0;r.fuel_used=1;r.tests.pop();
  return r;
}

test('DPM report exact schema and status/exit agreement',()=>{
  const r=report(), passed=passReport();
  assert.deepEqual(core.validateProjectTestReport(json(r)),r);
  assert.deepEqual(core.validateProjectTestReport(JSON.stringify(r)+'\r\n'),r);
  assert.deepEqual(core.classifyProjectTestResult(1,json(r),failure),
    {ok:false,status:'failed',report:r,stderr:failure});
  assert.deepEqual(core.classifyProjectTestResult(0,json(passed),''),
    {ok:true,status:'passed',report:passed,stderr:''});
  for (const [exit,out,err] of [
    [0,json(r),''],[1,json(passed),failure],[1,json(r),'unrelated error'],
    [0,json(passed),'warning'],[2,json(r),failure],[1,'',failure],
  ]) {
    const result=core.classifyProjectTestResult(exit,out,err);
    assert.equal(result.status,'error');assert.equal(result.report,null);assert.equal(result.ok,false);
  }
});

test('rejects forged fields, totals, order, path and malformed numeric claims',()=>{
  const mutations=[
    r=>r.path='/private/path',
    r=>r.profile='unknown',r=>r.project='../../bad',r=>r.project='com0',
    r=>r.project='demo\n',r=>r.version='00.1.0',r=>r.version='0.1.4294967296',
    r=>r.version='0.1.0\n',r=>r.total=0,r=>r.total=33,r=>r.passed=2,r=>r.failed=0,
    r=>r.status='passed',r=>r.max_tests=31,r=>r.fuel_per_test=1,r=>r.fuel_used=3,
    r=>r.fuel_used=4.5,r=>r.tests.reverse(),r=>r.tests[1].name=r.tests[0].name,
    r=>r.tests[0].name='other',r=>r.tests[0].name='test_a\n',r=>r.tests[0].name='test_bad/name',
    r=>r.tests[0].status='failed',r=>r.tests[0].value=0,r=>r.tests[0].value='-0',
    r=>r.tests[0].value='0\n',r=>r.tests[0].value='9223372036854775808',
    r=>r.tests[0].value='-9223372036854775809',r=>r.tests[0].fuel_used=0,
    r=>r.tests[0].fuel_used=65537,r=>r.tests[0].trap={},
    r=>r.tests[1].trap.kind='panic',r=>r.tests[1].trap.kind='fuel_exhausted',
    r=>r.tests[1].trap.function='../../path',r=>r.tests[1].trap.pc=4096,
    r=>r.tests[1].trap.span=[2,2],r=>r.tests[1].trap.span=[0,65537],
    r=>r.tests[1].trap.extra='payload',r=>r.tests[1].value='1',
  ];
  for (const mutate of mutations) {
    const r=report();mutate(r);
    assert.throws(()=>core.validateProjectTestReport(json(r)));
    assert.equal(core.classifyProjectTestResult(1,json(r),failure).report,null);
  }
  for (const raw of [
    '', 'null\n', '[]\n', json(report())+'{}\n', json(report()).trim(),
    json(report()).replace('"total":2','"total":99,"total":2'),
    ' '.repeat(128*1024)+json(report()),
  ]) assert.throws(()=>core.validateProjectTestReport(raw));
  // Signed endpoints are valid nonzero failing returns, not JS Numbers.
  for (const value of ['-9223372036854775808','9223372036854775807']) {
    const r=report();
    r.tests[1]={name:'test_z',status:'failed',outcome:'returned',value,fuel_used:3};
    assert.deepEqual(core.validateProjectTestReport(json(r)),r);
  }
});

test('requires a selected absolute directory and trusted accessible executable',async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-test-path-'));
  t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  for (const [binary,root] of [
    ['',dir],[path.join(dir,'missing'),dir],[process.execPath,'relative'],
    [process.execPath,path.join(dir,'missing')],[dir,dir],
  ]) {
    const r=await core.runProjectTests(binary,root);
    assert.equal(r.status,'error');assert.equal(r.report,null);
  }
  if(process.platform!=='win32') {
    const alias=path.join(dir,'alias');
    const actual=path.join(dir,'actual');await fs.mkdir(actual);
    await fs.symlink(actual,alias);
    const r=await core.runProjectTests(process.execPath,alias+'/.');
    assert.equal(r.status,'error');assert.equal(r.report,null);
    await fs.mkdir(path.join(actual,'child'));
    const throughAlias=await core.runProjectTests(process.execPath,path.join(alias,'child'));
    assert.equal(throughAlias.status,'error');assert.equal(throughAlias.report,null);
  }
});

test('real Genesis locked pass/fail report, stale lock, and no mutations',
  {skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const binary=path.resolve(process.env.DUR_GENESIS_PATH);
  const base=await fs.mkdtemp(path.join(os.tmpdir(),'studio-real-dpm-'));
  t.after(()=>fs.rm(base,{recursive:true,force:true}));
  const project=async(name,source)=>{
    const dir=path.join(base,name);
    execFileSync(binary,['new',dir],{shell:false});
    await fs.writeFile(path.join(dir,'main.dur'),source);
    execFileSync(binary,['project','lock',dir],{shell:false});
    return fs.realpath(dir);
  };
  const snapshot=async dir=>Object.fromEntries(await Promise.all(
    (await fs.readdir(dir)).sort().map(async n=>[n,(await fs.readFile(path.join(dir,n))).toString('base64')])));
  const passedDir=await project('pass-suite','int test_z(){return 0;} int test_a(){return 1-1;} int main(){return 1;}');
  const before=await snapshot(passedDir);
  const a=await core.runProjectTests(binary,passedDir);
  assert.equal(a.status,'passed',a.stderr);assert.equal(a.ok,true);
  assert.deepEqual(a.report.tests.map(x=>x.name),['test_a','test_z']);
  assert.deepEqual(await snapshot(passedDir),before);
  const failedDir=await project('fail-suite','int test_z(){return 0;} int test_a(){return 1/0;} int test_b(){return -2;} int main(){return 0;}');
  const failedBefore=await snapshot(failedDir);
  const b=await core.runProjectTests(binary,failedDir);
  assert.equal(b.status,'failed',b.stderr);assert.equal(b.ok,false);
  assert.equal(b.report.failed,2);
  assert.equal(b.report.tests[0].trap.kind,'division_by_zero');
  assert.equal(b.report.tests[1].value,'-2');assert.equal(b.report.tests[2].status,'passed');
  assert.deepEqual(await snapshot(failedDir),failedBefore);
  await fs.writeFile(path.join(failedDir,'main.dur'),'int test_a(){return 0;} int main(){return 0;}');
  const staleBefore=await snapshot(failedDir);
  const c=await core.runProjectTests(binary,failedDir);
  assert.equal(c.status,'error');assert.equal(c.report,null);
  assert.match(c.stderr,/lock mismatch/);
  assert.deepEqual(await snapshot(failedDir),staleBefore);
});
