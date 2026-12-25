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
    'typed:go\n','javascript','typed:js','cpp','c++','typed:c++','typed:cpp --out x','typescript','ts','typed:ts','typed:typescript --out x','java','typed:Java','typed:java --out x','wat','wasm','typed:wasm','typed:wat --out x','zig','typed:Zig','typed:zig --out x','kotlin','kt','typed:kt','typed:Kotlin','typed:kotlin --out x','csharp','cs','typed:cs','typed:Csharp','typed:csharp --out x','swift','typed:Swift','typed:swift --out x','typed:javascript:rust','typed:javascript --out x','typed:rust:python','__proto__','typed',null,[],new String('typed:c')]) {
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
  const js=await core.morphPreview(fixture,'typed:javascript',typedSource);
  const a=JSON.parse(js.stdout);assert.deepEqual([a[0],a[1],...a.slice(3)],['typed','convert','--to','javascript']);assert.equal(path.basename(a[2]),'buffer.dur');
  const cpp=await core.morphPreview(fixture,'typed:cpp',typedSource);const c=JSON.parse(cpp.stdout);assert.deepEqual([c[0],c[1],...c.slice(3)],['typed','convert','--to','cpp']);
  const ts=await core.morphPreview(fixture,'typed:typescript',typedSource);const tsArgs=JSON.parse(ts.stdout);assert.deepEqual([tsArgs[0],tsArgs[1],...tsArgs.slice(3)],['typed','convert','--to','typescript']);
  const java=await core.morphPreview(fixture,'typed:java',typedSource);const javaArgs=JSON.parse(java.stdout);assert.deepEqual([javaArgs[0],javaArgs[1],...javaArgs.slice(3)],['typed','convert','--to','java']);
  const wat=await core.morphPreview(fixture,'typed:wat',typedSource);const watArgs=JSON.parse(wat.stdout);assert.deepEqual([watArgs[0],watArgs[1],...watArgs.slice(3)],['typed','convert','--to','wat']);
  const zig=await core.morphPreview(fixture,'typed:zig',typedSource);const zigArgs=JSON.parse(zig.stdout);assert.deepEqual([zigArgs[0],zigArgs[1],...zigArgs.slice(3)],['typed','convert','--to','zig']);
  const kotlin=await core.morphPreview(fixture,'typed:kotlin',typedSource);const kotlinArgs=JSON.parse(kotlin.stdout);assert.deepEqual([kotlinArgs[0],kotlinArgs[1],...kotlinArgs.slice(3)],['typed','convert','--to','kotlin']);
  const csharp=await core.morphPreview(fixture,'typed:csharp',typedSource);const csharpArgs=JSON.parse(csharp.stdout);assert.deepEqual([csharpArgs[0],csharpArgs[1],...csharpArgs.slice(3)],['typed','convert','--to','csharp']);
  const swift=await core.morphPreview(fixture,'typed:swift',typedSource);const swiftArgs=JSON.parse(swift.stdout);assert.deepEqual([swiftArgs[0],swiftArgs[1],...swiftArgs.slice(3)],['typed','convert','--to','swift']);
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

test('actual typed JavaScript export equals CLI and Node checked BigInt execution; generated ESM not admitted as annotated JS source', {skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-js-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur'),output=path.join(dir,'output.mjs');
  const actual=await core.morphPreview(genesis,'typed:javascript',typedSource);assert.equal(actual.ok,true,actual.stderr);
  await fs.writeFile(source,typedSource);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','javascript'],{encoding:'utf8'}));
  assert.match(actual.stdout,/export function dur_fn_main\(\)/);assert.match(actual.stdout,/BigInt/);
  await fs.writeFile(output,actual.stdout);assert.equal(execFileSync(process.execPath,[output],{encoding:'utf8'}),'42\n');
  const overflow=await core.morphPreview(genesis,'typed:javascript','int main(){return 9223372036854775807+1;}');
  assert.equal(overflow.ok,true,overflow.stderr);await fs.writeFile(output,overflow.stdout);
  const trap=require('node:child_process').spawnSync(process.execPath,[output],{encoding:'utf8'});
  assert.equal(trap.status,1);assert.equal(trap.stdout,'');assert.equal(trap.stderr,'DUR: arithmetic trap\n');
  const invalid=await core.morphPreview(genesis,'typed:javascript','int main(){return unknown;}');assert.equal(invalid.ok,false);assert.equal(invalid.stdout,'');
  assert.deepEqual(core.importChoice('source','javascript').extensions,['js','mjs']);assert.throws(()=>core.importChoice('metadata','javascript'));
  const generated=await core.importTyped(genesis,'source','javascript',Buffer.from(actual.stdout));assert.equal(generated.ok,false);assert.equal(generated.stdout,'');
});

test('actual typed C++17 export exactly matches CLI; generated export refused by source-only import, metadata unavailable',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-cpp-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:cpp',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','cpp'],{encoding:'utf8'}));
  assert.match(actual.stdout,/checked C\+\+17/);assert.match(actual.stdout,/dur_fn_main/);assert.match(actual.stdout,/DurTrap/);
  const refused=await core.morphPreview(genesis,'typed:cpp','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.equal(core.importChoice('source','cpp').extension,'cpp');assert.throws(()=>core.importChoice('source','c++'));assert.throws(()=>core.importChoice('metadata','cpp'));
  const generatedRefusal=await core.importTyped(genesis,'source','cpp',Buffer.from(actual.stdout));assert.equal(generatedRefusal.ok,false);assert.equal(generatedRefusal.stdout,'');
});
test('native Linux C++17 fixture42 and overflow trap when C++ compiler is present',{skip:!genesis||process.platform!=='linux'},async t=>{
  const {spawnSync}=require('node:child_process');if(spawnSync('c++',['--version']).status!==0){t.skip('C++ compiler not available');return;}
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-cpp-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  for(const [name,source,exit,stdout,stderr] of [['returned',typedSource,0,'42\n',''],['trapped','int main(){return 9223372036854775807+1;}',1,'','DUR: arithmetic trap\n']]){
    const actual=await core.morphPreview(genesis,'typed:cpp',source);assert.equal(actual.ok,true,actual.stderr);
    const file=path.join(dir,name+'.cpp'),out=path.join(dir,name);await fs.writeFile(file,actual.stdout);
    const compiled=spawnSync('c++',['-std=c++17','-Wall','-Wextra','-Werror',file,'-o',out],{encoding:'utf8',timeout:30000});
    assert.equal(compiled.status,0,compiled.stderr);const run=spawnSync(out,[],{encoding:'utf8',timeout:10000});
    assert.equal(run.status,exit);assert.equal(run.stdout,stdout);assert.equal(run.stderr,stderr);
  }
});

test('actual typed TypeScript export matches CLI, strict types; generated TS refused by source subset',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-ts-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:typescript',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','typescript'],{encoding:'utf8'}));
  assert.match(actual.stdout,/typed TypeScript ESM export/);assert.match(actual.stdout,/dur_fn_main\(\): bigint/);assert.match(actual.stdout,/boolean/);assert.match(actual.stdout,/DurTrapKind/);
  const refused=await core.morphPreview(genesis,'typed:typescript','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.deepEqual(core.importChoice('source','typescript').extensions,['ts','mts']);assert.throws(()=>core.importChoice('metadata','typescript'));
  const generated=await core.importTyped(genesis,'source','typescript',Buffer.from(actual.stdout));assert.equal(generated.ok,false);assert.equal(generated.stdout,'');
});
test('provisioned tsc5.9.3 strict TypeScript fixture and Node actual bigint/trap execution',{skip:!genesis||!process.env.DUR_TSC_PATH},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-ts-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const tsc=path.resolve(process.env.DUR_TSC_PATH);
  assert.equal(execFileSync(process.execPath,[tsc,'--version'],{encoding:'utf8'}).trim(),'Version 5.9.3');
  const source=path.join(dir,'returned.mts'),bad=path.join(dir,'trapped.mts');
  for(const [file,text] of [[source,typedSource],[bad,'int main(){return 9223372036854775807+1;}']]){
    const actual=await core.morphPreview(genesis,'typed:typescript',text);assert.equal(actual.ok,true,actual.stderr);await fs.writeFile(file,actual.stdout);
  }
  execFileSync(process.execPath,[tsc,'--strict','--target','ES2020','--module','NodeNext','--moduleResolution','NodeNext','--noEmitOnError',source,bad],{encoding:'utf8',timeout:30000});
  const runner=path.join(dir,'runner.mjs');
  await fs.writeFile(runner,"import {dur_fn_main} from './returned.mjs';import {dur_fn_main as trap,DurTrap} from './trapped.mjs';if(dur_fn_main()!==42n)throw Error('wrong bigint');try{trap();throw Error('missing trap')}catch(e){if(!(e instanceof DurTrap)||e.kind!=='overflow')throw e}console.log('42 and overflow');");
  assert.equal(execFileSync(process.execPath,[runner],{encoding:'utf8'}),'42 and overflow\n');
});

test('actual typed Java export exactly matches CLI, fixed public class; generated Java refused by restricted source profile',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-java-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:java',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','java'],{encoding:'utf8'}));
  assert.match(actual.stdout,/public final class DurProgram/);assert.match(actual.stdout,/dur_fn_main\(\)/);assert.match(actual.stdout,/Boolean/);assert.match(actual.stdout,/DurTrap/);
  const refused=await core.morphPreview(genesis,'typed:java','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.equal(core.importChoice('source','java').extension,'java');assert.throws(()=>core.importChoice('metadata','java'));
  const generated=await core.importTyped(genesis,'source','java',Buffer.from(actual.stdout),null,'DurProgram.java');assert.equal(generated.ok,false);assert.equal(generated.stdout,'');
});
test('native JVM javac module compiles Java fixtures with checked result and trap',{skip:!genesis||process.platform!=='linux'},async t=>{
  const {spawnSync}=require('node:child_process'),java=process.env.DUR_JAVA_PATH||'java';
  const compiler=['-m','jdk.compiler/com.sun.tools.javac.Main'];
  const version=spawnSync(java,[...compiler,'--version'],{encoding:'utf8'});
  if(version.status!==0&&!process.env.DUR_JAVA_PATH){t.skip('JDK compiler module unavailable');return;}
  assert.equal(version.status,0,version.stderr);
  if(process.env.DUR_JAVA_VERSION)assert.equal(version.stdout.trim(),'javac '+process.env.DUR_JAVA_VERSION);
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-java-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  for(const [name,source,exit,stdout,stderr] of [['returned','int add(int a){return a+1;} bool flip(bool b){return !b;} int main(){if(flip(false)){return add(41);}else{return 0;}}',0,'42\n',''],['trapped','int main(){return 9223372036854775807+1;}',1,'','DUR: arithmetic trap\n']]){
    const folder=path.join(dir,name);await fs.mkdir(folder);const file=path.join(folder,'DurProgram.java');
    const actual=await core.morphPreview(genesis,'typed:java',source);assert.equal(actual.ok,true,actual.stderr);await fs.writeFile(file,actual.stdout);
    const compiled=spawnSync(java,[...compiler,'-Xlint:all','-Werror','-d',folder,file],{encoding:'utf8',timeout:30000});assert.equal(compiled.status,0,compiled.stderr);
    const result=spawnSync(java,['-cp',folder,'DurProgram'],{encoding:'utf8',timeout:15000});
    assert.equal(result.status,exit);assert.equal(result.stdout,stdout);assert.equal(result.stderr,stderr);
    if(name==='returned'){
      const driver=path.join(folder,'Driver.java');await fs.writeFile(driver,'public final class Driver { public static void main(String[] args) { if(DurProgram.dur_fn_add(Long.valueOf(41L))!=42L || !DurProgram.dur_fn_flip(Boolean.FALSE)) throw new AssertionError(); }}');
      const outside=spawnSync(java,[...compiler,'-Xlint:all','-Werror','-cp',folder,'-d',folder,driver],{encoding:'utf8',timeout:30000});assert.equal(outside.status,0,outside.stderr);
      assert.equal(spawnSync(java,['-cp',folder,'Driver'],{encoding:'utf8',timeout:15000}).status,0);
    }
  }
});

test('actual typed WAT text export exactly matches CLI; generated wrapper refused and no Wasm binary or metadata import',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-wat-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:wat',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','wat'],{encoding:'utf8'}));
  assert.match(actual.stdout,/typed WebAssembly text/);assert.match(actual.stdout,/\(module/);assert.match(actual.stdout,/dur_fn_main/);assert.match(actual.stdout,/dur_last_trap/);
  const refused=await core.morphPreview(genesis,'typed:wat','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.equal(core.importChoice('source','wat').extension,'wat');for(const lang of ['wasm','webassembly'])assert.throws(()=>core.importChoice('source',lang));for(const lang of ['wat','wasm','webassembly'])assert.throws(()=>core.importChoice('metadata',lang));
  const generatedRefusal=await core.importTyped(genesis,'source','wat',Buffer.from(actual.stdout));assert.equal(generatedRefusal.ok,false);assert.equal(generatedRefusal.stdout,'');
});
test('provisioned WABT1.0.39 converts emitted WAT externally; Node executes real i64/Bool and checked traps',{skip:!genesis||!process.env.DUR_WAT2WASM_PATH},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-wat-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const tool=path.resolve(process.env.DUR_WAT2WASM_PATH);
  const sha=require('node:crypto').createHash('sha256').update(await fs.readFile(tool)).digest('hex');
  assert.equal(sha,'03a9d82d25f372d735eb8c8a27373012d3e7a072a4258f3f5a3a4bd004e4a703');
  assert.equal(execFileSync(process.execPath,[tool,'--version'],{encoding:'utf8'}).trim(),'1.0.39');
  const actual=await core.morphPreview(genesis,'typed:wat','int add(int a,int b){return a+b;} bool flip(bool b){return !b;} int main(){return add(41,1);}');
  assert.equal(actual.ok,true,actual.stderr);
  const file=path.join(dir,'module.wat'),compiled=path.join(dir,'module.wasm');await fs.writeFile(file,actual.stdout);
  execFileSync(process.execPath,[tool,file,'-o',compiled],{encoding:'utf8',timeout:30000});
  const mod=await WebAssembly.compile(await fs.readFile(compiled));assert.deepEqual(WebAssembly.Module.imports(mod),[]);
  const e=(await WebAssembly.instantiate(mod)).exports;
  assert.equal(e.dur_fn_main(),42n);assert.equal(e.dur_last_trap(),0);
  assert.equal(e.dur_fn_flip(0),1);assert.equal(e.dur_last_trap(),0);
  assert.throws(()=>e.dur_fn_flip(2),WebAssembly.RuntimeError);assert.equal(e.dur_last_trap(),4);
  assert.throws(()=>e.dur_fn_add(9223372036854775807n,1n),WebAssembly.RuntimeError);assert.equal(e.dur_last_trap(),1);
  assert.equal(e.dur_fn_add(41n,1n),42n);assert.equal(e.dur_last_trap(),0);
});

test('actual Zig typed preview matches exact CLI; generated export refused by source-only import, metadata unavailable',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-zig-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:zig',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','zig'],{encoding:'utf8'}));
  assert.match(actual.stdout,/typed Zig export/);assert.match(actual.stdout,/pub const DurError/);assert.match(actual.stdout,/pub fn dur_fn_main\(\)/);assert.match(actual.stdout,/@compileError/);
  const refused=await core.morphPreview(genesis,'typed:zig','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.equal(core.importChoice('source','zig').extension,'zig');assert.throws(()=>core.importChoice('metadata','zig'));
  const generatedRefusal=await core.importTyped(genesis,'source','zig',Buffer.from(actual.stdout));assert.equal(generatedRefusal.ok,false);assert.equal(generatedRefusal.stdout,'');
});
test('provisioned Zig 0.14.1 compiles actual preview and executes typed wrappers with checked traps',{skip:!genesis||!process.env.DUR_ZIG_PATH},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-zig-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const tool=path.resolve(process.env.DUR_ZIG_PATH);
  assert.equal(execFileSync(tool,['version'],{encoding:'utf8'}).trim(),'0.14.1');
  const actual=await core.morphPreview(genesis,'typed:zig','int add(int a,int b){return a+b;} bool flip(bool b){return !b;} int main(){return add(41,1);}');
  assert.equal(actual.ok,true,actual.stderr);
  await fs.writeFile(path.join(dir,'dur_program.zig'),actual.stdout);
  await fs.writeFile(path.join(dir,'check.zig'),'const std=@import("std"); const dur=@import("dur_program.zig"); test "checked DUR" {try std.testing.expectEqual(@as(i64,42),try dur.dur_fn_main()); try std.testing.expectEqual(true,try dur.dur_fn_flip(false));try std.testing.expectError(error.Overflow,dur.dur_fn_add(@as(i64,9223372036854775807),@as(i64,1)));}');
  execFileSync(tool,['test','check.zig','-O','ReleaseSafe','--cache-dir',path.join(dir,'cache'),'--global-cache-dir',process.env.DUR_ZIG_CACHE||path.join(dir,'global')],{cwd:dir,timeout:120000,stdio:'pipe'});
});

test('actual Kotlin/JVM typed preview matches exact CLI; generated export refused by source-only import, metadata unavailable',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-kotlin-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:kotlin',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','kotlin'],{encoding:'utf8'}));
  assert.match(actual.stdout,/typed Kotlin\/JVM export/);assert.match(actual.stdout,/object DurProgram/);assert.match(actual.stdout,/fun dur_fn_main\(\): Long/);assert.match(actual.stdout,/Boolean/);assert.match(actual.stdout,/DurTrap/);
  const refused=await core.morphPreview(genesis,'typed:kotlin','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.equal(core.importChoice('source','kotlin').extension,'kt');assert.throws(()=>core.importChoice('metadata','kotlin'));
  const generatedRefusal=await core.importTyped(genesis,'source','kotlin',Buffer.from(actual.stdout));assert.equal(generatedRefusal.ok,false);assert.equal(generatedRefusal.stdout,'');
});
test('provisioned Kotlin 2.2.21/JVM compiles actual preview and executes Long/Boolean wrappers with checked traps',{skip:!genesis||!process.env.DUR_KOTLINC_PATH||!process.env.DUR_JAVA_PATH},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-kotlin-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const tool=path.resolve(process.env.DUR_KOTLINC_PATH),java=await fs.realpath(process.env.DUR_JAVA_PATH);
  const env={...process.env,JAVA_HOME:path.dirname(path.dirname(java))};
  const version=require('node:child_process').spawnSync(tool,['-version'],{encoding:'utf8',timeout:30000,env});
  assert.equal(version.status,0);assert.match(version.stdout+version.stderr,/kotlinc-jvm 2\.2\.21/);
  const actual=await core.morphPreview(genesis,'typed:kotlin','int add(int a,int b){return a+b;} bool flip(bool b){return !b;} int main(){return add(41,1);}');
  assert.equal(actual.ok,true,actual.stderr);
  const source=path.join(dir,'DurProgram.kt'),driver=path.join(dir,'Fixture.kt'),jar=path.join(dir,'fixture.jar');
  await fs.writeFile(source,actual.stdout);
  await fs.writeFile(driver,'fun main() { check(DurProgram.dur_fn_main()==42L); check(DurProgram.dur_fn_flip(false)); try { DurProgram.dur_fn_add(Long.MAX_VALUE,1L); error("overflow not trapped") } catch (e:DurProgram.DurTrap) { check(e.kind==DurProgram.TrapKind.overflow) }; println("fixture-ok") }');
  execFileSync(tool,['-Werror','-jvm-target','21','-include-runtime','-d',jar,source,driver],{cwd:dir,timeout:120000,stdio:'pipe',env});
  assert.equal(execFileSync(java,['-cp',jar,'DurProgram'],{encoding:'utf8',timeout:10000}),'42\n');
  assert.equal(execFileSync(java,['-cp',jar,'FixtureKt'],{encoding:'utf8',timeout:10000}),'fixture-ok\n');
});

test('actual C#/.NET typed preview matches exact CLI; generated export refused by source-only import, metadata unavailable',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-csharp-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:csharp',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','csharp'],{encoding:'utf8'}));
  assert.match(actual.stdout,/typed C# export/);assert.match(actual.stdout,/public static class DurProgram/);assert.match(actual.stdout,/public static long dur_fn_main\(\)/);assert.match(actual.stdout,/DurTrap/);assert.match(actual.stdout,/exact long required/);
  const refused=await core.morphPreview(genesis,'typed:csharp','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.equal(core.importChoice('source','csharp').extension,'cs');assert.throws(()=>core.importChoice('source','cs'));for(const lang of ['csharp','cs'])assert.throws(()=>core.importChoice('metadata',lang));
  const generatedRefusal=await core.importTyped(genesis,'source','csharp',Buffer.from(actual.stdout));assert.equal(generatedRefusal.ok,false);assert.equal(generatedRefusal.stdout,'');
});
test('provisioned .NET10.0.405 Roslyn compiles actual preview offline and executes exact boxed long/bool and checked traps',{skip:!genesis||!process.env.DUR_DOTNET_PATH},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-csharp-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const tool=path.resolve(process.env.DUR_DOTNET_PATH),root=path.dirname(tool),csc=path.join(root,'sdk/10.0.405/Roslyn/bincore/csc.dll'),ref=path.join(root,'packs/Microsoft.NETCore.App.Ref/10.0.16/ref/net10.0');
  assert.equal(execFileSync(tool,['--version'],{encoding:'utf8'}).trim(),'10.0.405');
  const actual=await core.morphPreview(genesis,'typed:csharp','int add(int a,int b){return a+b;} bool flip(bool b){return !b;} int main(){return add(41,1);}');
  assert.equal(actual.ok,true,actual.stderr);
  const source=path.join(dir,'DurProgram.cs'),driver=path.join(dir,'Fixture.cs'),out=path.join(dir,'Fixture.dll'),standalone=path.join(dir,'DurProgram.dll');
  await fs.writeFile(source,actual.stdout);
  await fs.writeFile(driver,'public static class Fixture { public static int Main() { if (DurProgram.dur_fn_main()!=42L || !DurProgram.dur_fn_flip(false)) return 1; try { DurProgram.dur_fn_add(1,2L); return 2; } catch(System.ArgumentException) {} try { DurProgram.dur_fn_add(long.MaxValue,1L); return 3; } catch(DurProgram.DurTrap e) { if(e.Kind!=DurProgram.DurError.Overflow) return 4; } System.Console.WriteLine("fixture-ok"); return 0; }}');
  const refs=(await fs.readdir(ref)).filter(x=>x.endsWith('.dll')).sort().map(x=>'-reference:'+path.join(ref,x));assert.ok(refs.length>10);
  const flags=[csc,'-nologo','-noconfig','-nostdlib+','-warnaserror+','-nullable:enable','-target:exe',...refs];
  for(const target of [out,standalone])await fs.writeFile(target.replace(/\.dll$/,'.runtimeconfig.json'),JSON.stringify({runtimeOptions:{tfm:'net10.0',framework:{name:'Microsoft.NETCore.App',version:'10.0.16'}}}));
  execFileSync(tool,[...flags,'-main:Fixture','-out:'+out,source,driver],{cwd:dir,timeout:120000,stdio:'pipe'});
  execFileSync(tool,[...flags,'-out:'+standalone,source],{cwd:dir,timeout:120000,stdio:'pipe'});
  assert.equal(execFileSync(tool,[standalone],{encoding:'utf8',timeout:10000}),'42\n');
  assert.equal(execFileSync(tool,[out],{encoding:'utf8',timeout:10000}),'fixture-ok\n');
});

test('actual Swift 6 typed preview matches exact CLI; generated export refused by source-only import, metadata unavailable',{skip:!genesis},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-swift-export-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const source=path.join(dir,'source.dur');await fs.writeFile(source,typedSource);
  const actual=await core.morphPreview(genesis,'typed:swift',typedSource);assert.equal(actual.ok,true,actual.stderr);
  assert.equal(actual.stdout,execFileSync(genesis,['typed','convert',source,'--to','swift'],{encoding:'utf8'}));
  assert.match(actual.stdout,/typed Swift export/);assert.match(actual.stdout,/public enum DurTrap/);assert.match(actual.stdout,/public func dur_fn_main\(\) throws -> Int64/);assert.match(actual.stdout,/Bool/);
  const refused=await core.morphPreview(genesis,'typed:swift','int main(){return unknown;}');assert.equal(refused.ok,false);assert.equal(refused.stdout,'');
  assert.equal(core.importChoice('source','swift').extension,'swift');assert.throws(()=>core.importChoice('metadata','swift'));
  const generatedRefusal=await core.importTyped(genesis,'source','swift',Buffer.from(actual.stdout));assert.equal(generatedRefusal.ok,false);assert.equal(generatedRefusal.stdout,'');
});
test('provisioned Swift 6.2.3 compiles actual preview and executes Int64/Bool wrappers and checked overflow',{skip:!genesis||!process.env.DUR_SWIFTC_PATH},async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-swift-native-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  const tool=path.resolve(process.env.DUR_SWIFTC_PATH);
  assert.match(execFileSync(tool,['--version'],{encoding:'utf8'}),/Swift version 6\.2\.3/);
  const actual=await core.morphPreview(genesis,'typed:swift','int add(int a,int b){return a+b;} bool flip(bool b){return !b;} int main(){return add(41,1);}');
  assert.equal(actual.ok,true,actual.stderr);
  const source=path.join(dir,'DurProgram.swift'),driver=path.join(dir,'Fixture.swift'),out=path.join(dir,'fixture'),standalone=path.join(dir,'durprogram');
  await fs.writeFile(source,actual.stdout);
  await fs.writeFile(driver,'@main struct Fixture { static func main() throws { guard try dur_fn_main()==42 else { fatalError("main") }; guard try dur_fn_flip(false) else { fatalError("bool") }; do { _ = try dur_fn_add(Int64.max,1); fatalError("overflow") } catch DurTrap.overflow {} ; print("fixture-ok") }}');
  const args=['-parse-as-library','-swift-version','6','-warnings-as-errors','-module-cache-path',path.join(dir,'cache')];
  execFileSync(tool,[...args,'-D','DUR_LIBRARY','-O',source,driver,'-o',out],{cwd:dir,timeout:120000,stdio:'pipe'});
  execFileSync(tool,[...args,'-O',source,'-o',standalone],{cwd:dir,timeout:120000,stdio:'pipe'});
  assert.equal(execFileSync(standalone,[],{encoding:'utf8',timeout:10000}),'42\n');
  assert.equal(execFileSync(out,[],{encoding:'utf8',timeout:10000}),'fixture-ok\n');
});
