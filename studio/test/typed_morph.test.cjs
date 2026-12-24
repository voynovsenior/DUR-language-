'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {execFileSync}=require('node:child_process');
const core=require('../core.cjs');

const genesis=process.env.DUR_GENESIS_PATH && path.resolve(process.env.DUR_GENESIS_PATH);
const typedSource='bool flip(bool x){return !x;} int main(){bool b=flip(false);if(b){return 42;}else{return 0;}}';
const legacyOnly='T id<T>(T a){return a;} int main(){return id(42);}';
const langs=['c','rust','python','go'];

test('typed Morph exact key allowlist cannot introduce arbitrary argv',async()=>{
  for(const key of ['typed:','typed:llvm','typed:C','typed:../c','typed:c --out x',
    'typed:go\n','typed:rust:python','__proto__','typed',null,[],new String('typed:c')]) {
    await assert.rejects(()=>core.morphPreview('unused',key,typedSource),/язык Morph/);
  }
  await assert.rejects(()=>core.morphPreview('unused','typed:c','ё'.repeat(32769)),/Размер/);
});

test('typed Morph routes only fixed argv and never falls back on refusal',
  {skip:process.platform==='win32'},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-typed-argv-'));
  t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  // Test-only executable fixture; production always accepts a trusted
  // main-process compiler. Record exact argv and source data.
  const fixture=path.join(dir,'fixture');
  await fs.writeFile(fixture, '#!/usr/bin/env node\n'+
    "const fs=require('node:fs');const a=process.argv.slice(2);const typed=a[0]==='typed';"+
    "if(typed && fs.readFileSync(a[2],'utf8')==='REFUSE'){process.stdout.write('partial');process.stderr.write('typed refused');process.exit(1);}"+
    "process.stdout.write(JSON.stringify(a));\n",{mode:0o700});
  for(const lang of langs){
    const legacy=await core.morphPreview(fixture,lang,'int main(){return 42;}');
    const typed=await core.morphPreview(fixture,'typed:'+lang,typedSource);
    assert.equal(legacy.ok,true,legacy.stderr);assert.equal(typed.ok,true,typed.stderr);
    const a=JSON.parse(legacy.stdout),b=JSON.parse(typed.stdout);
    assert.deepEqual([a[0],...a.slice(2)],['convert','--to',lang]);
    assert.deepEqual([b[0],b[1],...b.slice(3)],['typed','convert','--to',lang]);
    assert.equal(path.basename(a[1]),'buffer.dur');assert.equal(path.basename(b[2]),'buffer.dur');
    assert.equal(a.length,4);assert.equal(b.length,5);
  }
  const refused=await core.morphPreview(fixture,'typed:c','REFUSE');
  assert.equal(refused.ok,false);assert.equal(refused.stdout,'');assert.match(refused.stderr,/typed refused/);
});

test('actual typed CLI previews match all four typed routes with Bool values',
  {skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-typed-real-'));
  t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  for(const lang of langs) {
    const expected=execFileSync(genesis,['typed','convert',source,'--to',lang],{encoding:'utf8',shell:false});
    const result=await core.morphPreview(genesis,'typed:'+lang,typedSource);
    assert.equal(result.ok,true,result.stderr);
    assert.equal(result.stdout,expected);
    assert.match(result.stdout,/flip/);
    const legacy=await core.morphPreview(genesis,lang,typedSource);
    assert.equal(legacy.ok,false,legacy.stderr);assert.equal(legacy.stdout,'');
  }
});

test('actual typed refusal does not auto-fallback, legacy remains intact',
  {skip:!genesis},async()=>{
  // The explicitly separate IR8 profile refuses generics even when the
  // established IR1–7 i64-only specialization profile accepts the source.
  for(const lang of langs) {
    const typed=await core.morphPreview(genesis,'typed:'+lang,legacyOnly);
    assert.equal(typed.ok,false,typed.stderr);assert.equal(typed.stdout,'');assert.ok(typed.stderr);
    const legacy=await core.morphPreview(genesis,lang,legacyOnly);
    assert.equal(legacy.ok,true,legacy.stderr);assert.match(legacy.stdout,/id/);
    const repaired=await core.morphPreview(genesis,'typed:'+lang,typedSource);
    assert.equal(repaired.ok,true,repaired.stderr);
  }
});
