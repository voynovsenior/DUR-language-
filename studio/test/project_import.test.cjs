'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {parseManifest,snapshotSource,validateReport,importGoProject}=require('../project_import_core.cjs'),{identity}=require('../registry_core.cjs');const bin=process.env.DUR_GENESIS_PATH,hash=b=>createHash('sha256').update(b).digest('hex');
const main='package durproject\nfunc main() int64 { return value() }\n',lib='package durproject\nfunc value() int64 { return 42 }\n';
const manifest=`GOSOURCEPROJECT 1\nname demo\nversion 0.1.0\npackage durproject\nentry main.go ${hash(main)}\nmodule lib.go ${hash(lib)}\n`;
test('strict Go source project manifest framing, canonical unit order, no platform-specific filename',()=>{assert.equal(parseManifest(manifest).files.length,2);for(const bad of [manifest.replace('GOSOURCEPROJECT 1','GOSOURCEPROJECT 2'),manifest.replace('lib.go','lib_test.go'),manifest.replace('lib.go','main.go'),manifest.replace('package durproject','package main'),manifest.replace('0.1.0','00.1.0'),manifest.slice(0,-1),manifest+'module a.go '+hash(lib)+'\n'])assert.throws(()=>parseManifest(bad));});
test('actual pinned Go source-only multi-file import, independently verified DURPROJECT3 and no clobber',{skip:!bin},async()=>{
 const t=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-project-import-'))),src=path.join(t,'source'),dest=path.join(t,'dest');
 try{await fs.mkdir(src);await fs.mkdir(dest);for(const [f,b] of [['go.import',manifest],['main.go',main],['lib.go',lib]])await fs.writeFile(path.join(src,f),b);const root=await identity(src,'root'),parent=await identity(dest,'root'),pin=hash(manifest),expected=await snapshotSource(root,pin);const invoke=(name,p,active=true)=>importGoProject(bin,root,parent,name,p,async()=>active);
 assert.equal((await invoke('wrong','0'.repeat(64))).ok,false);assert.equal((await invoke('cancel',pin,false)).ok,false);await fs.writeFile(path.join(src,'extra.go'),'package durproject');assert.equal((await invoke('extra',pin)).ok,false);await fs.unlink(path.join(src,'extra.go'));const r=await invoke('recovered',pin);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.source_units.length,2);assert.equal(r.report.source_only,true);assert.equal(r.report.executed,false);assert.equal(r.report.proof,false);assert.throws(()=>validateReport(JSON.stringify({...r.report,executed:true})+'\n',expected,pin));const out=path.join(dest,'recovered');assert.deepEqual((await fs.readdir(out)).sort(),['dur.lock','dur.project','lib.dur','main.dur','project.durir']);assert.equal(JSON.parse(execFileSync(bin,['typed','project','run',out],{encoding:'utf8'})).value.int,'42');const original=await fs.readFile(path.join(out,'main.dur'));assert.equal((await invoke('recovered',pin)).ok,false);assert.deepEqual(await fs.readFile(path.join(out,'main.dur')),original);assert.deepEqual(await snapshotSource(root,pin),expected);assert.deepEqual(await fs.readdir(dest),['recovered']);
 }finally{await fs.rm(t,{recursive:true,force:true});}
});

const {createImportPanel}=require('../import_panel.js');
test('project importer explicit pin and destination, no auto execution, stale result invalidated on close',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}}),obj=Object.fromEntries(['panel','toggle','mode','language','start','status','output','hint','projectControls','projectPin','projectName','projectStart'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='go';let resolve,revoked=0;const calls=[];
 const panel=createImportPanel({...obj,api:{importGoProject:(...args)=>{calls.push(args);return new Promise(r=>{resolve=r;});},invalidateProjectImport:()=>{revoked++;}}});
 panel.open();assert.equal(obj.projectStart.disabled,true);assert.equal(calls.length,0);obj.projectPin.value='0'.repeat(64);obj.projectPin.oninput();assert.equal(obj.projectStart.disabled,true);obj.projectName.value='recovered';obj.projectName.oninput();assert.equal(obj.projectStart.disabled,false);assert.equal(calls.length,0);
 const run=obj.projectStart.onclick();assert.deepEqual(calls,[['0'.repeat(64),'recovered']]);assert.equal(obj.start.disabled,true);panel.close();resolve({ok:true,status:'imported',report:{profile:'genesis-typed-go-project-source-import-v1',source_manifest_sha256:'0'.repeat(64),executed:false,proof:false},summary:'validated',destination:'recovered'});await run;assert.equal(obj.output.textContent,'');assert.equal(obj.projectPin.value,'');assert.ok(revoked>=3);
});

const {importRustProject}=require('../project_import_core.cjs');
const rustEntry='include!("unit.rs");\npub fn main() -> i64 { return value(); }\n',rustUnit='pub fn value() -> i64 { return 42i64; }\n';
const rustManifest=`RUSTSOURCEPROJECT 1\nname demo\nversion 0.1.0\ncrate durproject\nentry lib.rs ${hash(rustEntry)}\nmodule unit.rs ${hash(rustUnit)}\n`;
test('strict Rust project manifest canonical library entry and no arbitrary paths or generated metadata',()=>{
 assert.equal(parseManifest(rustManifest,'rust').files.length,2);
 for(const bad of [rustManifest.replace('lib.rs','main.rs'),rustManifest.replace('unit.rs','../unit.rs'),rustManifest.replace('unit.rs','unit_2.rs'),rustManifest.replace('crate durproject','crate main'),rustManifest.replace('unit.rs','lib.rs'),rustManifest.slice(0,-1),rustManifest+'module a.rs '+hash(rustUnit)+'\n'])assert.throws(()=>parseManifest(bad,'rust'));assert.throws(()=>parseManifest(rustManifest,'go'));
});
test('actual pinned Rust source project import, native original and recovered DUR VM42, exact membership and no clobber',{skip:!bin},async()=>{
 const t=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-rust-project-import-'))),src=path.join(t,'source'),dest=path.join(t,'dest');
 try{await fs.mkdir(src);await fs.mkdir(dest);for(const [f,b] of [['rust.import',rustManifest],['lib.rs',rustEntry],['unit.rs',rustUnit]])await fs.writeFile(path.join(src,f),b);
 const root=await identity(src,'root'),parent=await identity(dest,'root'),pin=hash(rustManifest),expected=await snapshotSource(root,pin,'rust'),invoke=(name,p,active=true)=>importRustProject(bin,root,parent,name,p,async()=>active);
 assert.equal((await invoke('wrong','0'.repeat(64))).ok,false);assert.equal((await invoke('cancel',pin,false)).ok,false);await fs.writeFile(path.join(src,'Cargo.toml'),'[package]');assert.equal((await invoke('extra',pin)).ok,false);await fs.unlink(path.join(src,'Cargo.toml'));
 const r=await invoke('recovered',pin);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.crate,'durproject');assert.equal(r.report.source_language,'rust');assert.equal(r.report.executed,false);assert.equal(r.report.proof,false);assert.throws(()=>validateReport(JSON.stringify({...r.report,executed:true})+'\n',expected,pin,'rust'));
 const out=path.join(dest,'recovered');assert.deepEqual((await fs.readdir(out)).sort(),['dur.lock','dur.project','lib.dur','project.durir','unit.dur']);assert.equal(JSON.parse(execFileSync(bin,['typed','project','run',out],{encoding:'utf8'})).value.int,'42');const original=await fs.readFile(path.join(out,'lib.dur'));assert.equal((await invoke('recovered',pin)).ok,false);assert.deepEqual(await fs.readFile(path.join(out,'lib.dur')),original);
 assert.deepEqual(await snapshotSource(root,pin,'rust'),expected);assert.deepEqual(await fs.readdir(dest),['recovered']);
 }finally{await fs.rm(t,{recursive:true,force:true});}
});
test('provisioned Rust1.100.1 explicitly compiles original pinned library and harness without Cargo',{skip:!process.env.DUR_RUSTC_PATH},async()=>{
 const t=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-rust-native-project-'))),rustc=path.resolve(process.env.DUR_RUSTC_PATH);
 try{assert.match(execFileSync(rustc,['--version'],{encoding:'utf8'}),/^rustc 1\.100\.1 /);await fs.writeFile(path.join(t,'lib.rs'),rustEntry);await fs.writeFile(path.join(t,'unit.rs'),rustUnit);await fs.writeFile(path.join(t,'driver.rs'),'extern crate durproject; fn main(){println!("{}",durproject::main());}');
 const lib=path.join(t,'libdurproject.rlib'),exe=path.join(t,'driver');execFileSync(rustc,['--edition=2021','--crate-name','durproject','--crate-type=rlib','-D','warnings',path.join(t,'lib.rs'),'-o',lib],{cwd:t,timeout:30000});execFileSync(rustc,['--edition=2021','--extern','durproject='+lib,path.join(t,'driver.rs'),'-o',exe],{cwd:t,timeout:30000});assert.equal(execFileSync(exe,[],{encoding:'utf8'}),'42\n');
 }finally{await fs.rm(t,{recursive:true,force:true});}
});
test('project language selector invalidates old pin review and Rust import uses only explicit Rust API',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}}),obj=Object.fromEntries(['panel','toggle','mode','language','start','status','output','hint','projectControls','projectPin','projectName','projectStart','projectLang','projectHint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='go';obj.projectLang.value='go';let resolve;const calls=[];
 const panel=createImportPanel({...obj,api:{importGoProject:()=>{throw Error('wrong route');},importRustProject:(...args)=>{calls.push(args);return new Promise(r=>resolve=r);},invalidateProjectImport(){}}});
 panel.open();obj.projectLang.value='rust';obj.projectLang.onchange();assert.match(obj.projectHint.textContent,/rust.import/);assert.equal(obj.projectStart.disabled,true);obj.projectPin.value='a'.repeat(64);obj.projectPin.oninput();obj.projectName.value='recovered';obj.projectName.oninput();assert.equal(obj.projectStart.disabled,false);
 const pending=obj.projectStart.onclick();assert.deepEqual(calls,[['a'.repeat(64),'recovered']]);panel.close();resolve({ok:true,status:'imported',report:{profile:'genesis-typed-rust-project-source-import-v1',source_manifest_sha256:'a'.repeat(64),executed:false,proof:false},summary:'validated',destination:'recovered'});await pending;assert.equal(obj.output.textContent,'');assert.equal(obj.projectLang.value,'go');
});

const {importCProject}=require('../project_import_core.cjs');
const cHeader='#include <stdbool.h>\n#include <stdint.h>\nint64_t dp_entry(void);\nint64_t dp_value(void);\n',cEntry='#include "durproject.h"\nint64_t dp_entry(void) { return dp_value(); }\n',cUnit='#include "durproject.h"\nint64_t dp_value(void) { return INT64_C(42); }\n';
const cManifest=`CSOURCEPROJECT 1\nname demo\nversion 0.1.0\nlibrary durproject\nheader durproject.h ${hash(cHeader)}\nentry lib.c ${hash(cEntry)}\nmodule unit.c ${hash(cUnit)}\n`;
test('strict C11 project manifest canonical library entry and no arbitrary paths or generated metadata',()=>{
 assert.equal(parseManifest(cManifest,'c').files.length,2);assert.equal(parseManifest(cManifest,'c').sourceHeader.source_sha256,hash(cHeader));
 for(const bad of [cManifest.replace('durproject.h','other.h'),cManifest.replace('lib.c','main.c'),cManifest.replace('unit.c','../unit.c'),cManifest.replace('unit.c','unit_2.c'),cManifest.replace('library durproject','library main'),cManifest.replace('unit.c','lib.c'),cManifest.slice(0,-1),cManifest+'module a.c '+hash(cUnit)+'\n'])assert.throws(()=>parseManifest(bad,'c'));assert.throws(()=>parseManifest(cManifest,'go'));
});
test('actual pinned C11 source project import, native original and recovered DUR VM42, exact membership and no clobber',{skip:!bin},async()=>{
 const t=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-c-project-import-'))),src=path.join(t,'source'),dest=path.join(t,'dest');
 try{await fs.mkdir(src);await fs.mkdir(dest);for(const [f,b] of [['c.import',cManifest],['durproject.h',cHeader],['lib.c',cEntry],['unit.c',cUnit]])await fs.writeFile(path.join(src,f),b);
 const root=await identity(src,'root'),parent=await identity(dest,'root'),pin=hash(cManifest),expected=await snapshotSource(root,pin,'c'),invoke=(name,p,active=true)=>importCProject(bin,root,parent,name,p,async()=>active);
 assert.equal((await invoke('wrong','0'.repeat(64))).ok,false);assert.equal((await invoke('cancel',pin,false)).ok,false);await fs.writeFile(path.join(src,'Makefile'),'# extra');assert.equal((await invoke('extra',pin)).ok,false);await fs.unlink(path.join(src,'Makefile'));
 const r=await invoke('recovered',pin);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.library,'durproject');assert.equal(r.report.source_header_sha256,hash(cHeader));assert.equal(r.report.source_language,'c');assert.equal(r.report.executed,false);assert.equal(r.report.proof,false);assert.throws(()=>validateReport(JSON.stringify({...r.report,executed:true})+'\n',expected,pin,'c'));
 const out=path.join(dest,'recovered');assert.deepEqual((await fs.readdir(out)).sort(),['dur.lock','dur.project','lib.dur','project.durir','unit.dur']);assert.equal(JSON.parse(execFileSync(bin,['typed','project','run',out],{encoding:'utf8'})).value.int,'42');const original=await fs.readFile(path.join(out,'lib.dur'));assert.equal((await invoke('recovered',pin)).ok,false);assert.deepEqual(await fs.readFile(path.join(out,'lib.dur')),original);
 assert.deepEqual(await snapshotSource(root,pin,'c'),expected);assert.deepEqual(await fs.readdir(dest),['recovered']);
 }finally{await fs.rm(t,{recursive:true,force:true});}
});
test('provisioned C11 compiler executes original explicit library and driver',{skip:!process.env.DUR_CC_PATH},async()=>{
 const t=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-c-native-project-'))),cc=path.resolve(process.env.DUR_CC_PATH);
 try{for(const [f,b] of [['durproject.h',cHeader],['lib.c',cEntry],['unit.c',cUnit]]){if(f)await fs.writeFile(path.join(t,f),b||'');}
 await fs.writeFile(path.join(t,'driver.c'),'#include <stdio.h>\n#include <inttypes.h>\n#include "durproject.h"\nint main(void){printf("%" PRId64 "\\n",dp_entry());return 0;}\n');
 const exe=path.join(t,'driver');execFileSync(cc,['-std=c11','-Wall','-Wextra','-Werror','lib.c','unit.c','driver.c','-o',exe],{cwd:t,timeout:30000});assert.equal(execFileSync(exe,[],{encoding:'utf8'}),'42\n');
 }finally{await fs.rm(t,{recursive:true,force:true});}
});
test('project language selector invalidates old pin review and C11 import uses only explicit C11 API',async()=>{
 const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){}}),obj=Object.fromEntries(['panel','toggle','mode','language','start','status','output','hint','projectControls','projectPin','projectName','projectStart','projectLang','projectHint'].map(n=>[n,make()]));obj.mode.value='source';obj.language.value='go';obj.projectLang.value='go';let resolve;const calls=[];
 const panel=createImportPanel({...obj,api:{importGoProject:()=>{throw Error('wrong route');},importCProject:(...args)=>{calls.push(args);return new Promise(r=>resolve=r);},invalidateProjectImport(){}}});
 panel.open();obj.projectLang.value='c';obj.projectLang.onchange();assert.match(obj.projectHint.textContent,/c.import/);assert.equal(obj.projectStart.disabled,true);obj.projectPin.value='a'.repeat(64);obj.projectPin.oninput();obj.projectName.value='recovered';obj.projectName.oninput();assert.equal(obj.projectStart.disabled,false);
 const pending=obj.projectStart.onclick();assert.deepEqual(calls,[['a'.repeat(64),'recovered']]);panel.close();resolve({ok:true,status:'imported',report:{profile:'genesis-typed-c-project-source-import-v1',source_manifest_sha256:'a'.repeat(64),executed:false,proof:false},summary:'validated',destination:'recovered'});await pending;assert.equal(obj.output.textContent,'');assert.equal(obj.projectLang.value,'go');
});
