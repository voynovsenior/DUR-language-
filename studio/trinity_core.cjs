'use strict';
const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {execFile}=require('node:child_process'),{createHash}=require('node:crypto');
const {validateText}=require('./core.cjs');
const PROFILE='genesis-trinity-native-js-v1', SCOPE='finite selected tests only; not mathematical equivalence or OS isolation';
const sha=x=>createHash('sha256').update(x).digest('hex');
const isPin=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const fields=(x,keys)=>x&&Object.getPrototypeOf(x)===Object.prototype&&Object.keys(x).sort().join(',')===keys.slice().sort().join(',');
const fail=message=>({ok:false,report:null,message});
const integer=x=>typeof x==='string'&&/^(?:0|-?[1-9][0-9]{0,18})$/.test(x)&&BigInt(x)>=-(1n<<63n)&&BigInt(x)<(1n<<63n);
const name=x=>typeof x==='string'&&/^[a-zA-Z_][a-zA-Z_0-9]{0,127}$/.test(x);
const traps=['overflow','division_by_zero','invalid_shift'];
const errors=['TypeError','RangeError','unexpected_return_type','unexpected_exception','invalid_result_schema'];
function observation(v,vm){return Array.isArray(v)&&v.length===2&&((v[0]==='i64'&&integer(v[1]))||(v[0]==='bool'&&typeof v[1]==='boolean')||(v[0]==='trap'&&traps.includes(v[1]))||(!vm&&v[0]==='error'&&errors.includes(v[1])));}
function validateVectors(data){
  if(!Buffer.isBuffer(data)||data.length>65536)throw Error('vectors');
  const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(data);
  if(!raw.startsWith('DURVECTORS 1\n')||!raw.endsWith('\n'))throw Error('vectors');
  const rows=raw.slice(13,-1).split('\n').map(line=>line.split(' '));
  if(rows.length<1||rows.length>64||!rows.every(r=>r.length<=17&&name(r[0])&&r.slice(1).every(v=>v==='true'||v==='false'||integer(v))))throw Error('vectors');
  return rows.map(r=>r[0]);
}
function validateReport(raw,code,source,vectors,pin){
  if(typeof raw!=='string'||Buffer.byteLength(raw)>131072)throw Error('report');
  const v=JSON.parse(raw),keys=['profile','scope','proof','status','source_sha256','vectors_sha256','ir_sha256','node_sha256','javascript_sha256','vector_count','matched','observations','mismatches','reason'];
  if(!fields(v,keys)||v.profile!==PROFILE||v.scope!==SCOPE||v.proof!==false||!['MATCHED_TESTS','FAILED','UNSUPPORTED'].includes(v.status)||
     code!==({MATCHED_TESTS:0,FAILED:1,UNSUPPORTED:2})[v.status])throw Error('report');
  const rows=validateVectors(vectors);
  for(const key of ['source_sha256','vectors_sha256','ir_sha256','node_sha256','javascript_sha256'])if(v[key]!==null&&!isPin(v[key]))throw Error('hash');
  if((v.source_sha256!==null&&v.source_sha256!==sha(source))||(v.vectors_sha256!==null&&v.vectors_sha256!==sha(vectors))||(v.node_sha256!==null&&v.node_sha256!==pin))throw Error('identity');
  if(!Number.isSafeInteger(v.vector_count)||![0,rows.length].includes(v.vector_count)||!Number.isSafeInteger(v.matched)||v.matched<0||v.matched>v.vector_count||!Array.isArray(v.observations)||!Array.isArray(v.mismatches))throw Error('count');
  if(v.status==='UNSUPPORTED'){
    if(typeof v.reason!=='string'||v.reason.length<1||v.reason.length>128||!/^[a-zA-Z0-9 ._-]+$/.test(v.reason)||v.matched!==0||v.observations.length||v.mismatches.length)throw Error('unsupported');
    return v;
  }
  if(v.reason!==null||keys.filter(k=>k.endsWith('_sha256')).some(k=>!isPin(v[k]))||v.vector_count!==rows.length||v.observations.length!==rows.length)throw Error('complete');
  const mismatch=[];
  v.observations.forEach((r,i)=>{
    if(!fields(r,['index','function','vm','node'])||r.index!==i||r.function!==rows[i]||!observation(r.vm,true)||!observation(r.node,false))throw Error('row');
    if(JSON.stringify(r.vm)!==JSON.stringify(r.node))mismatch.push(r);
  });
  const consistent=v.mismatches.length===mismatch.length&&v.mismatches.every((r,i)=>fields(r,['index','function','vm','node'])&&r.index===mismatch[i].index&&r.function===mismatch[i].function&&JSON.stringify(r.vm)===JSON.stringify(mismatch[i].vm)&&JSON.stringify(r.node)===JSON.stringify(mismatch[i].node));
  if(!consistent||v.matched!==rows.length-mismatch.length||(v.status==='MATCHED_TESTS')!==(mismatch.length===0))throw Error('mismatch');
  return v;
}
async function runTrinity(binary,text,vectors,node,pin,current){
  if(process.platform==='win32')return fail('Native Trinity не поддерживается на Windows.');
  if(typeof binary!=='string'||!path.isAbsolute(node)||!isPin(pin)||typeof current!=='function')return fail('Некорректный запрос Trinity.');
  try{validateText(text);validateVectors(vectors);}catch{return fail('Нужны исходник и канонические DURVECTORS 1.');}
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'dur-trinity-studio-'));
  try{
    const source=path.join(dir,'buffer.dur'),vfile=path.join(dir,'vectors.txt');
    await fs.writeFile(source,text,{flag:'wx',mode:0o600});await fs.writeFile(vfile,vectors,{flag:'wx',mode:0o600});
    if(!current())return fail('Снимок устарел.');
    const {error,stdout,stderr}=await new Promise(resolve=>execFile(path.resolve(binary),['typed','trinity',source,'--to','javascript','--vectors',vfile,'--node',node,'--node-sha256',pin],{
      cwd:dir,timeout:30000,maxBuffer:131072,encoding:'buffer',shell:false,windowsHide:true
    },(error,stdout,stderr)=>resolve({error,stdout,stderr})));
    if(!current())return fail('Снимок устарел.');
    if(stderr.length||error&&(error.killed||error.signal||![1,2].includes(error.code)))return fail('Native Trinity не вернула подтверждённый результат.');
    const report=validateReport(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(stdout),error?.code||0,Buffer.from(text),vectors,pin);
    return {ok:true,report,message:''};
  }catch{return fail('Не удалось подтвердить отчёт Trinity.');}
  finally{await fs.rm(dir,{recursive:true,force:true});}
}
module.exports={runTrinity,validateReport,validateVectors,isPin,sha};
