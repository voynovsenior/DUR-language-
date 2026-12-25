'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const sync=require('node:fs');
const {execFileSync}=require('node:child_process');
const core=require('../core.cjs');
const {createImportPanel}=require('../import_panel.js');
const bin=process.env.DUR_GENESIS_PATH;
const inputs=[['c','c','int main(void){return 42;}\n'],['rust','rs','fn main()->i64 { 42i64 }\n'],['python','py','def main() -> int:\n    return 42\n'],['go','go','package main\nfunc main() int64 { return 42; }\n']];
const dur='bool flip(bool b){return !b;} int main(){if(flip(false)){return 42;}else{return 0;}}\n';
const recovered='int main(){return 42;}\n';
async function temp(t){const d=await fs.mkdtemp(path.join(os.tmpdir(),'studio-import-test-'));t.after(()=>fs.rm(d,{recursive:true,force:true}));return await fs.realpath(d);}
test('strict import enums, byte limits and metadata required before subprocess',async()=>{
  for(const [m,l] of [['auto','c'],['source','C'],['metadata','rust --out x'],['source',null],['metadata','javascript'],['source','js'],['metadata','java'],['metadata','typescript'],['metadata','kotlin'],['metadata','csharp'],['metadata','swift'],['metadata','zig'],['metadata','cpp'],['metadata','wat'],['source','wasm'],['source','c++'],['source','cs'],['source','ts'],['source','kt']])assert.throws(()=>core.importChoice(m,l));
  for(const args of [['source','c',Buffer.alloc(65537)],['metadata','c',Buffer.from('x')],['source','c',Buffer.from('x'),Buffer.from('sidecar')],
    ['source','c',Buffer.from([255])],['source','c',Buffer.from([0])],['metadata','go',Buffer.alloc(2097153),Buffer.from('x')]])
    await assert.rejects(()=>core.importTyped('unused',...args));
});
test('native chooser snapshot bytes unchanged and regular extension/size/UTF-8 enforced',async t=>{
  const dir=await temp(t),file=path.join(dir,'sample.c');
  const bytes=Buffer.from('\uFEFFfirst\r\nnext\n');await fs.writeFile(file,bytes);
  assert.deepEqual(await core.readImportSnapshot(file,'c',65536),bytes);
  await assert.rejects(()=>core.readImportSnapshot(file,'rs',65536));
  await assert.rejects(()=>core.readImportSnapshot(file,'c',1));
  await fs.writeFile(file,Buffer.alloc(65537,97));await assert.rejects(()=>core.readImportSnapshot(file,'c',65536));
  await fs.writeFile(file,Buffer.from([0xff]));await assert.rejects(()=>core.readImportSnapshot(file,'c',65536));
  await fs.writeFile(file,'ok');
  if(process.platform!=='win32'){
    const link=path.join(dir,'link.c');await fs.symlink(file,link);await assert.rejects(()=>core.readImportSnapshot(link,'c',65536));
  }
  const folder=path.join(dir,'folder.c');await fs.mkdir(folder);await assert.rejects(()=>core.readImportSnapshot(folder,'c',65536));
});
test('fixed source/metadata subprocess argv, snapshots, failure no retry',{skip:process.platform==='win32'},async t=>{
  const dir=await temp(t),binary=path.join(dir,'fixture'),log=path.join(dir,'log');
  await fs.writeFile(binary,'#!/usr/bin/env node\n'+
    'const fs=require("node:fs"),a=process.argv.slice(2),src=fs.readFileSync(a[2],"utf8");'+
    'fs.appendFileSync('+JSON.stringify(log)+',JSON.stringify({a,src,ir:a.length===7?fs.readFileSync(a[6],"utf8"):null})+"\\n");'+
    'if(src==="REFUSE"){process.stdout.write("partial");process.stderr.write("private/path");process.exit(1);}'+
    'process.stdout.write('+JSON.stringify(recovered)+');\n',{mode:0o700});
  for(const [lang,ext,source] of inputs){
    assert.equal((await core.importTyped(binary,'source',lang,Buffer.from(source))).stdout,recovered);
    assert.equal((await core.importTyped(binary,'metadata',lang,Buffer.from(source),Buffer.from('IR8'))).stdout,recovered);
  }
  const refusal=await core.importTyped(binary,'source','c',Buffer.from('REFUSE'));
  assert.equal(refusal.ok,false);assert.equal(refusal.stdout,'');assert.ok(!refusal.stderr.includes('private/path'));
  const r=(await fs.readFile(log,'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(r.length,9);
  for(let i=0;i<4;i++){
    const [l,e,s]=inputs[i];const a=r[i*2],b=r[i*2+1];
    assert.deepEqual([a.a[0],a.a[1],path.basename(a.a[2]),...a.a.slice(3)],['typed','import-source','source.'+e,'--from',l]);
    assert.deepEqual([b.a[0],b.a[1],path.basename(b.a[2]),...b.a.slice(3,6),path.basename(b.a[6])],['typed','import','source.'+e,'--from',l,'--ir','source.durir']);
    assert.equal(a.src,s);assert.equal(b.src,s);assert.equal(b.ir,'IR8');
    await assert.rejects(()=>fs.stat(path.dirname(a.a[2])));await assert.rejects(()=>fs.stat(path.dirname(b.a[2])));
  }
});
test('preload permits only exact mode/language no paths or flags',()=>{
  let publicApi;const calls=[];
  vm.runInNewContext(sync.readFileSync(path.join(__dirname,'../preload.cjs'),'utf8'),{require:name=>{
    assert.equal(name,'electron');return {contextBridge:{exposeInMainWorld:(_name,api)=>{publicApi=api;}},ipcRenderer:{invoke:(...args)=>{calls.push(args);}}};
  }});
  publicApi.importTypedFiles('source','c');publicApi.importTypedFiles('metadata','go');publicApi.importTypedFiles('source','javascript');publicApi.importTypedFiles('source','java');publicApi.importTypedFiles('source','typescript');publicApi.importTypedFiles('source','kotlin');publicApi.importTypedFiles('source','csharp');publicApi.importTypedFiles('source','swift');publicApi.importTypedFiles('source','zig');publicApi.importTypedFiles('source','cpp');publicApi.importTypedFiles('source','wat');
  for(const args of [[],['source','c','/tmp/input.c'],['source','../c'],['auto','c'],['metadata',{}],['metadata','javascript'],['source','js'],['metadata','java'],['metadata','typescript'],['metadata','kotlin'],['metadata','csharp'],['metadata','swift'],['metadata','zig'],['metadata','cpp'],['metadata','wat'],['source','wasm'],['source','c++'],['source','cs'],['source','ts'],['source','kt']])assert.throws(()=>publicApi.importTypedFiles(...args));
  assert.deepEqual(calls,[['dur:importTypedFiles','source','c'],['dur:importTypedFiles','metadata','go'],['dur:importTypedFiles','source','javascript'],['dur:importTypedFiles','source','java'],['dur:importTypedFiles','source','typescript'],['dur:importTypedFiles','source','kotlin'],['dur:importTypedFiles','source','csharp'],['dur:importTypedFiles','source','swift'],['dur:importTypedFiles','source','zig'],['dur:importTypedFiles','source','cpp'],['dur:importTypedFiles','source','wat']]);
});
test('import panel read-only and stale or malformed result discarded',async()=>{
  const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
  const obj=Object.fromEntries(['panel','toggle','mode','language','start','status','output','hint'].map(n=>[n,make()]));
  obj.mode.value='source';obj.language.value='c';
  const calls=[];let resolve;
  const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return new Promise(r=>{resolve=r;});}}});
  const good={ok:true,status:'imported',mode:'source',language:'c',stdout:recovered,stderr:'',elapsed:0};
  panel.open();assert.equal(calls.length,0);let run=panel.run();assert.deepEqual(calls,[['source','c']]);assert.equal(obj.start.disabled,true);
  resolve(good);await run;assert.equal(obj.output.textContent,recovered);
  run=panel.run();panel.close();resolve(good);await run;assert.equal(obj.output.textContent,'');
  panel.open();run=panel.run();resolve({...good,mode:'metadata'});await run;assert.equal(obj.status.className,'error');assert.equal(obj.output.textContent,'');
  run=panel.run();resolve({...good,ok:false,status:'cancelled',stdout:'',stderr:''});await run;assert.match(obj.status.textContent,/отменён/);
});
test('real C/Rust source import and four exact metadata exports, mismatch refusal',{skip:!bin},async t=>{
  const dir=await temp(t),binary=path.resolve(bin),src=path.join(dir,'source.dur');await fs.writeFile(src,dur);
  const ir=execFileSync(binary,['typed','ir',src],{shell:false});
  for(const [lang,ext,text] of inputs){
    if(lang==='c'||lang==='rust'){
      const r=await core.importTyped(binary,'source',lang,Buffer.from(text));assert.equal(r.ok,true,r.stderr);
      const run=await core.executeTyped(binary,'run',r.stdout);assert.equal(run.value.int,'42');
    }
    const exported=execFileSync(binary,['typed','convert',src,'--to',lang],{shell:false});
    const result=await core.importTyped(binary,'metadata',lang,exported,ir);assert.equal(result.ok,true,result.stderr);
    assert.equal((await core.executeTyped(binary,'run',result.stdout)).value.int,'42');
    const reject=await core.importTyped(binary,'metadata',lang,Buffer.concat([exported,Buffer.from('\n')]),ir);
    assert.equal(reject.ok,false);assert.equal(reject.stdout,'');
  }
});
test('real Python/Go typed source import returns 42',{skip:!bin},async()=>{
  const binary=path.resolve(bin);
  for(const [lang,ext,text] of inputs.slice(2)){
    const r=await core.importTyped(binary,'source',lang,Buffer.from(text));assert.equal(r.ok,true,r.stderr);
    assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
  }
});

test('JS source-only profile explicitly disables metadata in real panel and never requests it',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','jsOption','start','status','output','hint'].map(n=>[n,make()]));
 obj.mode.value='source';obj.language.value='javascript';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'javascript',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/JSDoc/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.jsOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');
 await panel.run();assert.deepEqual(calls,[['source','javascript']]);
 obj.mode.value='source';obj.mode.onchange();assert.equal(obj.jsOption.disabled,false);assert.equal(obj.start.disabled,false);
});
test('real annotated JavaScript source imports via fixed profile; actual Node reference and recovered VM42; generated ESM, missing annotations, metadata refused',{skip:!bin},async t=>{
 const dir=await temp(t),binary=path.resolve(bin);
 const source='/** @param {bigint} a @returns {bigint} */\nfunction bits(a){ return a ^ 1n; }\n/** @returns {bigint} */\nfunction main(){ return bits(43n); }\n';
 const file=path.join(dir,'reference.mjs');await fs.writeFile(file,source+'console.log(String(main()));\n');assert.equal(execFileSync(process.execPath,[file],{encoding:'utf8'}),'42\n');
 const r=await core.importTyped(binary,'source','javascript',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);
 assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:javascript','int main(){return 42;}');
 for(const rejected of [generated.stdout,'function main(){return 42n;}','/** @returns {bigint} */ function main(){ return 42; }']){
   const bad=await core.importTyped(binary,'source','javascript',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
 }
 await assert.rejects(()=>core.importTyped(binary,'metadata','javascript',Buffer.from(source),Buffer.from('IR8')));
});

test('Java source-only mode explicitly disables metadata and never requests it',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','jsOption','javaOption','start','status','output','hint'].map(n=>[n,make()]));
 obj.mode.value='source';obj.language.value='java';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'java',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/long\/boolean/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.javaOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');
 await panel.run();assert.deepEqual(calls,[['source','java']]);
 obj.mode.value='source';obj.mode.onchange();assert.equal(obj.javaOption.disabled,false);
});
test('real scalar Java source-only recovery VM42; generated Java, nonprimitive/coercive source and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin);
 const source='public final class JavaScalar { public static long bits(long a){ return a ^ 1L; } public static long main(){ return bits(43L); } }\n';
 const r=await core.importTyped(binary,'source','java',Buffer.from(source),null,'JavaScalar.java');assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);
 assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:java','int main(){return 42;}');
 for(const rejected of [generated.stdout,'public final class JavaScalar { public static long main(){return 42;} }','public final class JavaScalar { public static Long main(){return 42L;} }']){
   const bad=await core.importTyped(binary,'source','java',Buffer.from(rejected),null,rejected===generated.stdout?'DurProgram.java':'JavaScalar.java');assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
 }
 const wrongName=await core.importTyped(binary,'source','java',Buffer.from(source),null,'WrongName.java');assert.equal(wrongName.ok,false);assert.equal(wrongName.stdout,'');
 for(const name of [null,'../JavaScalar.java','JavaScalar.JAVA','/JavaScalar.java','JavaScalar.java\0'])await assert.rejects(()=>core.importTyped(binary,'source','java',Buffer.from(source),null,name));
 await assert.rejects(()=>core.importTyped(binary,'metadata','java',Buffer.from(source),Buffer.from('IR8')));
});
test('provisioned javac JVM original primitive Java fixture42 and recovered VM42',{skip:!bin||!process.env.DUR_JAVA_PATH},async t=>{
 const dir=await temp(t),binary=path.resolve(bin),java=path.resolve(process.env.DUR_JAVA_PATH);
 const text='public final class JavaScalar { public static long bits(long a){ return a ^ 1L; } public static long main(){ return bits(43L); } }\n';
 const source=path.join(dir,'JavaScalar.java'),driver=path.join(dir,'Fixture.java');
 await fs.writeFile(source,text);await fs.writeFile(driver,'public final class Fixture { public static void main(String[] args){System.out.println(JavaScalar.main());}}');
 execFileSync(java,['-m','jdk.compiler/com.sun.tools.javac.Main','-Xlint:all','-Werror','-d',dir,source,driver],{timeout:120000});
 assert.equal(execFileSync(java,['-cp',dir,'Fixture'],{encoding:'utf8'}),'42\n');
 const recovered=await core.importTyped(binary,'source','java',Buffer.from(text),null,'JavaScalar.java');assert.equal(recovered.ok,true,recovered.stderr);
 assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});

test('TypeScript source-only mode explicitly disables metadata and never requests it',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','jsOption','javaOption','tsOption','start','status','output','hint'].map(n=>[n,make()]));
 obj.mode.value='source';obj.language.value='typescript';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'typescript',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/bigint\/boolean/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.tsOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');
 await panel.run();assert.deepEqual(calls,[['source','typescript']]);
 obj.mode.value='source';obj.mode.onchange();assert.equal(obj.tsOption.disabled,false);
});
test('real scalar TypeScript source-only recovery VM42; generated TS, coercive/untyped source and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin);
 const source='export function bits(a:bigint):bigint { return a ^ 1n; }\nexport function main():bigint { return bits(43n); }\n';
 const r=await core.importTyped(binary,'source','typescript',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);
 assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:typescript','int main(){return 42;}');
 for(const rejected of [generated.stdout,'function main(){return 42n;}','function main():bigint {return 42;}','function main():number {return 42;}']){
   const bad=await core.importTyped(binary,'source','typescript',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');
 }
 await assert.rejects(()=>core.importTyped(binary,'metadata','typescript',Buffer.from(source),Buffer.from('IR8')));
});
test('provisioned tsc5.9.3 strict TypeScript original primitive fixture42 and recovered VM42',{skip:!bin||!process.env.DUR_TSC_PATH},async t=>{
 const dir=await temp(t),binary=path.resolve(bin),tsc=path.resolve(process.env.DUR_TSC_PATH);
 const text='export function bits(a:bigint):bigint {return a ^ 1n;}\nexport function main():bigint {return bits(43n);}\n';
 const source=path.join(dir,'reference.mts'),driver=path.join(dir,'run.mjs');
 await fs.writeFile(source,text);await fs.writeFile(driver,'import {main} from "./reference.mjs";console.log(String(main()));');
 assert.equal(execFileSync(process.execPath,[tsc,'--version'],{encoding:'utf8'}).trim(),'Version 5.9.3');
 execFileSync(process.execPath,[tsc,'--strict','--target','ES2020','--module','NodeNext','--moduleResolution','NodeNext','--noEmitOnError',source],{timeout:30000});
 assert.equal(execFileSync(process.execPath,[driver],{encoding:'utf8'}),'42\n');
 const recovered=await core.importTyped(binary,'source','typescript',Buffer.from(text));assert.equal(recovered.ok,true,recovered.stderr);
 assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});

test('Kotlin source-only mode disables metadata, preserves other modes and never executes',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','kotlinOption','start','status','output','hint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='kotlin';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'kotlin',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/Long\/Boolean/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.kotlinOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');await panel.run();assert.deepEqual(calls,[['source','kotlin']]);obj.mode.value='source';obj.mode.onchange();assert.equal(obj.kotlinOption.disabled,false);
});
test('actual scalar Kotlin source recovery VM42; generated Kotlin, coercive source, import and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin),source='fun bits(a:Long):Long { return a xor 1L; }\nfun main():Long { return bits(43L); }\n';
 const r=await core.importTyped(binary,'source','kotlin',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:kotlin','int main(){return 42;}');for(const rejected of [generated.stdout,'fun main():Long {return 42;}','fun main() = 42L','package bad\nfun main():Long {return 42L;}','//comment\nfun main():Long {return 42L;}']){const bad=await core.importTyped(binary,'source','kotlin',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');}
 await assert.rejects(()=>core.importTyped(binary,'metadata','kotlin',Buffer.from(source),Buffer.from('IR8')));
});
test('provisioned Kotlin2.2.21 native fixture and recovered DUR VM both return42',{skip:!bin||!process.env.DUR_KOTLINC_PATH||!process.env.DUR_JAVA_PATH},async t=>{
 const dir=await temp(t),binary=path.resolve(bin),tool=path.resolve(process.env.DUR_KOTLINC_PATH),java=await fs.realpath(process.env.DUR_JAVA_PATH),env={...process.env,JAVA_HOME:path.dirname(path.dirname(java))};
 const text='fun bits(a:Long):Long { return a xor 1L; }\nfun main():Long { return bits(43L); }\n',source=path.join(dir,'Scalar.kt'),driver=path.join(dir,'Driver.kt'),jar=path.join(dir,'program.jar');await fs.writeFile(source,text);await fs.writeFile(driver,'fun main(args:Array<String>) { if(args.size!=0) throw IllegalArgumentException(); println(main()) }\n');
 const {spawnSync}=require('node:child_process'),v=spawnSync(tool,['-version'],{encoding:'utf8',env});assert.equal(v.status,0);assert.match(v.stdout+v.stderr,/kotlinc-jvm 2\.2\.21/);execFileSync(tool,['-Werror','-jvm-target','21','-include-runtime',source,driver,'-d',jar],{env,timeout:120000});assert.equal(execFileSync(java,['-cp',jar,'DriverKt'],{encoding:'utf8'}),'42\n');
 const recovered=await core.importTyped(binary,'source','kotlin',Buffer.from(text));assert.equal(recovered.ok,true,recovered.stderr);assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});

test('C# source-only mode disables metadata, preserves other modes and never executes',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','csharpOption','start','status','output','hint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='csharp';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'csharp',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/long\/bool/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.csharpOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');await panel.run();assert.deepEqual(calls,[['source','csharp']]);obj.mode.value='source';obj.mode.onchange();assert.equal(obj.csharpOption.disabled,false);
});
test('actual scalar C# source recovery VM42; generated C#, coercive source, import and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin),source='public static class ScalarProgram {\n public static long bits(long a) { return a ^ 1L; }\n public static long main() { return bits(43L); }\n}\n';
 const r=await core.importTyped(binary,'source','csharp',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:csharp','int main(){return 42;}');for(const rejected of [generated.stdout,'public static class ScalarProgram { public static long main(){return 42;} }','public static class ScalarProgram { public static long main()=>42L; }','namespace bad { public static class ScalarProgram { public static long main(){return 42L;} } }','//comment\npublic static class ScalarProgram { public static long main(){return 42L;} }']){const bad=await core.importTyped(binary,'source','csharp',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');}
 await assert.rejects(()=>core.importTyped(binary,'metadata','csharp',Buffer.from(source),Buffer.from('IR8')));
});

test('provisioned .NET10.0.405 native C# source fixture and recovered DUR VM both return42',{skip:!bin||!process.env.DUR_DOTNET_PATH},async t=>{
 const dir=await temp(t),binary=path.resolve(bin),tool=path.resolve(process.env.DUR_DOTNET_PATH),root=path.dirname(tool),csc=path.join(root,'sdk/10.0.405/Roslyn/bincore/csc.dll'),ref=path.join(root,'packs/Microsoft.NETCore.App.Ref/10.0.16/ref/net10.0');
 assert.equal(execFileSync(tool,['--version'],{encoding:'utf8'}).trim(),'10.0.405');
 const text=await fs.readFile(path.join(__dirname,'../fixtures/scalar-csharp.cs'),'utf8'),source=path.join(dir,'ScalarProgram.cs'),driver=path.join(dir,'Driver.cs'),out=path.join(dir,'Driver.dll');await fs.writeFile(source,text);await fs.writeFile(driver,'public static class Driver { public static void Main() { System.Console.WriteLine(ScalarProgram.main()); } }');
 const refs=(await fs.readdir(ref)).filter(x=>x.endsWith('.dll')).sort().map(x=>'-reference:'+path.join(ref,x));assert.ok(refs.length>10);
 await fs.writeFile(path.join(dir,'Driver.runtimeconfig.json'),JSON.stringify({runtimeOptions:{tfm:'net10.0',framework:{name:'Microsoft.NETCore.App',version:'10.0.16'}}}));
 execFileSync(tool,[csc,'-nologo','-noconfig','-nostdlib+','-warnaserror+','-nullable:enable','-target:exe',...refs,'-main:Driver','-out:'+out,source,driver],{cwd:dir,timeout:120000,stdio:'pipe'});assert.equal(execFileSync(tool,[out],{encoding:'utf8',timeout:10000}),'42\n');
 const recovered=await core.importTyped(binary,'source','csharp',Buffer.from(text));assert.equal(recovered.ok,true,recovered.stderr);assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});

test('Swift source-only mode disables metadata, preserves other modes and never executes',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','swiftOption','start','status','output','hint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='swift';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'swift',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/Int64\/Bool/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.swiftOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');await panel.run();assert.deepEqual(calls,[['source','swift']]);obj.mode.value='source';obj.mode.onchange();assert.equal(obj.swiftOption.disabled,false);
});
test('actual scalar Swift source recovery VM42; generated Swift, coercive source, import and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin),source='func bits(_ a: Int64) -> Int64 { return a ^ Int64(1); }\nfunc main() -> Int64 { return bits(Int64(43)); }\n';
 const r=await core.importTyped(binary,'source','swift',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:swift','int main(){return 42;}');for(const rejected of [generated.stdout,'func main() -> Int64 { return 42; }','func main() { return 42; }','import Foundation\nfunc main() -> Int64 { return 42; }','//comment\nfunc main() -> Int64 { return 42; }']){const bad=await core.importTyped(binary,'source','swift',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');}
 await assert.rejects(()=>core.importTyped(binary,'metadata','swift',Buffer.from(source),Buffer.from('IR8')));
});


test('provisioned Swift6.2.3 native source fixture and recovered DUR VM both return42',{skip:!bin||!process.env.DUR_SWIFTC_PATH},async t=>{
 const dir=await temp(t),binary=path.resolve(bin),tool=path.resolve(process.env.DUR_SWIFTC_PATH);
 assert.match(execFileSync(tool,['--version'],{encoding:'utf8'}),/Swift version 6\.2\.3/);
 const text=await fs.readFile(path.join(__dirname,'../fixtures/scalar-swift.swift'),'utf8'),source=path.join(dir,'Scalar.swift'),driver=path.join(dir,'Driver.swift'),out=path.join(dir,'driver');await fs.writeFile(source,text);await fs.writeFile(driver,'func reference() -> Int64 { return main() }\n@main struct Driver { static func main() { print(reference()) } }');
 execFileSync(tool,['-parse-as-library','-swift-version','6','-warnings-as-errors','-module-cache-path',path.join(dir,'cache'),source,driver,'-o',out],{cwd:dir,timeout:120000,stdio:'pipe'});assert.equal(execFileSync(out,[],{encoding:'utf8',timeout:10000}),'42\n');
 const recovered=await core.importTyped(binary,'source','swift',Buffer.from(text));assert.equal(recovered.ok,true,recovered.stderr);assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});

test('Zig source-only mode disables metadata, preserves other modes and never executes',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','zigOption','start','status','output','hint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='zig';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'zig',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/i64\/bool/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.zigOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');await panel.run();assert.deepEqual(calls,[['source','zig']]);obj.mode.value='source';obj.mode.onchange();assert.equal(obj.zigOption.disabled,false);
});
test('actual scalar Zig source recovery VM42; generated Zig, coercive source, import and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin),source='pub fn bits(a: i64) i64 { return a ^ @as(i64,1); }\npub fn main() i64 { return bits(@as(i64,43)); }\n';
 const r=await core.importTyped(binary,'source','zig',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:zig','int main(){return 42;}');for(const rejected of [generated.stdout,'pub fn main() i64 { return 42; }','pub fn add(a: i64) i64 { return a + @as(i64,1); } pub fn main() i64 { return add(@as(i64,41)); }','pub fn main() i64 { return @as(i64,40) +% @as(i64,2); }','//comment\npub fn main() i64 { return @as(i64,42); }']){const bad=await core.importTyped(binary,'source','zig',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');}
 await assert.rejects(()=>core.importTyped(binary,'metadata','zig',Buffer.from(source),Buffer.from('IR8')));
});



test('provisioned Zig0.14.1 native source fixture and recovered DUR VM both return42',{skip:!bin||!process.env.DUR_ZIG_PATH},async t=>{
 const dir=await temp(t),binary=path.resolve(bin),tool=path.resolve(process.env.DUR_ZIG_PATH);
 assert.equal(execFileSync(tool,['version'],{encoding:'utf8'}).trim(),'0.14.1');
 const text=await fs.readFile(path.join(__dirname,'../fixtures/scalar-zig.zig'),'utf8'),source=path.join(dir,'scalar.zig'),driver=path.join(dir,'check.zig');await fs.writeFile(source,text);await fs.writeFile(driver,'const std=@import("std"); const scalar=@import("scalar.zig"); test "reference" {try std.testing.expectEqual(@as(i64,42),scalar.main());}');
 execFileSync(tool,['test','check.zig','-O','ReleaseSafe','--cache-dir',path.join(dir,'cache'),'--global-cache-dir',process.env.DUR_ZIG_CACHE||path.join(dir,'global')],{cwd:dir,timeout:120000,stdio:'pipe'});
 const recovered=await core.importTyped(binary,'source','zig',Buffer.from(text));assert.equal(recovered.ok,true,recovered.stderr);assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});

test('C++17 source-only mode disables metadata, preserves other modes and never executes',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','cppOption','start','status','output','hint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='cpp';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'cpp',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/std::int64_t\/bool/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.cppOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');await panel.run();assert.deepEqual(calls,[['source','cpp']]);obj.mode.value='source';obj.mode.onchange();assert.equal(obj.cppOption.disabled,false);
});
test('actual scalar C++17 source recovery VM42; generated C++17, coercive source, import and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin),source='#include <cstdint>\nnamespace dur_source {\n std::int64_t bits(std::int64_t a) { return a ^ std::int64_t{1}; }\n std::int64_t main() { return bits(std::int64_t{43}); }\n}\n';
 const r=await core.importTyped(binary,'source','cpp',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:cpp','int main(){return 42;}');for(const rejected of [generated.stdout,'#include <cstdint>\nnamespace dur_source { std::int64_t main(){return 42;} }','#include <cstdint>\nnamespace dur_source { std::int64_t add(std::int64_t x){return x + std::int64_t{1};} std::int64_t main(){return add(std::int64_t{41});} }','namespace dur_source { std::int64_t main(){return std::int64_t{42};} }','//comment\n#include <cstdint>\nnamespace dur_source { std::int64_t main(){return std::int64_t{42};} }']){const bad=await core.importTyped(binary,'source','cpp',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');}
 await assert.rejects(()=>core.importTyped(binary,'metadata','cpp',Buffer.from(source),Buffer.from('IR8')));
});




test('native Linux C++17 source fixture and recovered DUR VM both return42',{skip:!bin||process.platform!=='linux'},async t=>{
 const {spawnSync}=require('node:child_process');if(spawnSync('c++',['--version']).status!==0){t.skip('C++ compiler not available');return;}
 const dir=await temp(t),binary=path.resolve(bin);
 const text=await fs.readFile(path.join(__dirname,'../fixtures/scalar-cpp.cpp'),'utf8'),source=path.join(dir,'scalar.cpp'),driver=path.join(dir,'check.cpp'),out=path.join(dir,'check');await fs.writeFile(source,text);await fs.writeFile(driver,'#include "scalar.cpp"\n#include <iostream>\nint main(){std::cout << dur_source::main() << "\\n";}');
 execFileSync('c++',['-std=c++17','-Wall','-Wextra','-Werror',driver,'-o',out],{cwd:dir,timeout:30000,stdio:'pipe'});assert.equal(execFileSync(out,[],{encoding:'utf8',timeout:10000}),'42\n');
 const recovered=await core.importTyped(binary,'source','cpp',Buffer.from(text));assert.equal(recovered.ok,true,recovered.stderr);assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});

test('WAT source-only mode disables metadata, preserves other modes and never executes',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}});
 const obj=Object.fromEntries(['panel','toggle','mode','language','watOption','start','status','output','hint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='wat';const calls=[];
 const panel=createImportPanel({...obj,api:{importTypedFiles:(...args)=>{calls.push(args);return {ok:true,status:'imported',mode:'source',language:'wat',stdout:recovered,stderr:'',elapsed:0};}}});
 panel.open();assert.equal(obj.start.disabled,false);assert.match(obj.hint.textContent,/функции i64/);await panel.run();assert.equal(obj.output.textContent,recovered);
 obj.mode.value='metadata';obj.mode.onchange();assert.equal(obj.watOption.disabled,true);assert.equal(obj.start.disabled,true);assert.equal(obj.output.textContent,'');assert.equal(obj.status.className,'error');await panel.run();assert.deepEqual(calls,[['source','wat']]);obj.mode.value='source';obj.mode.onchange();assert.equal(obj.watOption.disabled,false);
});
test('actual scalar WAT source recovery VM42; generated WAT, coercive source, import and metadata refused',{skip:!bin},async()=>{
 const binary=path.resolve(bin),source='(module\n  (func $bits (export "bits") (param $a i64) (result i64)\n    local.get $a i64.const 1 i64.xor)\n  (func $main (export "main") (result i64)\n    i64.const 43 call $bits))\n';
 const r=await core.importTyped(binary,'source','wat',Buffer.from(source));assert.equal(r.ok,true,r.stderr);assert.match(r.stdout,/int bits/);assert.equal((await core.executeTyped(binary,'run',r.stdout)).value.int,'42');
 const generated=await core.morphPreview(binary,'typed:wat','int main(){return 42;}');for(const rejected of [generated.stdout,'(module (func $main (export "main") (param $x i64) (result i64) local.get $x i64.const 1 i64.add))','(module (func $main (export "other") (result i64) i64.const 42))','(module (memory 1) (func $main (export "main") (result i64) i64.const 42))','(module (func $main (export "main") (result i64) i64.const 42 i64.const 1))']){const bad=await core.importTyped(binary,'source','wat',Buffer.from(rejected));assert.equal(bad.ok,false);assert.equal(bad.stdout,'');}
 await assert.rejects(()=>core.importTyped(binary,'metadata','wat',Buffer.from(source),Buffer.from('IR8')));
});





test('provisioned WABT1.0.39 native WAT source fixture and recovered DUR VM both return42',{skip:!bin||!process.env.DUR_WAT2WASM_PATH},async t=>{
 const dir=await temp(t),binary=path.resolve(bin),tool=path.resolve(process.env.DUR_WAT2WASM_PATH);
 assert.equal(require('node:crypto').createHash('sha256').update(await fs.readFile(tool)).digest('hex'),'03a9d82d25f372d735eb8c8a27373012d3e7a072a4258f3f5a3a4bd004e4a703');
 assert.equal(execFileSync(process.execPath,[tool,'--version'],{encoding:'utf8'}).trim(),'1.0.39');
 const text=await fs.readFile(path.join(__dirname,'../fixtures/scalar-wat.wat'),'utf8'),source=path.join(dir,'scalar.wat'),compiled=path.join(dir,'scalar.wasm');await fs.writeFile(source,text);
 execFileSync(process.execPath,[tool,source,'-o',compiled],{encoding:'utf8',timeout:30000});const mod=await WebAssembly.compile(await fs.readFile(compiled));assert.deepEqual(WebAssembly.Module.imports(mod),[]);assert.equal((await WebAssembly.instantiate(mod)).exports.main(),42n);
 const recovered=await core.importTyped(binary,'source','wat',Buffer.from(text));assert.equal(recovered.ok,true,recovered.stderr);assert.equal((await core.executeTyped(binary,'run',recovered.stdout)).value.int,'42');
});
