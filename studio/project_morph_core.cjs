'use strict';
const fs=require('node:fs/promises'),path=require('node:path');
const {execFile}=require('node:child_process'),{createHash}=require('node:crypto');
const {runProjectInventory}=require('./core.cjs'),{identity,same,restoreTarget,validRestoreName}=require('./registry_core.cjs');
const sha=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s),digest=b=>createHash('sha256').update(b).digest('hex');
const limit=32*1024*1024,reportLimit=128*1024;
async function readFile(file,max){
  const st=await fs.lstat(file,{bigint:true});if(!st.isFile()||st.size>BigInt(max)||await fs.realpath(file)!==file)throw Error('file');
  const f=await fs.open(file,'r');try{const a=await f.stat({bigint:true});if(a.dev!==st.dev||a.ino!==st.ino||a.size!==st.size)throw Error('changed');
    const b=Buffer.alloc(Number(st.size)+1),{bytesRead}=await f.read(b,0,b.length,0);const z=await f.stat({bigint:true});if(bytesRead!==Number(st.size)||z.size!==st.size||z.mtimeNs!==st.mtimeNs||z.ctimeNs!==st.ctimeNs)throw Error('changed');return b.subarray(0,bytesRead);
  }finally{await f.close();}
}
function validateReport(raw,expected,target,pin){
  const r=JSON.parse(raw);if(Buffer.byteLength(raw)>reportLimit||JSON.stringify(r)+'\n'!==raw||Object.keys(r).join(',')!=='profile,project,version,target,manifest_format,manifest_sha256,lock_sha256,ir_sha256,locked,built_ir_verified,executed,proof,original_source_included,scope,source_span_scope,sources,units,ir_functions,outputs'||r.profile!=='genesis-typed-project-morph-v1'||r.target!==target||r.lock_sha256!==pin||r.locked!==true||r.built_ir_verified!==true||r.executed!==false||r.proof!==false||r.original_source_included!==false||r.scope!=='flat typed scalar declaration units; generated helpers separate; no dependencies'||r.source_span_scope!=='IR8 terminal spans in virtual source; generated helper attribution separate')throw Error('report');
  for(const key of ['project','version','manifest_format','manifest_sha256','ir_sha256','lock_sha256'])if(r[key]!==expected[key])throw Error('inventory');
  if(!Array.isArray(r.sources)||r.sources.length!==expected.sources.length||r.sources.some((e,i)=>e.file!==expected.sources[i].file||e.sha256!==expected.sources[i].sha256||!Number.isSafeInteger(e.virtual_start)||!Number.isSafeInteger(e.virtual_end)||e.virtual_end<e.virtual_start||e.virtual_start!==(i===0?0:r.sources[i-1].virtual_end+1)))throw Error('sources');
  if(!Array.isArray(r.units)||r.units.length<r.sources.length||r.units.length>r.sources.length+1||!Array.isArray(r.ir_functions)||r.ir_functions.length<1||r.ir_functions.length>128||!Array.isArray(r.outputs)||r.outputs.length!==r.units.length+(target==='rust'?6:target==='kotlin'?5:7))throw Error('units');
  const files=new Set(),mapped=[];let total=0;
  for(const e of r.outputs){if(!e||!/^[-a-zA-Z0-9_.]{1,128}$/.test(e.file)||['.','..','morph.json'].includes(e.file)||files.has(e.file)||!sha(e.sha256)||!Number.isSafeInteger(e.bytes)||e.bytes<0||(total+=e.bytes)>limit)throw Error('output');files.add(e.file);}
  const ext=target==='c'?'c':target==='rust'?'rs':target==='python'?'py':target==='javascript'?'mjs':target==='typescript'?'mts':target==='cpp'?'cpp':target==='kotlin'?'kt':'go';
  for(let i=0;i<r.units.length;i++){const u=r.units[i],source=r.sources[i]?.file??null,stem=source===null?'unit_generated':'unit_'+String(i).padStart(2,'0')+'_'+source.slice(0,-4).replace(/-/g,'_'),filename=stem+(target==='go'?'_durunit':'')+'.'+ext;
    if(u.source!==source||u.output!==filename||!files.delete(filename)||!Array.isArray(u.functions)||u.functions.some(f=>typeof f!=='string'||!/^[_A-Za-z][_A-Za-z0-9]{0,255}$/.test(f)))throw Error('mapping');mapped.push(...u.functions);}
  if(new Set(mapped).size!==mapped.length||mapped.length!==r.ir_functions.length||r.ir_functions.some(f=>!mapped.includes(f.function)||!Array.isArray(f.terminal_span)||f.terminal_span.length!==2||f.terminal_span.some(x=>!Number.isSafeInteger(x)||x<0)))throw Error('functions');
  const required=['README.md','source.durir','source.dur.lock','source.dur.project',...(target==='c'?['dur_project.h','dur_entry.c','Makefile']:target==='rust'?['main.rs','Cargo.toml']:target==='python'?['dur_runtime.py','dur_project_link.py','dur_entry.py']:target==='javascript'?['dur_runtime.mjs','dur_project_link.mjs','dur_entry.mjs']:target==='typescript'?['dur_runtime.mts','dur_project_link.mts','dur_entry.mts']:target==='cpp'?['dur_project.hpp','dur_entry.cpp','Makefile']:target==='kotlin'?['DurProgram.kt']:['dur_runtime.go','dur_entry.go','go.mod'])];
  if(files.size!==required.length||required.some(f=>!files.has(f)))throw Error('files');
  for(const [file,hash] of [['source.durir',r.ir_sha256],['source.dur.lock',pin],['source.dur.project',r.manifest_sha256]])if(r.outputs.find(e=>e.file===file)?.sha256!==hash)throw Error('provenance');return r;
}
async function convertProject(binary,root,parent,name,target,pin,current){
  const fail=()=>({ok:false,status:'error',report:null,stderr:'Экспорт не подтверждён. Проверь lock, собранный IR и новую папку (могла быть создана).',profile:'typed'});
  if(!sha(pin)||!['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(target)||!validRestoreName(name))return fail();
  try{const source=await identity(root,'root'),exe=path.resolve(binary);if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await current())return fail();
    const dest=await restoreTarget(source,parent,name);const before=await runProjectInventory(exe,root);if(!before.ok||before.report.lock_sha256!==pin||digest(await readFile(path.join(root,'project.durir'),limit))!==before.report.ir_sha256||!await current())return fail();
    const c=await new Promise(resolve=>execFile(exe,['typed','project','convert',root,'--to',target,'--lock-sha256',pin,'--into',dest],{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:reportLimit},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(c.error||c.stderr.length||!await current()||!await same(parent,'root'))return fail();
    const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(c.stdout),r=validateReport(raw,before.report,target,pin),out=await identity(dest,'root');
    const names=(await fs.readdir(dest)).sort();if(names.join(',')!==[...r.outputs.map(e=>e.file),'morph.json'].sort().join(','))return fail();
    for(const e of r.outputs){const b=await readFile(path.join(dest,e.file),e.bytes);if(b.length!==e.bytes||digest(b)!==e.sha256)return fail();}
    if(!(await readFile(path.join(dest,'morph.json'),reportLimit)).equals(c.stdout)||!await same(out,'root'))return fail();
    const after=await runProjectInventory(exe,root);if(!after.ok||JSON.stringify(after.report)!==JSON.stringify(before.report)||digest(await readFile(path.join(root,'project.durir'),limit))!==r.ir_sha256||!await current())return fail();
    return {ok:true,status:'exported',report:r,stderr:'',profile:'typed',destination:name};
  }catch{return fail();}
}
async function snapshotTarget(dir){
  if(!await same(dir,'root'))throw Error('directory');
  const entries=await fs.readdir(dir.file);if(entries.length<1||entries.length>24)throw Error('entries');
  const out=[];let total=0;
  for(const file of entries.sort()){
    if(!/^[-a-zA-Z0-9_.]{1,128}$/.test(file)||['.','..'].includes(file))throw Error('filename');
    const b=await readFile(path.join(dir.file,file),limit+reportLimit-total);total+=b.length;
    if(total>limit+reportLimit)throw Error('size');out.push({file,sha256:digest(b),bytes:b.length});
  }
  if(!await same(dir,'root'))throw Error('directory');return out;
}
function validateVerification(raw,expected,target,pin,observed){
  if(Buffer.byteLength(raw)>reportLimit*2)throw Error('size');const r=JSON.parse(raw);
  if(JSON.stringify(r)+'\n'!==raw||Object.keys(r).join(',')!=='profile,target,lock_sha256,morph_manifest_sha256,verified,exact_membership,executed,proof,wrote_files,scope,file_count,total_bytes,members,export'||r.profile!=='genesis-typed-project-morph-verified-v1'||r.target!==target||r.lock_sha256!==pin||!sha(r.morph_manifest_sha256)||r.verified!==true||r.exact_membership!==true||r.executed!==false||r.proof!==false||r.wrote_files!==false||r.scope!=='regenerated exact target bytes; not authentication or semantic equivalence proof'||!Array.isArray(r.members)||r.file_count!==r.members.length||r.file_count!==observed.length||!Number.isSafeInteger(r.total_bytes)||r.total_bytes<0||r.total_bytes>limit+reportLimit)throw Error('verification');
  const nested=JSON.stringify(r.export)+'\n',exp=validateReport(nested,expected,target,pin);
  const m={file:'morph.json',sha256:digest(Buffer.from(nested)),bytes:Buffer.byteLength(nested)};
  if(m.sha256!==r.morph_manifest_sha256||JSON.stringify(r.members)!==JSON.stringify([...exp.outputs,m])||r.total_bytes!==r.members.reduce((n,e)=>n+e.bytes,0)||JSON.stringify([...r.members].sort((a,b)=>a.file<b.file?-1:a.file>b.file?1:0))!==JSON.stringify(observed))throw Error('membership');
  return r;
}
async function verifyProjectMorph(binary,root,exported,target,pin,current){
  const fail=()=>({ok:false,status:'error',report:null,stderr:'Совпадение не подтверждено. Проверь pin и неизменённую папку экспорта без результатов сборки.',profile:'typed'});
  if(!sha(pin)||!['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(target))return fail();
  try{const source=await identity(root,'root'),exe=path.resolve(binary);if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await same(exported,'root')||source.file===exported.file||!await current())return fail();
    const before=await runProjectInventory(exe,root);if(!before.ok||before.report.lock_sha256!==pin||digest(await readFile(path.join(root,'project.durir'),limit))!==before.report.ir_sha256||!await current())return fail();
    const original=await snapshotTarget(exported);if(!await current())return fail();
    const c=await new Promise(resolve=>execFile(exe,['typed','project','verify-morph',root,'--to',target,'--lock-sha256',pin,'--target-dir',exported.file],{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:reportLimit*2},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(c.error||c.stderr.length||!await current()||!await same(source,'root'))return fail();
    const r=validateVerification(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(c.stdout),before.report,target,pin,original);
    if(JSON.stringify(await snapshotTarget(exported))!==JSON.stringify(original))return fail();
    const after=await runProjectInventory(exe,root);if(!after.ok||JSON.stringify(after.report)!==JSON.stringify(before.report)||digest(await readFile(path.join(root,'project.durir'),limit))!==r.export.ir_sha256||!await current())return fail();
    return {ok:true,status:'verified',report:r,stderr:'',profile:'typed',destination:path.basename(exported.file).slice(0,128)};
  }catch{return fail();}
}
module.exports={convertProject,validateReport,verifyProjectMorph,validateVerification,snapshotTarget};
