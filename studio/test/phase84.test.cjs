'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {importTypeScriptProject,parseManifest}=require('../project_import_core.cjs'),{identity}=require('../registry_core.cjs');
const sha=x=>createHash('sha256').update(x).digest('hex');
const bin=process.env.DUR_PHASE84_TS_CLI||process.env.DUR_GENESIS_PATH;
test('TypeScript multi-file independent source manifest and exact non-executing locked import',{skip:!bin},async t=>{
 const d=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-phase84-')));t.after(()=>fs.rm(d,{recursive:true,force:true}));
 const src=path.join(d,'src'),out=path.join(d,'out');await fs.mkdir(src);await fs.mkdir(out);
 const main="import { answer } from './durunitmath.mjs';\nexport function main(): bigint { return answer(); }\n",lib="export function answer(): bigint { return 40n + 2n; }\n",manifest='TYPESCRIPTSOURCEPROJECT 1\nname tsproject\nversion 1.0.0\nmodules independent\nentry durmain.mts '+sha(main)+'\nmodule durunitmath.mts '+sha(lib)+'\n';
 for(const [n,s] of [['durmain.mts',main],['durunitmath.mts',lib],['typescript.import',manifest]])await fs.writeFile(path.join(src,n),s);
 const pin=sha(manifest),root=await identity(src,'root'),parent=await identity(out,'root');
 assert.equal(parseManifest(manifest,'typescript').files.length,2);
 assert.throws(()=>parseManifest(manifest.replace('durmain.mts','wrong.mts'),'typescript'));
 const r=await importTypeScriptProject(bin,root,parent,'converted',pin,()=>true);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.executed,false);assert.equal(r.report.proof,false);assert.equal(r.report.source_units.length,2);
 const vm=JSON.parse(execFileSync(bin,['typed','run',path.join(out,'converted','project.durir')],{encoding:'utf8'}));assert.equal(vm.value.int,'42');
 assert.equal((await importTypeScriptProject(bin,root,parent,'converted',pin,()=>true)).ok,false);
 assert.equal((await importTypeScriptProject(bin,root,parent,'wrong','0'.repeat(64),()=>true)).ok,false);
 assert.equal((await importTypeScriptProject(bin,root,parent,'cancel',pin,()=>false)).ok,false);
 assert.deepEqual(await fs.readdir(out),['converted']);assert.equal(await fs.readFile(path.join(src,'durmain.mts'),'utf8'),main);
 const tsc=process.env.DUR_TSC_PATH;if(tsc){const build=path.join(d,'compiled');execFileSync(process.execPath,[tsc,'--strict','--noEmitOnError','--target','ES2022','--module','NodeNext','--outDir',build,path.join(src,'durmain.mts'),path.join(src,'durunitmath.mts')],{encoding:'utf8',timeout:60000});
 const n=execFileSync(process.execPath,['--input-type=module','-e',"import { main } from './durmain.mjs'; console.log(String(main()));"],{cwd:build,encoding:'utf8'});assert.equal(n,'42\n');}
});
