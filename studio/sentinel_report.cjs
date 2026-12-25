'use strict';
// Schema inspection of imported receipt bytes, NOT verification of proof,
// compiler, solver, object, source, certificate or claimed status.
const {createHash}=require('node:crypto');
const MAX_REPORT=65536,STATUSES=new Set(['VERIFIED','FAILED','UNKNOWN','UNSUPPORTED']);
const PROFILES=new Set(['dur3-sentinel-typed-report-v1','dur3-sentinel-typed-l4-report-v1']);
const object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const sha=v=>typeof v==='string'&&/^[0-9a-f]{64}$/.test(v);
function validateSentinelReport(bytes){
  const fail=()=>{throw Error('Неподдерживаемый или некорректный отчёт Sentinel.');};
  if(!Buffer.isBuffer(bytes)||bytes.length<1||bytes.length>MAX_REPORT)fail();
  let raw,data;try{raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);data=JSON.parse(raw);}catch{fail();}
  // JSON.parse alone silently accepts duplicate keys; refuse ambiguous reports.
  const tokens=raw.match(/"(?:\\.|[^"\\])*"|[{}\[\]:,]|[^\s{}\[\]:,"]+/g)||[];
  const nesting=[];
  for(let i=0;i<tokens.length;i++){
    const t=tokens[i];
    if(t==='{')nesting.push(new Set());else if(t==='[')nesting.push(null);
    else if(t==='}'||t===']')nesting.pop();
    else if(t.startsWith('"')&&tokens[i+1]===':'){
      const key=JSON.parse(t),keys=nesting.at(-1);
      if(!keys||keys.has(key))fail();keys.add(key);
    }
    if(nesting.length>16)fail();
  }
  let nodes=0;
  function bounded(v,depth=0){
    if(++nodes>8192||depth>16)fail();
    if(v===null||typeof v==='boolean')return;
    if(typeof v==='number'){if(!Number.isSafeInteger(v))fail();return;}
    if(typeof v==='string'){if(v.length>8192||/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(v))fail();return;}
    if(Array.isArray(v)){for(const x of v)bounded(x,depth+1);return;}
    if(!object(v))fail();
    for(const [k,x] of Object.entries(v)){
      if(k.length>128||['__proto__','prototype','constructor'].includes(k))fail();bounded(x,depth+1);
    }
  }
  bounded(data);
  const known=['profile','certified','certificate','function','input_kind','input_sha256','ir_sha256','compiler_sha256','object_sha256','reason','levels','shield','after_input'];
  if(!object(data)||Object.keys(data).some(k=>!known.includes(k))||!PROFILES.has(data.profile)||
     data.certified!==false||data.certificate!==null||(Object.hasOwn(data,'function')&&(typeof data.function!=='string'||data.function.length<1||data.function.length>128))||
     !object(data.levels)||Object.keys(data.levels).sort().join(',')!=='L1,L2,L3,L4,L5'||!object(data.shield))fail();
  for(const key of ['input_sha256','ir_sha256','compiler_sha256','object_sha256'])if(Object.hasOwn(data,key)&&!sha(data[key]))fail();
  if(Object.hasOwn(data,'input_kind')&&!['source','canonical-ir'].includes(data.input_kind))fail();
  if(data.levels.L2?.status!=='UNSUPPORTED'||data.levels.L3?.status!=='UNSUPPORTED'||
     (data.profile==='dur3-sentinel-typed-report-v1'&&data.levels.L4?.status!=='UNSUPPORTED'))fail();
  const levels=[];
  for(const [name,v] of [...Object.entries(data.levels).sort(),['Shield',data.shield]]){
    if(!object(v)||!STATUSES.has(v.status)||typeof v.scope!=='string'||!v.scope||v.scope.length>4096)fail();
    levels.push({name,status:v.status,scope:v.scope});
  }
  if(data.after_input!==undefined){
    const a=data.after_input;
    if(data.profile!=='dur3-sentinel-typed-l4-report-v1'||!object(a)||!sha(a.input_sha256)||
       (Object.hasOwn(a,'ir_sha256')&&!sha(a.ir_sha256))||!object(a.admission)||!STATUSES.has(a.admission.status))fail();
  }
  return {profile:data.profile,function:data.function||'не указана',levels,hash:createHash('sha256').update(bytes).digest('hex'),
    compiler:data.compiler_sha256||null,ir:data.ir_sha256||null,object:data.object_sha256||null,raw};
}
module.exports={MAX_REPORT,validateSentinelReport};
