'use strict';
const fs=require('node:fs/promises'),path=require('node:path');
const {execFile}=require('node:child_process'),{createHash}=require('node:crypto');
const {validProjectPin,validatePackageRun,PACKAGE_LIMIT,runProjectInventory}=require('./core.cjs');
const sha=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
const range=(v,a,b)=>Number.isSafeInteger(v)&&v>=a&&v<=b;
async function identity(file,kind){
  if(typeof file!=='string'||!path.isAbsolute(file)||await fs.realpath(file)!==file)throw Error('path');
  const st=await fs.lstat(file,{bigint:true});
  if(kind==='root'?!st.isDirectory():!file.endsWith('.durpkg')||!st.isFile()||st.size>BigInt(PACKAGE_LIMIT))throw Error('type');
  return {file,dev:st.dev,ino:st.ino,...(kind==='root'?{}:{size:st.size,mtime:st.mtimeNs,ctime:st.ctimeNs})};
}
async function same(record,kind){
  try{const current=await identity(record.file,kind);return Object.keys(record).every(k=>record[k]===current[k]);}
  catch{return false;}
}
function validateRegistry(raw,mode,pin,budget){
  if(!['publish','verify','run-verified','restore','inventory-entry'].includes(mode)||!validProjectPin(pin,budget)||typeof raw!=='string'||Buffer.byteLength(raw)>16384)throw Error('report');
  if(mode==='run-verified')return validatePackageRun(raw,pin,budget);
  const r=JSON.parse(raw),keys=['profile','action','project','version','manifest_format','source_count','package_sha256','lock_sha256','ir_sha256','budget','max_fuel','max_call_depth','max_frame_stack','max_frame_locals','executed'];
  if(!r||Object.keys(r).join(',')!==keys.join(',')||JSON.stringify(r)+'\n'!==raw||r.profile!=='genesis-typed-package-v1'||
     r.action!==(mode==='publish'?'registry-published':mode==='restore'?'registry-restored':mode==='inventory-entry'?'self-consistent-local-object':'verified')||r.executed!==false||r.package_sha256!==pin||
     !sha(r.lock_sha256)||!sha(r.ir_sha256)||typeof r.project!=='string'||!/^[a-z][a-z0-9_-]{0,63}$/.test(r.project)||/^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(r.project)||
     typeof r.version!=='string'||r.version.length>32||!/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(r.version)||!r.version.split('.').every(x=>range(Number(x),0,0xffffffff))||
     ![2,3].includes(r.manifest_format)||!range(r.source_count,1,r.manifest_format===2?1:8)||
     r.budget!==Number(budget)||!range(r.max_fuel,1,r.budget)||!range(r.max_call_depth,1,32)||
     !range(r.max_frame_stack,1,4096)||!range(r.max_frame_locals,0,4096))throw Error('report');
  return r;
}
const INVENTORY_LIMIT=32768,MAX_REGISTRY_ENTRIES=32,MAX_REGISTRY_BYTES=4*1024*1024;
function validBudget(budget){return validProjectPin('0'.repeat(64),budget);}
function validateRegistryInventory(raw,budget){
  if(!validBudget(budget)||typeof raw!=='string'||Buffer.byteLength(raw)>INVENTORY_LIMIT)throw Error('inventory');
  const r=JSON.parse(raw);
  if(!r||Object.keys(r).join(',')!=='profile,scope,signature_verified,executed,entry_count,total_bytes,entries'||
     JSON.stringify(r)+'\n'!==raw||r.profile!=='genesis-typed-registry-inventory-v1'||
     r.scope!=='local self-consistency only; no trusted external pins'||r.signature_verified!==false||r.executed!==false||
     !range(r.entry_count,0,MAX_REGISTRY_ENTRIES)||!Array.isArray(r.entries)||r.entries.length!==r.entry_count||
     !range(r.total_bytes,r.entry_count,MAX_REGISTRY_BYTES)||(r.entry_count===0&&r.total_bytes!==0))throw Error('inventory');
  let previous='';
  for(const entry of r.entries){
    if(!entry||!sha(entry.package_sha256)||entry.package_sha256<=previous||
       (entry.manifest_format===3&&entry.source_count<2))throw Error('entry order');
    validateRegistry(JSON.stringify(entry)+'\n','inventory-entry',entry.package_sha256,budget);
    previous=entry.package_sha256;
  }
  return r;
}
async function registrySnapshot(root){
  if(!await same(root,'root'))throw Error('root');
  const entries=[];
  const dir=await fs.opendir(root.file);
  for await(const entry of dir){
    if(entries.length>=MAX_REGISTRY_ENTRIES||!entry.isFile()||!/^[a-f0-9]{64}\.durpkg$/.test(entry.name))throw Error('member');
    const record=await identity(path.join(root.file,entry.name),'package');
    entries.push({name:entry.name,record});
  }
  entries.sort((a,b)=>a.name<b.name?-1:a.name>b.name?1:0);
  const bytes=entries.reduce((n,x)=>n+Number(x.record.size),0);
  if(bytes>MAX_REGISTRY_BYTES||!await same(root,'root'))throw Error('limit');
  return {entries,bytes};
}
async function registryInventory(binary,root,budget,stillCurrent){
  const failed=()=>({ok:false,report:null,status:'error',message:'Локальный состав не подтверждён: проверь имена, целостность объектов и бюджет.'});
  if(!validBudget(budget)||typeof binary!=='string'||!binary||typeof stillCurrent!=='function')return failed();
  try{
    const exe=path.resolve(binary);
    if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await stillCurrent())return failed();
    const before=await registrySnapshot(root);
    if(!await stillCurrent())return failed();
    const r=await new Promise(resolve=>execFile(exe,['typed','registry','inventory',root.file,'--budget',budget],{
      cwd:path.dirname(exe),shell:false,windowsHide:true,timeout:10000,maxBuffer:INVENTORY_LIMIT,encoding:'buffer'
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(r.error||r.stderr.length||!await stillCurrent())return failed();
    const report=validateRegistryInventory(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(r.stdout),budget);
    const after=await registrySnapshot(root);
    if(!await stillCurrent()||before.bytes!==after.bytes||before.entries.length!==after.entries.length||
       report.total_bytes!==after.bytes||report.entry_count!==after.entries.length)return failed();
    for(let i=0;i<after.entries.length;i++){
      const a=before.entries[i],b=after.entries[i];
      if(a.name!==b.name||Object.keys(a.record).some(k=>a.record[k]!==b.record[k])||report.entries[i].package_sha256+'.durpkg'!==b.name)return failed();
    }
    return {ok:true,status:'self-consistent',report,message:''};
  }catch{return failed();}
}
function validRestoreName(name){return typeof name==='string'&&/^[a-z][a-z0-9_-]{0,63}$/.test(name)&&! /^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(name);}
async function restoreTarget(root,parent,name){
  if(!validRestoreName(name)||!await same(root,'root')||!await same(parent,'root'))throw Error('parent');
  const rel=path.relative(root.file,parent.file);
  if(rel===''||(!path.isAbsolute(rel)&&rel!=='..'&&!rel.startsWith('..'+path.sep)))throw Error('registry is not restore destination');
  const output=path.join(parent.file,name);
  try{await fs.lstat(output);throw Error('exists');}catch(e){if(e.code!=='ENOENT')throw e;}
  return output;
}
async function runRegistry(binary,mode,root,file,pin,budget,stillCurrent,dest=null){
  const failed=()=>({ok:false,report:null,status:'error',message:mode==='publish'?'Публикация не подтверждена. Проверь тот же SHA в реестре.':mode==='restore'?'Восстановление не подтверждено. Проверь выбранную новую папку (могла быть создана).':'Проверка отклонена: проверь SHA, бюджет и объект в реестре.'});
  if(!['publish','verify','run-verified','restore'].includes(mode)||!validProjectPin(pin,budget)||typeof binary!=='string'||!binary||typeof stillCurrent!=='function')return failed();
  try{
    const exe=path.resolve(binary);
    if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await same(root,'root')||
       (mode==='publish'&&!await same(file,'package'))||!await stillCurrent())return failed();
    const output=mode==='restore'?await restoreTarget(root,dest.parent,dest.name):null;
    if(!await stillCurrent())return failed();
    const args=['typed','registry',mode,root.file,...(mode==='publish'?[file.file]:[]),'--sha256',pin,'--budget',budget,...(output?['--into',output]:[])];
    const r=await new Promise(resolve=>execFile(exe,args,{cwd:path.dirname(exe),shell:false,windowsHide:true,timeout:10000,maxBuffer:16384,encoding:'buffer'},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(!await stillCurrent()||!await same(root,'root')||(mode==='publish'&&!await same(file,'package'))||r.error||r.stderr.length)return failed();
    const report=validateRegistry(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(r.stdout),mode,pin,budget);
    if(output){
      if(!await same(dest.parent,'root'))return failed();
      const outIdentity=await identity(output,'root');
      const inventory=await runProjectInventory(exe,output);
      if(!inventory.ok||!await same(outIdentity,'root')||!await stillCurrent()||!await same(dest.parent,'root')||!await same(root,'root'))return failed();
      const inv=inventory.report;
      if(inv.project!==report.project||inv.version!==report.version||inv.manifest_format!==report.manifest_format||
         inv.sources.length!==report.source_count||inv.lock_sha256!==report.lock_sha256||inv.ir_sha256!==report.ir_sha256)return failed();
      const files=['dur.project','dur.lock','project.durir',...inv.sources.map(v=>v.file)].sort();
      if(JSON.stringify((await fs.readdir(output)).sort())!==JSON.stringify(files))return failed();
      for(const f of files){const item=path.join(output,f);if(!(await fs.lstat(item)).isFile()||await fs.realpath(item)!==item)return failed();}
      for(const [name,sha] of [['dur.lock',report.lock_sha256],['project.durir',report.ir_sha256]]){
        const item=path.join(output,name),st=await fs.lstat(item);
        if(st.size>PACKAGE_LIMIT||createHash('sha256').update(await fs.readFile(item)).digest('hex')!==sha)return failed();
      }
      return {ok:true,status:report.action,report,restoredFiles:files,restoredName:dest.name,message:''};
    }
    return {ok:true,status:mode==='run-verified'?report.outcome:report.action,report,message:''};
  }catch{return failed();}
}
module.exports={identity,same,validateRegistry,runRegistry,validRestoreName,restoreTarget,validBudget,validateRegistryInventory,registryInventory};
