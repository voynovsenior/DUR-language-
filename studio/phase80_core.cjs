'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {execFile}=require('node:child_process'),{createHash}=require('node:crypto');
const {validateVectors,isPin}=require('./trinity_core.cjs');
const {validProjectPin,PACKAGE_LIMIT}=require('./core.cjs');
const sha=x=>createHash('sha256').update(x).digest('hex');
const failure=()=>({ok:false,message:'Не удалось подтвердить результат. Проверь выбранные файлы и независимые SHA-256.'});
const kinds={project:'directory',exported:'directory',vectors:'file',interpreter:'file',compiler:'file',package:'file',metadata:'file',registry:'directory'};
async function select(kind,file){
 if(!Object.hasOwn(kinds,kind)||typeof file!=='string'||!path.isAbsolute(file))throw Error('selection');
 const real=await fs.realpath(file),s=await fs.lstat(real);
 if(kinds[kind]==='directory'?!s.isDirectory():!s.isFile())throw Error('type');
 const limits={vectors:65536,metadata:16384,package:PACKAGE_LIMIT,interpreter:256*1024*1024,compiler:256*1024*1024};
 if(limits[kind]&&(s.size<1||s.size>limits[kind]))throw Error('size');
 if(kind==='package'&&!real.endsWith('.durpkg'))throw Error('package');
 if(kind==='vectors')validateVectors(await fs.readFile(real));
 return {kind,file:real,dev:s.dev,ino:s.ino,size:s.size,mtime:s.mtimeMs,ctime:s.ctimeMs};
}
async function same(record){
 const current=await select(record.kind,record.file);
 return Object.keys(record).every(k=>current[k]===record[k]);
}
async function invoke(binary,args,cwd){
 return new Promise(resolve=>execFile(binary,args,{cwd,timeout:60000,maxBuffer:131072,encoding:'utf8',shell:false,windowsHide:true},(error,stdout,stderr)=>resolve({error,stdout,stderr,code:error?.code||0})));
}
function parse(raw){
 if(Buffer.byteLength(raw)>131072)throw Error('receipt');
 const r=JSON.parse(raw);
 if(!r||JSON.stringify(r)+'\n'!==raw)throw Error('receipt');
 return r;
}
function validatePython(raw,code,lock,interpreter,vectors){
 const r=parse(raw), rows=new TextDecoder().decode(vectors).slice(13,-1).split('\n').map(s=>s.split(' '));
 if(r.profile!=='genesis-trinity-python-project-v1'||r.target!=='python'||r.proof!==false||r.compiled_artifact!==false||r.interpreter_snapshot!==false||code!==({MATCHED_TESTS:0,FAILED:1,UNSUPPORTED:2})[r.status])throw Error('profile');
 if(r.lock_sha256!==null&&r.lock_sha256!==lock||r.interpreter_sha256!==null&&r.interpreter_sha256!==interpreter||r.vectors_sha256!==null&&r.vectors_sha256!==sha(vectors))throw Error('pins');
 if(r.status==='UNSUPPORTED'){if(typeof r.reason!=='string'||r.reason.length>128||r.matched!==0||r.observations?.length!==0)throw Error('unsupported');return r;}
 if(r.reason!==null||r.lock_sha256!==lock||r.interpreter_sha256!==interpreter||r.vectors_sha256!==sha(vectors)||r.interpreter_invoked!==true||r.interpreter_pin_rechecked!==true||r.vector_count!==rows.length||r.observations?.length!==rows.length||!['ir_sha256','morph_manifest_sha256','python_source_bundle_sha256','driver_sha256'].every(k=>isPin(r[k])))throw Error('complete');
 const validObs=v=>Array.isArray(v)&&v.length===2&&((v[0]==='i64'&&typeof v[1]==='string'&&/^-?(0|[1-9][0-9]{0,18})$/.test(v[1]))||(v[0]==='bool'&&typeof v[1]==='boolean')||(['trap','error'].includes(v[0])&&typeof v[1]==='string'&&/^[a-z_]{1,64}$/.test(v[1])));
 let matches=0;
 for(const [i,row] of r.observations.entries()){
  const args=rows[i].slice(1).map(a=>a==='true'||a==='false'?['bool',a==='true']:['i64',a]);
  if(row.index!==i||row.function!==rows[i][0]||JSON.stringify(row.args)!==JSON.stringify(args)||!validObs(row.vm)||!validObs(row.interpreted))throw Error('row');
  const matched=JSON.stringify(row.vm)===JSON.stringify(row.interpreted)||row.vm[0]==='trap'&&['overflow','division_by_zero','invalid_shift'].includes(row.vm[1])&&row.interpreted[0]==='trap'&&row.interpreted[1]==='arithmetic_trap';
  if(row.matched!==matched)throw Error('row outcome');if(matched)matches++;
 }
 if(matches!==r.matched||(r.status==='MATCHED_TESTS')!==(matches===rows.length))throw Error('count');
 return r;
}
const CPP_SCOPE='finite selected tests on regenerated exact project modules; same-host Linux ELF compiler and artifact, host dependencies trusted; no OS sandbox or proof';
const CPP_TRAPS='arithmetic trap exit1 stderr with exact overflow, division_by_zero or invalid_shift category';
const CPP_FIELDS='profile,target,host,scope,proof,native_trap_contract,status,lock_sha256,ir_sha256,morph_manifest_sha256,vectors_sha256,compiler_sha256,native_artifact_sha256,compiler_snapshot,compiler_invoked,compiler_pin_rechecked,native_executed,vector_count,matched,observations,reason';
const CPP_TRAP_NAMES=['overflow','division_by_zero','invalid_shift'];
const CPP_ERRORS=['invalid_native_i64','invalid_native_result_framing','invalid_native_result_schema','unexpected_native_exit_or_stderr'];
function validateCpp(raw,code,lock,compiler,vectors){
 validateVectors(vectors);
 const r=parse(raw),rows=new TextDecoder().decode(vectors).slice(13,-1).split('\n').map(s=>s.split(' '));
 if(Object.keys(r).join(',')!==CPP_FIELDS||r.profile!=='genesis-trinity-native-project-v1'||r.target!=='cpp'||!['x86_64-linux','aarch64-linux'].includes(r.host)||r.scope!==CPP_SCOPE||r.native_trap_contract!==CPP_TRAPS||r.proof!==false||r.compiler_snapshot!==false||code!==({MATCHED_TESTS:0,FAILED:1,UNSUPPORTED:2})[r.status])throw Error('profile');
 const pins={lock_sha256:lock,compiler_sha256:compiler,vectors_sha256:sha(vectors)};
 for(const [k,v] of Object.entries(pins))if(r[k]!==null&&r[k]!==v)throw Error('pins');
 for(const k of ['ir_sha256','morph_manifest_sha256','native_artifact_sha256'])if(r[k]!==null&&!isPin(r[k]))throw Error('hash');
 if(!['compiler_invoked','compiler_pin_rechecked','native_executed'].every(k=>typeof r[k]==='boolean')||(r.native_executed&&(!r.compiler_invoked||!r.compiler_pin_rechecked||!isPin(r.native_artifact_sha256))))throw Error('execution flags');
 if(!Number.isSafeInteger(r.vector_count)||![0,rows.length].includes(r.vector_count)||!Number.isSafeInteger(r.matched)||!Array.isArray(r.observations)||r.observations.length>r.vector_count||r.matched<0||r.matched>r.observations.length)throw Error('count');
 const i64=x=>typeof x==='string'&&/^(0|-?[1-9][0-9]{0,18})$/.test(x)&&BigInt(x)>=-(1n<<63n)&&BigInt(x)<(1n<<63n);
 const obs=(v,native)=>Array.isArray(v)&&v.length===2&&((v[0]==='i64'&&i64(v[1]))||(v[0]==='bool'&&typeof v[1]==='boolean')||(v[0]==='trap'&&CPP_TRAP_NAMES.includes(v[1]))||(native&&v[0]==='error'&&CPP_ERRORS.includes(v[1])));
 let matches=0;
 for(const [i,row] of r.observations.entries()){
  const args=rows[i].slice(1).map(a=>a==='true'||a==='false'?['bool',a==='true']:['i64',a]);
  if(Object.keys(row).join(',')!=='index,function,args,vm,native,matched'||row.index!==i||row.function!==rows[i][0]||JSON.stringify(row.args)!==JSON.stringify(args)||!obs(row.vm,false)||!obs(row.native,true))throw Error('row');
  const matched=JSON.stringify(row.vm)===JSON.stringify(row.native);if(row.matched!==matched)throw Error('match');if(matched)matches++;
 }
 if(matches!==r.matched)throw Error('matched');
 if(r.status==='UNSUPPORTED'){if(typeof r.reason!=='string'||r.reason.length<1||r.reason.length>128||!/^[a-zA-Z0-9 ._-]+$/.test(r.reason))throw Error('unsupported');return r;}
 if(r.reason!==null||!r.compiler_invoked||!r.compiler_pin_rechecked||!r.native_executed||r.observations.length!==rows.length||r.vector_count!==rows.length||Object.entries(pins).some(([k,v])=>r[k]!==v)||!['ir_sha256','morph_manifest_sha256','native_artifact_sha256'].every(k=>isPin(r[k]))||(r.status==='MATCHED_TESTS')!==(matches===rows.length))throw Error('result');
 return r;
}
function validateMetadata(raw,pin,metadataPin){
 const r=parse(raw);
 if(r.profile!=='genesis-typed-pinned-package-metadata-v1'||r.package_sha256!==pin||r.metadata_sha256!==metadataPin||r.canonical_metadata_verified!==true||!['package_native_dependencies','linked','signature_verified','executed','wrote_files'].every(k=>r[k]===false)||!Number.isSafeInteger(r.package_bytes)||r.package_bytes<1||r.package_bytes>PACKAGE_LIMIT||!Number.isSafeInteger(r.source_count)||r.source_count<1||r.source_count>8||! /^[a-z][a-z0-9_-]{0,63}$/.test(r.project)||! /^\d+\.\d+\.\d+$/.test(r.version))throw Error('metadata');
 return r;
}
async function act(binary,mode,picks,pin,second,budget,current){
 const registryMode=mode==='registry-metadata'||mode==='registry-verify-metadata',readMetadata=mode==='metadata'||mode==='registry-metadata';
 const nativeMode=mode==='python'||mode==='cpp-trinity';
 const required=mode==='cpp-trinity'?['project','exported','vectors','compiler']:mode==='python'?['project','exported','vectors','interpreter']:mode==='metadata'?['package']:mode==='verify-metadata'?['package','metadata']:mode==='registry-metadata'?['registry']:mode==='registry-verify-metadata'?['registry','metadata']:null;
 if(!required||!isPin(pin)||(!readMetadata&&!isPin(second))||(!nativeMode&&!validProjectPin(pin,budget))||nativeMode&&(process.platform!=='linux'||!['x64','arm64'].includes(process.arch)))return failure();
 let temp;
 try{
  for(const k of required)if(!picks[k]||picks[k].kind!==k||!await same(picks[k]))return failure();
  temp=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio80-')));
  const f=k=>picks[k].file;
  let args,vectors;
  if(nativeMode){
   vectors=await fs.readFile(f('vectors'));validateVectors(vectors);
   const v=path.join(temp,'vectors.txt');await fs.writeFile(v,vectors,{flag:'wx',mode:0o600});
   args=['typed','project','trinity',f('project'),'--to',mode==='python'?'python':'cpp','--lock-sha256',pin,'--target-dir',f('exported'),'--vectors',v,mode==='python'?'--interpreter':'--compiler',f(mode==='python'?'interpreter':'compiler'),mode==='python'?'--interpreter-sha256':'--compiler-sha256',second];
  }else if(readMetadata)args=['typed',registryMode?'registry':'package','metadata',f(registryMode?'registry':'package'),'--sha256',pin,'--budget',budget];
  else args=['typed',registryMode?'registry':'package','verify-metadata',f(registryMode?'registry':'package'),'--sha256',pin,'--metadata',f('metadata'),'--metadata-sha256',second,'--budget',budget];
  if(!current())return failure();
  const r=await invoke(binary,args,temp);if(!current()||r.stderr||r.error&&(r.error.killed||r.error.signal||![1,2].includes(r.code)))return failure();
  for(const k of required)if(!await same(picks[k]))return failure();
  if(mode==='python')return {ok:true,report:validatePython(r.stdout,r.code,pin,second,vectors)};
  if(mode==='cpp-trinity')return {ok:true,report:validateCpp(r.stdout,r.code,pin,second,vectors)};
  if(r.code)return failure();
  if(!readMetadata)return {ok:true,report:validateMetadata(r.stdout,pin,second)};
  if(!r.stdout.startsWith('DURPKGMETA 1\npackage '+pin+' ')||!r.stdout.endsWith('\n')||Buffer.byteLength(r.stdout)>16384||!/^[\x20-\x7e\n]+$/.test(r.stdout))return failure();
  return {ok:true,report:r.stdout};
 }catch{return failure();}finally{if(temp)await fs.rm(temp,{recursive:true,force:true});}
}
module.exports={select,act,validatePython,validateCpp,validateMetadata,kinds};
