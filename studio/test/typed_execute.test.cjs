'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {classifyTypedResult: classify, executeTyped}=require('../core.cjs');
const base={profile:'genesis-typed-vm-v1',outcome:'returned',value:{int:'42'},fuel_used:3,trace_truncated:false,trace:[]};
const raw=r=>JSON.stringify(r)+'\n';
const c=(r,code=0,stderr='')=>classify('run',code,raw(r),stderr,64);
test('typed check exact protocol and bounded count',()=>{
  let t='OK DURIR 8 i64-bool-checked (2 functions; no machine certification)\n';
  assert.equal(classify('check',0,t,'',64).outcome,'checked');
  for(const s of ['OK\n',t+'junk',t.replace('2 functions','129 functions'),t.replace('2 functions','0 functions')])
    assert.equal(classify('check',0,s,'',64).outcome,'error');
});
test('typed run exact i64 including precision edge',()=>{
  for(const n of ['42','-9223372036854775808','9223372036854775807'])
    assert.deepEqual(c({...base,value:{int:n}}).value,{int:n});
  for(const n of ['-0','01','+2','9223372036854775808',42])
    assert.equal(c({...base,value:{int:n}}).outcome,'error');
  assert.equal(c({...base,value:{bool:true}}).outcome,'error');
  assert.equal(c(base,1).outcome,'error');
  assert.equal(c(base,0,'unexpected').outcome,'error');
});
test('typed report refuses duplicates, unknown members, traces and malformed bytes',()=>{
  for(const s of [raw(base).replace('"fuel_used":3','"fuel_used":3,"fuel_used":3'),raw(base)+'\n','null\n','[1]\n','x'.repeat(17000)])
    assert.equal(classify('run',0,s,'',64).outcome,'error');
  for(const r of [{...base,extra:1},{...base,trace:[{}]},{...base,trace_truncated:true},{...base,fuel_used:65537},{...base,fuel_used:0}])
    assert.equal(c(r).outcome,'error');
});
test('valid trap exit0 remains error with no returned output; malformed trap refused',()=>{
  const {value,...r}=base;
  const trap={...r,outcome:'trapped',trap:{kind:'division_by_zero',function:'main',pc:2,span:[10,20]}};
  assert.equal(c(trap).outcome,'trapped');assert.equal(c(trap).ok,false);assert.equal(c(trap).stdout,'');
  for(const t of [{...trap.trap,kind:'fake'},{...trap.trap,pc:4096},{...trap.trap,span:[1,65]},{...trap.trap,kind:'fuel_exhausted'}])
    assert.equal(c({...trap,trap:t}).outcome,'error');
});
test('typed invalid mode/source refuse before subprocess',async()=>{
  await assert.rejects(executeTyped('unused','shell',''));
  await assert.rejects(executeTyped('unused','run','x'.repeat(65537)));
  const e=await executeTyped('','run','int main(){return 42;}');
  assert.equal(e.outcome,'error');assert.equal(e.profile,'typed');assert.equal(e.stdout,'');
});
test('real typed compiler check run trap refusal and recovery',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
  const bin=process.env.DUR_GENESIS_PATH;
  const source='bool flip(bool b){return !b;} int main(){if(flip(false)){return 42;}else{return 0;}}';
  assert.equal((await executeTyped(bin,'check',source)).outcome,'checked');
  assert.deepEqual((await executeTyped(bin,'run',source)).value,{int:'42'});
  const trap=await executeTyped(bin,'run','int main(){return 1/0;}');
  assert.equal(trap.outcome,'trapped');assert.equal(trap.trap.kind,'division_by_zero');
  assert.equal((await executeTyped(bin,'check','bool x(int a){return a;} int main(){return 0;}')).outcome,'error');
  assert.deepEqual((await executeTyped(bin,'run',source)).value,{int:'42'});
});
test('fixed typed subprocess argv, no retry and partial reports discarded',{skip:process.platform==='win32'},async t=>{
  const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-typed-execute-'));
  t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const binary=path.join(dir,'fixture'), log=path.join(dir,'args');
  await fs.writeFile(binary,'#!/usr/bin/env node\n'+
    'const fs=require("node:fs"),a=process.argv.slice(2);'+
    'fs.appendFileSync('+JSON.stringify(log)+',JSON.stringify(a)+"\\n");'+
    'if(fs.readFileSync(a[2],"utf8")==="REFUSE"){process.stdout.write("partial");process.stderr.write("private path");process.exit(1); }'+
    'if(a[1]==="check")process.stdout.write("OK DURIR 8 i64-bool-checked (1 functions; no machine certification)\\n");'+
    'else process.stdout.write('+JSON.stringify(raw(base))+');\n',{mode:0o700});
  assert.equal((await executeTyped(binary,'check','valid')).outcome,'checked');
  assert.equal((await executeTyped(binary,'run','valid')).outcome,'returned');
  const refusal=await executeTyped(binary,'run','REFUSE');
  assert.equal(refusal.outcome,'error');assert.equal(refusal.stdout,'');assert.ok(!refusal.stderr.includes('private path'));
  const args=(await fs.readFile(log,'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(args.length,3);
  assert.deepEqual(args.map(a=>[...a.slice(0,2),path.basename(a[2]),...a.slice(3)]),[
    ['typed','check','buffer.dur'],['typed','run','buffer.dur','--fuel','65536','--trace','0'],['typed','run','buffer.dur','--fuel','65536','--trace','0']
  ]);
});
