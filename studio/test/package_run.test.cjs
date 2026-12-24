'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{createHash}=require('node:crypto'),core=require('../core.cjs');
const sha=x=>createHash('sha256').update(x).digest('hex');
test('real package run returns and traps, rejects wrong pin/budget and tamper; no writes',{skip:!process.env.DUR_GENESIS_PATH},async t=>{
 const temp=await fs.mkdtemp(path.join(os.tmpdir(),'studio-package-run-'));t.after(()=>fs.rm(temp,{recursive:true,force:true}));
 const root=await fs.realpath(temp),bin=path.resolve(process.env.DUR_GENESIS_PATH),call=args=>execFileSync(bin,args,{encoding:'utf8'});
 for(const [name,source,outcome] of [['returned','int main(){return 42;}\n','returned'],['trapped','int main(){return 1/0;}\n','trapped']]){
  const dir=path.join(root,name);call(['typed','new',dir]);await fs.writeFile(path.join(dir,'main.dur'),source);await fs.unlink(path.join(dir,'dur.lock')).catch(()=>{});
  call(['typed','project','lock',dir]);call(['typed','project','build',dir]);const lock=sha(await fs.readFile(path.join(dir,'dur.lock')));
  call(['typed','project','pack',dir,'--lock-sha256',lock,'--budget','100']);
  const file=path.join(dir,'project.durpkg'),pin=sha(await fs.readFile(file)),snapshot=async()=>Object.fromEntries(await Promise.all((await fs.readdir(dir)).map(async k=>[k,sha(await fs.readFile(path.join(dir,k)))])));
  const before=await snapshot(),r=await core.runPinnedPackage(bin,file,pin,'100',async()=>true);
  assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.status,outcome);
  assert.equal(outcome==='returned'?r.report.value.int:r.report.trap.kind,outcome==='returned'?'42':'division_by_zero');
  const direct=call(['typed','package','run-verified',file,'--sha256',pin,'--budget','100']);assert.deepEqual(r.report,JSON.parse(direct));
  for(const [p,b,current] of [['0'.repeat(64),'100',true],[pin,'1',true],[pin,'100',false]])assert.equal((await core.runPinnedPackage(bin,file,p,b,async()=>current)).ok,false);
  assert.throws(()=>core.validatePackageRun(direct.replace('"signature_verified":false','"signature_verified":true'),pin,'100'));
  assert.deepEqual(await snapshot(),before);
 }
});
