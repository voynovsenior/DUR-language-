'use strict';
const fs=require('node:fs/promises'),path=require('node:path');
const {execFile}=require('node:child_process');
const {validProjectPin,validatePackageRun,PACKAGE_LIMIT}=require('./core.cjs');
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
  if(!['publish','verify','run-verified'].includes(mode)||!validProjectPin(pin,budget)||typeof raw!=='string'||Buffer.byteLength(raw)>16384)throw Error('report');
  if(mode==='run-verified')return validatePackageRun(raw,pin,budget);
  const r=JSON.parse(raw),keys=['profile','action','project','version','manifest_format','source_count','package_sha256','lock_sha256','ir_sha256','budget','max_fuel','max_call_depth','max_frame_stack','max_frame_locals','executed'];
  if(!r||Object.keys(r).join(',')!==keys.join(',')||JSON.stringify(r)+'\n'!==raw||r.profile!=='genesis-typed-package-v1'||
     r.action!==(mode==='publish'?'registry-published':'verified')||r.executed!==false||r.package_sha256!==pin||
     !sha(r.lock_sha256)||!sha(r.ir_sha256)||typeof r.project!=='string'||!/^[a-z][a-z0-9_-]{0,63}$/.test(r.project)||/^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(r.project)||
     typeof r.version!=='string'||r.version.length>32||!/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(r.version)||!r.version.split('.').every(x=>range(Number(x),0,0xffffffff))||
     ![2,3].includes(r.manifest_format)||!range(r.source_count,1,r.manifest_format===2?1:8)||
     r.budget!==Number(budget)||!range(r.max_fuel,1,r.budget)||!range(r.max_call_depth,1,32)||
     !range(r.max_frame_stack,1,4096)||!range(r.max_frame_locals,0,4096))throw Error('report');
  return r;
}
async function runRegistry(binary,mode,root,file,pin,budget,stillCurrent){
  const failed=()=>({ok:false,report:null,status:'error',message:mode==='publish'?'Публикация не подтверждена. Проверь тот же SHA в реестре.':'Проверка отклонена: проверь SHA, бюджет и объект в реестре.'});
  if(!['publish','verify','run-verified'].includes(mode)||!validProjectPin(pin,budget)||typeof binary!=='string'||!binary||typeof stillCurrent!=='function')return failed();
  try{
    const exe=path.resolve(binary);
    if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await same(root,'root')||
       (mode==='publish'&&!await same(file,'package'))||!await stillCurrent())return failed();
    const args=['typed','registry',mode,root.file,...(mode==='publish'?[file.file]:[]),'--sha256',pin,'--budget',budget];
    const r=await new Promise(resolve=>execFile(exe,args,{cwd:path.dirname(exe),shell:false,windowsHide:true,timeout:10000,maxBuffer:16384,encoding:'buffer'},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(!await stillCurrent()||!await same(root,'root')||(mode==='publish'&&!await same(file,'package'))||r.error||r.stderr.length)return failed();
    const report=validateRegistry(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(r.stdout),mode,pin,budget);
    return {ok:true,status:mode==='run-verified'?report.outcome:report.action,report,message:''};
  }catch{return failed();}
}
module.exports={identity,same,validateRegistry,runRegistry};
