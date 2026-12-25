'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),{execFile}=require('node:child_process'),{createHash}=require('node:crypto');
const {validProjectPin,runProjectInventory,PACKAGE_LIMIT}=require('./core.cjs'),{identity,same,validRestoreName}=require('./registry_core.cjs');
const sha=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s),digest=b=>createHash('sha256').update(b).digest('hex'),range=(n,a,b)=>Number.isSafeInteger(n)&&n>=a&&n<=b;
const version=s=>typeof s==='string'&&s.length<=32&&/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(s)&&s.split('.').every(x=>range(Number(x),0,0xffffffff));
function parseRows(text){
  if(typeof text!=='string'||text.length>4096)throw Error('rows');const rows=text===''?[]:text.split('\n').map(line=>line.split(' '));
  if(rows.length>8||rows.some(e=>e.length!==3||!validRestoreName(e[0])||!version(e[1])||!sha(e[2])))throw Error('rows');
  rows.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);if(new Set(rows.map(e=>e[0])).size!==rows.length||new Set(rows.map(e=>e[2])).size!==rows.length)throw Error('duplicate');return rows;
}
function canonical(pin,rows){return `DURDEPS 1\nproject-lock ${pin}\n`+rows.map(e=>`package ${e.join(' ')}\n`).join('');}
function parseList(raw,pin){const head=`DURDEPS 1\nproject-lock ${pin}\n`;if(typeof raw!=='string'||raw.length>4096||!raw.startsWith(head)||!raw.endsWith('\n'))throw Error('list');const rest=raw.slice(head.length);const rows=parseRows(rest?rest.slice(0,-1).split('\n').map(x=>{if(!x.startsWith('package '))throw Error('line');return x.slice(8);}).join('\n'):'');if(canonical(pin,rows)!==raw)throw Error('canonical');return rows;}
async function readFile(file,max){
  const st=await fs.lstat(file,{bigint:true});if(!st.isFile()||st.size>BigInt(max)||await fs.realpath(file)!==file)throw Error('file');const f=await fs.open(file,'r');try{const a=await f.stat({bigint:true});if(a.dev!==st.dev||a.ino!==st.ino||a.size!==st.size)throw Error('changed');const b=Buffer.alloc(Number(st.size)+1);let n=0;while(n<b.length){const got=await f.read(b,n,b.length-n,n);if(!got.bytesRead)break;n+=got.bytesRead;}const z=await f.stat({bigint:true});if(n!==Number(st.size)||z.size!==st.size||z.mtimeNs!==st.mtimeNs||z.ctimeNs!==st.ctimeNs)throw Error('changed');return b.subarray(0,n);}finally{await f.close();}
}
async function packages(registry,rows){if(!await same(registry,'root'))throw Error('registry');let total=0;const receipts=[];for(const [name,v,pin] of rows){const b=await readFile(path.join(registry.file,pin+'.durpkg'),Math.min(PACKAGE_LIMIT,4*1024*1024-total));total+=b.length;if(digest(b)!==pin)throw Error('package pin');receipts.push({name,version:v,package_sha256:pin,package_bytes:b.length});}if(!await same(registry,'root'))throw Error('registry');return receipts;}
function validateAudit(raw,inv,pin,deps,budget,expected){const r=JSON.parse(raw);if(Buffer.byteLength(raw)>16384||JSON.stringify(r)+'\n'!==raw||Object.keys(r).join(',')!=='profile,project,version,project_lock_sha256,deps_sha256,dependency_count,total_package_bytes,budget_per_package,dependencies,scope,linked,resolved_transitively,signature_verified,vulnerability_audit,executed,wrote_files'||r.profile!=='genesis-typed-local-dependency-audit-v1'||r.project!==inv.project||r.version!==inv.version||r.project_lock_sha256!==pin||r.deps_sha256!==deps||r.budget_per_package!==Number(budget)||r.scope!=='explicit pinned local package inputs only'||['linked','resolved_transitively','signature_verified','vulnerability_audit','executed','wrote_files'].some(k=>r[k]!==false)||r.dependency_count!==expected.length||!Array.isArray(r.dependencies)||r.dependencies.length!==expected.length||r.total_package_bytes!==expected.reduce((n,x)=>n+x.package_bytes,0))throw Error('audit');
 for(let i=0;i<expected.length;i++){const e=r.dependencies[i],x=expected[i];if(Object.keys(e).join(',')!=='name,version,package_sha256,lock_sha256,ir_sha256,package_bytes,max_fuel,max_live_scalar_slots,verified'||Object.keys(x).some(k=>x[k]!==e[k])||!sha(e.lock_sha256)||!sha(e.ir_sha256)||!range(e.max_fuel,1,Number(budget))||!range(e.max_live_scalar_slots,1,4096)||e.verified!==true)throw Error('package receipt');}return r;
}
async function dependencyAction(binary,root,registry,mode,pin,budget,input,current){
 const fail=()=>({ok:false,status:'error',report:null,profile:'typed',stderr:'Проверка не подтверждена. Проверь независимые SHA-256, бюджет и локальный реестр.'});
 if(!['plan','audit'].includes(mode)||!validProjectPin(pin,budget)||typeof current!=='function')return fail();
 try{const source=await identity(root,'root'),exe=path.resolve(binary);if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await current()||!await same(registry,'root'))return fail();const inv=await runProjectInventory(exe,root);if(!inv.ok||inv.report.lock_sha256!==pin)return fail();
   const before=mode==='audit'?await readFile(path.join(root,'dur.deps'),4096):null;if(mode==='audit'&&(!sha(input)||digest(before)!==input))return fail();
   const rows=mode==='plan'?parseRows(input):parseList(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(before),pin);const observed=await packages(registry,rows);if(!await current())return fail();
   const args=mode==='plan'?['typed','project','deps-plan',root,'--lock-sha256',pin,'--registry',registry.file,'--budget',budget,...rows.flatMap(row=>['--package',...row])]:['typed','project','audit',root,'--lock-sha256',pin,'--deps-sha256',input,'--registry',registry.file,'--budget',budget];
   const c=await new Promise(resolve=>execFile(exe,args,{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:16384},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
   if(c.error||c.stderr.length||!await current()||!await same(source,'root'))return fail();const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(c.stdout);
   const report=mode==='plan'?{profile:'genesis-typed-dependency-plan-v1-studio',canonical:raw,plan_sha256:digest(c.stdout),dependency_count:rows.length,dependencies:observed,executed:false,wrote_files:false}:validateAudit(raw,inv.report,pin,input,budget,observed);
   if(mode==='plan'&&raw!==canonical(pin,rows))return fail();if(mode==='audit'&&!(await readFile(path.join(root,'dur.deps'),4096)).equals(before))return fail();if(JSON.stringify(await packages(registry,rows))!==JSON.stringify(observed))return fail();const after=await runProjectInventory(exe,root);if(!after.ok||JSON.stringify(after.report)!==JSON.stringify(inv.report)||!await current())return fail();return {ok:true,status:mode==='plan'?'planned':'audited',report,profile:'typed',stderr:''};
 }catch{return fail();}
}
/** Exact one-edit intent; all paths are authenticated by the main process. */
function parseIntent(action,text){
 if(!['add','remove','update'].includes(action)||typeof text!=='string'||text.length>256)throw Error('intent');
 const parts=text.split(' '),expected=action==='update'?5:3;if(parts.length!==expected)throw Error('intent');
 const [n,oldVersion,oldPin,newVersion,newPin]=parts;
 if(!validRestoreName(n)||!version(oldVersion)||!sha(oldPin)||(action==='update'&&(!version(newVersion)||!sha(newPin)||newVersion===oldVersion||newPin===oldPin)))throw Error('intent');
 return parts;
}
function applyIntent(rows,action,parts){
 const proposed=rows.map(r=>r.slice()),[n,v,p,nv,np]=parts,index=proposed.findIndex(r=>r[0]===n);
 if(action==='add'){if(index!==-1)throw Error('existing name');proposed.push([n,v,p]);}
 else {if(index<0||proposed[index][1]!==v||proposed[index][2]!==p)throw Error('old identity');if(action==='remove')proposed.splice(index,1);else if(action==='update')proposed[index]=[n,nv,np];else throw Error('intent');}
 return parseRows(proposed.map(r=>r.join(' ')).join('\n'));
}
async function intentAction(binary,root,registry,mode,pin,budget,depsPin,action,text,reviewed,current){
 let attempted=false;
 const fail=()=>({ok:false,status:attempted?'stage-unconfirmed':'error',report:null,profile:'typed',stderr:attempted?'Кандидат мог быть создан. Проверь dur.deps.next; активный список не заменялся этой командой.':'План не подтверждён. Проверь независимые SHA-256, точные версии и локальный реестр.'});
 if(!['plan','stage'].includes(mode)||!validProjectPin(pin,budget)||!sha(depsPin)||typeof current!=='function'||(mode==='stage'?!sha(reviewed):reviewed!==''))return fail();
 try{
   const parts=parseIntent(action,text),source=await identity(root,'root'),exe=path.resolve(binary);
   if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await current()||!await same(registry,'root'))return fail();
   const inv=await runProjectInventory(exe,root);if(!inv.ok||inv.report.lock_sha256!==pin)return fail();
   const active=path.join(root,'dur.deps'),next=path.join(root,'dur.deps.next'),before=await readFile(active,4096);if(digest(before)!==depsPin)return fail();
   const oldRows=parseList(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(before),pin),newRows=applyIntent(oldRows,action,parts),expected=canonical(pin,newRows),proposedPin=digest(Buffer.from(expected));
   if(mode==='stage'&&reviewed!==proposedPin)return fail();
   const oldObserved=await packages(registry,oldRows),newObserved=await packages(registry,newRows),members=(await fs.readdir(root)).sort();
   if(!await current())return fail();
   const args=['typed','project','deps-edit-plan',root,'--lock-sha256',pin,'--deps-sha256',depsPin,'--registry',registry.file,'--budget',budget,'--'+action,...parts];
   const run=argv=>new Promise(resolve=>execFile(exe,argv,{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:16384},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
   const stable=async()=>!await current()?false:await same(source,'root')&&(await readFile(active,4096)).equals(before)&&JSON.stringify(await packages(registry,oldRows))===JSON.stringify(oldObserved)&&JSON.stringify(await packages(registry,newRows))===JSON.stringify(newObserved)&&JSON.stringify((await runProjectInventory(exe,root)).report)===JSON.stringify(inv.report)&&await current();
   const plan=await run(args);
   if(plan.error||plan.stderr.length||!plan.stdout.equals(Buffer.from(expected))||!await stable()||JSON.stringify((await fs.readdir(root)).sort())!==JSON.stringify(members))return fail();
   const report={profile:'genesis-typed-dependency-intent-v1-studio',action,project:inv.report.project,version:inv.report.version,project_lock_sha256:pin,previous_deps_sha256:depsPin,proposed_deps_sha256:proposedPin,canonical:expected,dependency_count:newRows.length,dependencies:newObserved,active_dependencies_changed:false,linked:false,resolved_transitively:false,signature_verified:false,executed:false,wrote_files:false};
   if(mode==='plan')return {ok:true,status:'planned',report,profile:'typed',stderr:''};
   // The reviewed candidate is not an independent authorization pin. Re-run
   // the actual CLI plan first, then stage only after an explicit click.
   // No replacement and no attempt to delete output if verification goes stale.
   try{await fs.lstat(next);return fail();}catch(e){if(e.code!=='ENOENT')return fail();}
   if(!await stable())return fail();
   attempted=true;
   const staged=await run(args.map((a,i)=>i===2?'deps-edit-lock':a));
   if(staged.error||staged.stderr.length)return fail();
   const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(staged.stdout),receipt=JSON.parse(raw);
   const fields='profile,project,version,action,project_lock_sha256,previous_deps_sha256,proposed_deps_sha256,dependency_count,total_package_bytes,budget_per_package,file,active_dependencies_changed,linked,resolved_transitively,signature_verified,executed,wrote_files';
   if(Object.keys(receipt).join(',')!==fields||JSON.stringify(receipt)+'\n'!==raw||receipt.profile!=='genesis-typed-dependency-edit-v1'||!['project','version','action','project_lock_sha256','previous_deps_sha256','proposed_deps_sha256','dependency_count','active_dependencies_changed','linked','resolved_transitively','signature_verified','executed'].every(k=>receipt[k]===report[k])||receipt.total_package_bytes!==newObserved.reduce((n,x)=>n+x.package_bytes,0)||receipt.budget_per_package!==Number(budget)||receipt.file!=='dur.deps.next'||receipt.wrote_files!==true||!(await readFile(next,4096)).equals(Buffer.from(expected))||!await stable()||JSON.stringify((await fs.readdir(root)).sort())!==JSON.stringify([...members,'dur.deps.next'].sort()))return fail();
   return {ok:true,status:'staged',report:{...report,profile:receipt.profile,file:receipt.file,wrote_files:true},profile:'typed',stderr:''};
 }catch{return fail();}
}

module.exports={parseRows,parseList,canonical,validateAudit,dependencyAction,parseIntent,applyIntent,intentAction};
