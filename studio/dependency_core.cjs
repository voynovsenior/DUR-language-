'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),{execFile}=require('node:child_process'),{createHash}=require('node:crypto');
const {validProjectPin,runProjectInventory,verifyProjectPinned,PACKAGE_LIMIT}=require('./core.cjs'),{identity,same,restoreTarget,validRestoreName}=require('./registry_core.cjs');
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

/** Infer exactly one reviewed dependency delta, with no silent version choice. */
function activationDelta(oldRows,newRows){
 const old=new Map(oldRows.map(r=>[r[0],r])),next=new Map(newRows.map(r=>[r[0],r])),changes=[];
 for(const [name,row] of old){
   const n=next.get(name);
   if(!n)changes.push(['remove',row.join(' ')]);
   else if(JSON.stringify(row)!==JSON.stringify(n))changes.push(['update',[...row,...n.slice(1)].join(' ')]);
 }
 for(const [name,row] of next)if(!old.has(name))changes.push(['add',row.join(' ')]);
 if(changes.length!==1)throw Error('exact one edit required');
 const [action,text]=changes[0];if(JSON.stringify(applyIntent(oldRows,action,parseIntent(action,text)))!==JSON.stringify(newRows))throw Error('delta');
 return {action,text};
}
async function activationAction(binary,root,registry,mode,pin,budget,oldPin,proposedPin,parent,name,current){
 let attempted=false;
 const fail=()=>({ok:false,status:attempted?'activation-unconfirmed':'error',profile:'typed',report:null,stderr:attempted?'Создание не подтверждено. Проверь выбранную новую папку (могла быть создана). Исходный проект не заменялся командой.':'Намерение не подтверждено. Проверь независимые SHA-256 lock, dur.deps, dur.deps.next и реестр.'});
 if(!['review','activate'].includes(mode)||!validProjectPin(pin,budget)||!sha(oldPin)||!sha(proposedPin)||typeof current!=='function'||(mode==='activate'?!validRestoreName(name):name!==''))return fail();
 try{
   const source=await identity(root,'root'),exe=path.resolve(binary);
   if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await same(registry,'root')||!await current())return fail();
   const active=path.join(root,'dur.deps'),staged=path.join(root,'dur.deps.next'),oldBytes=await readFile(active,4096),proposed=await readFile(staged,4096);
   if(digest(oldBytes)!==oldPin||digest(proposed)!==proposedPin)return fail();
   const dec=b=>new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(b);
   const delta=activationDelta(parseList(dec(oldBytes),pin),parseList(dec(proposed),pin));
   const inv=await runProjectInventory(exe,root);if(!inv.ok||inv.report.lock_sha256!==pin)return fail();
   const expected=[['dur.project',inv.report.manifest_sha256,16384],['dur.lock',pin,16384],...inv.report.sources.map(x=>[x.file,x.sha256,65536])];
   const snapshots=[];
   for(const [file,sha,max] of expected){const b=await readFile(path.join(root,file),max);if(digest(b)!==sha)return fail();snapshots.push({file,bytes:b,sha,max});}
   const unchanged=async()=>{
     if(!await current()||!await same(source,'root')||!await same(registry,'root')||!(await readFile(active,4096)).equals(oldBytes)||!(await readFile(staged,4096)).equals(proposed))return false;
     for(const x of snapshots)if(!(await readFile(path.join(root,x.file),x.max)).equals(x.bytes))return false;
     const after=await runProjectInventory(exe,root);return after.ok&&JSON.stringify(after.report)===JSON.stringify(inv.report)&&await current();
   };
   // Read-only actual compiler plan validates both old and proposed package sets.
   // No trust is inferred from the candidate itself; all three pins are inputs.
   const plan=await intentAction(exe,root,registry,'plan',pin,budget,oldPin,delta.action,delta.text,'',current);
   if(!plan.ok||plan.report.proposed_deps_sha256!==proposedPin||!Buffer.from(plan.report.canonical).equals(proposed)||!await unchanged())return fail();
   const review={profile:'genesis-typed-dependency-activation-review-v1-studio',project:inv.report.project,version:inv.report.version,action:delta.action,manifest_format:inv.report.manifest_format,source_count:inv.report.sources.length,project_lock_sha256:pin,previous_deps_sha256:oldPin,active_deps_sha256:proposedPin,ir_sha256:inv.report.ir_sha256,dependency_count:plan.report.dependency_count,dependencies:plan.report.dependencies,canonical:plan.report.canonical,original_project_changed:false,linked:false,resolved_transitively:false,signature_verified:false,executed:false,wrote_files:false};
   if(mode==='review')return {ok:true,status:'reviewed',report:review,profile:'typed',stderr:''};
   const dest=await restoreTarget(source,parent,name);
   if(await restoreTarget(registry,parent,name)!==dest||!await unchanged()||!await same(parent,'root'))return fail();
   attempted=true;
   const args=['typed','project','deps-activate',root,'--lock-sha256',pin,'--deps-sha256',oldPin,'--proposed-sha256',proposedPin,'--registry',registry.file,'--budget',budget,'--into',dest];
   const c=await new Promise(resolve=>execFile(exe,args,{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:16384},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
   if(c.error||c.stderr.length||!await unchanged()||!await same(parent,'root'))return fail();
   const raw=dec(c.stdout),r=JSON.parse(raw),keys='profile,project,version,action,manifest_format,source_count,project_lock_sha256,previous_deps_sha256,active_deps_sha256,ir_sha256,dependency_count,total_package_bytes,budget,project_max_fuel,new_project,original_project_changed,artifact_regenerated,linked,resolved_transitively,signature_verified,executed,wrote_files';
   if(Object.keys(r).join(',')!==keys||JSON.stringify(r)+'\n'!==raw||r.profile!=='genesis-typed-dependency-activation-v1'||!['project','version','action','manifest_format','source_count','project_lock_sha256','previous_deps_sha256','active_deps_sha256','ir_sha256','dependency_count','original_project_changed','linked','resolved_transitively','signature_verified','executed'].every(k=>r[k]===review[k])||r.new_project!==true||r.artifact_regenerated!==true||r.wrote_files!==true||r.total_package_bytes!==review.dependencies.reduce((n,x)=>n+x.package_bytes,0)||r.budget!==Number(budget)||!range(r.project_max_fuel,1,Number(budget)))return fail();
   const output=await identity(dest,'root'),names=[...snapshots.map(x=>x.file),'project.durir','dur.deps'].sort();
   if(JSON.stringify((await fs.readdir(dest)).sort())!==JSON.stringify(names))return fail();
   for(const x of snapshots)if(!(await readFile(path.join(dest,x.file),x.max)).equals(x.bytes))return fail();
   if(!(await readFile(path.join(dest,'dur.deps'),4096)).equals(proposed)||digest(await readFile(path.join(dest,'project.durir'),262144))!==r.ir_sha256)return fail();
   const newInv=await runProjectInventory(exe,dest);if(!newInv.ok||JSON.stringify(newInv.report)!==JSON.stringify(inv.report))return fail();
   // Both actual compiler verification gates on the new project; no execution.
   const audit=await dependencyAction(exe,dest,registry,'audit',pin,budget,proposedPin,current),verified=await verifyProjectPinned(exe,dest,pin,budget,current);
   if(!audit.ok||audit.report.dependency_count!==r.dependency_count||audit.report.total_package_bytes!==r.total_package_bytes||!verified.ok||verified.report.ir_sha256!==r.ir_sha256||verified.report.max_fuel!==r.project_max_fuel||!await same(output,'root')||!await same(parent,'root')||!await unchanged())return fail();
   return {ok:true,status:'activated',profile:'typed',report:{...r,canonical:review.canonical,dependencies:review.dependencies},destination:name,stderr:''};
 }catch{return fail();}
}

const versionOrder=(a,b)=>{const x=a.split('.').map(Number),y=b.split('.').map(Number);for(let i=0;i<3;i++)if(x[i]!==y[i])return x[i]<y[i]?-1:1;return 0;};
function parseRequirements(text){
 if(typeof text!=='string'||text.length>4096)throw Error('requirements');
 const rows=text===''?[]:text.split('\n').map(l=>l.split(' '));if(rows.length>8)throw Error('count');
 const out=[];
 for(const row of rows){const [name,spec]=row;if(row.length!==2||!validRestoreName(name)||out.some(x=>x[0]===name))throw Error('requirement');
   if(spec.startsWith('=')){if(!version(spec.slice(1)))throw Error('version');}
   else {const m=/^>=(.+),<(.+)$/.exec(spec);if(!m||!version(m[1])||!version(m[2])||versionOrder(m[1],m[2])>=0)throw Error('range');}
   out.push([name,spec]);
 }
 return out.sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);
}
function parseCatalog(raw){
 if(typeof raw!=='string'||raw.length>16384||!raw.startsWith('DURREGISTRY 1\n')||!raw.endsWith('\n'))throw Error('catalog');
 const tail=raw.slice('DURREGISTRY 1\n'.length),rows=tail?tail.slice(0,-1).split('\n').map(l=>l.split(' ')):[];if(rows.length>32)throw Error('count');
 const out=[];
 for(const row of rows){const [tag,name,v,pin]=row;if(row.length!==4||tag!=='package'||!validRestoreName(name)||!version(v)||!sha(pin)||out.some(x=>x[2]===pin||(x[0]===name&&x[1]===v)))throw Error('catalog row');
  if(out.length){const [prevName,prevV]=out.at(-1);if(name<prevName||(name===prevName&&versionOrder(v,prevV)<=0))throw Error('catalog order');}
  out.push([name,v,pin]);}
 if(raw!=='DURREGISTRY 1\n'+out.map(x=>'package '+x.join(' ')+'\n').join(''))throw Error('catalog canonical');return out;
}
function resolveRequirements(requirements,catalog){
 const selected=[];
 for(const [name,spec] of requirements){const matched=catalog.filter(x=>x[0]===name&&(spec.startsWith('=')?x[1]===spec.slice(1):(()=>{const m=/^>=(.+),<(.+)$/.exec(spec);return versionOrder(x[1],m[1])>=0&&versionOrder(x[1],m[2])<0;})()));
  if(!matched.length)throw Error('not found');selected.push(matched.reduce((a,b)=>versionOrder(a[1],b[1])>=0?a:b));}
 return selected;
}
async function catalogFiles(registry){
 if(!await same(registry,'root'))throw Error('registry');const entries=[];let total=0;
 const dir=await fs.opendir(registry.file);for await(const e of dir){
  if(entries.length>=32||!e.isFile()||!/^[a-f0-9]{64}\.durpkg$/.test(e.name))throw Error('member');
  const bytes=await readFile(path.join(registry.file,e.name),Math.min(PACKAGE_LIMIT,4*1024*1024-total));const pin=e.name.slice(0,-7);if(digest(bytes)!==pin)throw Error('pin');total+=bytes.length;entries.push({pin,bytes:bytes.length});
 }
 entries.sort((a,b)=>a.pin<b.pin?-1:a.pin>b.pin?1:0);if(!await same(registry,'root'))throw Error('registry');return entries;
}
async function resolutionAction(binary,root,registry,mode,pin,budget,catalogPin,text,current){
 const fail=()=>({ok:false,status:'error',report:null,profile:'typed',stderr:'Разрешение не подтверждено. Проверь независимый SHA-256 каталога, lock, требования и полный локальный реестр.'});
 if(!['catalog','resolve'].includes(mode)||!validProjectPin(pin,budget)||typeof current!=='function'||(mode==='resolve'?!sha(catalogPin):catalogPin!=='')||(mode==='catalog'&&text!==''))return fail();
 try{
  const requirements=parseRequirements(text),source=await identity(root,'root'),exe=path.resolve(binary);
  if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await current())return fail();
  const inv=await runProjectInventory(exe,root);if(!inv.ok||inv.report.lock_sha256!==pin)return fail();
  const members=(await fs.readdir(root)).sort(),before=await catalogFiles(registry);
  const run=args=>new Promise(resolve=>execFile(exe,args,{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:16384},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
  const cat=await run(['typed','registry','catalog',registry.file,'--budget',budget]);if(cat.error||cat.stderr.length||!await current())return fail();
  const textCat=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(cat.stdout),rows=parseCatalog(textCat),observedPin=digest(cat.stdout);
  if(JSON.stringify(rows.map(x=>x[2]).sort())!==JSON.stringify(before.map(x=>x.pin)))return fail();
  const stable=async()=>await current()&&await same(source,'root')&&await same(registry,'root')&&JSON.stringify(await catalogFiles(registry))===JSON.stringify(before)&&JSON.stringify((await fs.readdir(root)).sort())===JSON.stringify(members)&&JSON.stringify((await runProjectInventory(exe,root)).report)===JSON.stringify(inv.report)&&await current();
  if(!await stable())return fail();
  const report={profile:'genesis-typed-dependency-catalog-v1-studio',project_lock_sha256:pin,catalog_sha256:observedPin,canonical:textCat,dependency_count:rows.length,executed:false,wrote_files:false,linked:false,resolved_transitively:false,signature_verified:false};
  if(mode==='catalog')return {ok:true,status:'catalog',report,profile:'typed',stderr:''};
  if(observedPin!==catalogPin)return fail();
  const chosen=resolveRequirements(requirements,rows),expected=canonical(pin,chosen);
  const args=['typed','project','deps-resolve',root,'--lock-sha256',pin,'--registry',registry.file,'--catalog-sha256',catalogPin,'--budget',budget,...requirements.flatMap(x=>['--require',...x])];
  const plan=await run(args);
  if(plan.error||plan.stderr.length||!plan.stdout.equals(Buffer.from(expected))||!await stable())return fail();
  return {ok:true,status:'resolved',report:{...report,profile:'genesis-typed-dependency-resolution-v1-studio',canonical:expected,plan_sha256:digest(plan.stdout),dependency_count:chosen.length,dependencies:chosen.map(([name,version,package_sha256])=>({name,version,package_sha256}))},profile:'typed',stderr:''};
 }catch{return fail();}
}

function parseGraph(raw,catalogPin,rows){
 const head='DURGRAPH 1\ncatalog '+catalogPin+'\n';
 if(typeof raw!=='string'||raw.length>16384||!raw.startsWith(head)||!raw.endsWith('\n')||!/^[\x20-\x7e\n]+$/.test(raw))throw Error('graph framing');
 const expected=rows.map(x=>x[2]).sort(),nodes=new Map();let pin=null,total=0;
 for(const line of raw.slice(head.length).split('\n').slice(0,-1)){
  if(line.startsWith('node ')){pin=line.slice(5);if(pin!==expected[nodes.size]||nodes.has(pin))throw Error('graph membership');nodes.set(pin,[]);}
  else if(line.startsWith('require ')&&pin){const req=parseRequirements(line.slice(8)),list=nodes.get(pin);if(req.length!==1||list.length>=8||++total>64||(list.length&&list.at(-1)[0]>=req[0][0]))throw Error('graph requirements');list.push(req[0]);}
  else throw Error('graph line');
 }
 if(nodes.size!==expected.length)throw Error('graph membership');
 return nodes;
}
function graphPlan(lock,catalogPin,graphPin,rows,nodes,roots){
 const admits=(v,s)=>s.startsWith('=')?v===s.slice(1):(()=>{const m=/^>=(.+),<(.+)$/.exec(s);return versionOrder(v,m[1])>=0&&versionOrder(v,m[2])<0;})();
 const order=selected=>{const todo=new Set(selected.keys()),out=[];while(todo.size){const next=[...todo].sort().find(n=>nodes.get(selected.get(n)[2]).every(([target])=>!todo.has(target)));if(!next)return null;todo.delete(next);out.push(next);}return out;};
 let states=0;
 function visit(selected){
  if(++states>4096)throw Error('resolution unknown');
  const constraints=new Map();
  for(const [name,spec] of [...roots,...[...selected.values()].flatMap(r=>nodes.get(r[2]))]){const old=constraints.get(name)||[];constraints.set(name,[...old,spec]);}
  if(constraints.size>8||[...selected].some(([n,r])=>!constraints.has(n)||!constraints.get(n).every(s=>admits(r[1],s))))return null;
  const name=[...constraints.keys()].sort().find(n=>!selected.has(n));
  if(!name)return order(selected)?selected:null;
  for(const row of rows.filter(r=>r[0]===name).sort((a,b)=>versionOrder(b[1],a[1]))){if(!constraints.get(name).every(s=>admits(row[1],s)))continue;const next=visit(new Map([...selected,[name,row]]));if(next!==null)return next;}
  return null;
 }
 const selected=visit(new Map());if(selected===null)throw Error('no acyclic solution');
 const chosen=[...selected.values()].sort((a,b)=>a[0]<b[0]?-1:1),ordered=order(selected);
 const canonical=['DURGRAPHLOCK 1','project-lock '+lock,'catalog '+catalogPin,'graph '+graphPin,...roots.map(r=>'root '+r.join(' ')),...chosen.map(r=>'package '+r.join(' ')),...chosen.flatMap(r=>nodes.get(r[2]).map(e=>'edge '+r[0]+' '+e.join(' '))),...ordered.map(n=>'order '+n)].join('\n')+'\n';
 return {canonical,chosen,ordered};
}
async function graphResolutionAction(binary,root,registry,graphFile,pin,budget,catalogPin,graphPin,text,current){
 const fail=()=>({ok:false,status:'error',report:null,profile:'typed',stderr:'Граф не подтверждён: проверь независимые SHA-256 lock, каталога и графа, ограничения версий. Решение может отсутствовать или выйти за пределы поиска.'});
 if(!validProjectPin(pin,budget)||!sha(catalogPin)||!sha(graphPin)||typeof current!=='function'||typeof graphFile!=='string'||!path.isAbsolute(graphFile))return fail();
 try{
  const requirements=parseRequirements(text),before=await readFile(graphFile,16384);if(digest(before)!==graphPin||!await current())return fail();
  const catalog=await resolutionAction(binary,root,registry,'catalog',pin,budget,'','',current);if(!catalog.ok||catalog.report.catalog_sha256!==catalogPin)return fail();
  const rows=parseCatalog(catalog.report.canonical),nodes=parseGraph(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(before),catalogPin,rows),expected=graphPlan(pin,catalogPin,graphPin,rows,nodes,requirements);
  const exe=path.resolve(binary),args=['typed','project','deps-resolve-graph',root,'--lock-sha256',pin,'--registry',registry.file,'--catalog-sha256',catalogPin,'--graph',graphFile,'--graph-sha256',graphPin,'--budget',budget,...requirements.flatMap(r=>['--require',...r])];
  if(!await current())return fail();
  const r=await new Promise(resolve=>execFile(exe,args,{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:16384},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
  if(r.error||r.stderr.length||!r.stdout.equals(Buffer.from(expected.canonical))||!before.equals(await readFile(graphFile,16384))||!await current())return fail();
  const after=await resolutionAction(binary,root,registry,'catalog',pin,budget,'','',current);if(!after.ok||JSON.stringify(after.report)!==JSON.stringify(catalog.report)||!await current())return fail();
  return {ok:true,status:'graph-resolved',profile:'typed',stderr:'',report:{profile:'genesis-typed-dependency-graph-resolution-v1-studio',project_lock_sha256:pin,catalog_sha256:catalogPin,graph_sha256:graphPin,plan_sha256:digest(r.stdout),canonical:expected.canonical,dependency_count:expected.chosen.length,executed:false,wrote_files:false,linked:false,signature_verified:false}};
 }catch{return fail();}
}

async function graphLockAction(binary,root,registry,graphFile,mode,pin,budget,catalogPin,graphPin,text,lockPin,current){
 let attempted=false;
 const fail=()=>({ok:false,status:attempted?'lock-unconfirmed':'error',profile:'typed',report:null,stderr:attempted?'Запись не подтверждена. Проверь dur.graphlock (мог быть создан). Активные зависимости не заменялись.':'Граф lock не подтверждён. Проверь независимые SHA-256, pin плана/lock, граф и реестр.'});
 if(!['lock','verify'].includes(mode)||!validProjectPin(pin,budget)||!sha(catalogPin)||!sha(graphPin)||!sha(lockPin)||typeof current!=='function'||typeof graphFile!=='string'||!path.isAbsolute(graphFile)||(mode==='verify'&&text!==''))return fail();
 try{
  const file=path.join(root,'dur.graphlock'),source=await identity(root,'root'),exe=path.resolve(binary);
  if(!await current())return fail();
  let original=null,requirements=text;
  if(mode==='verify'){
    original=await readFile(file,32768);if(digest(original)!==lockPin)return fail();
    const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(original),head='DURGRAPHLOCK 1\nproject-lock '+pin+'\ncatalog '+catalogPin+'\ngraph '+graphPin+'\n';
    if(!raw.startsWith(head)||!raw.endsWith('\n'))return fail();
    const roots=[];for(const line of raw.slice(head.length).split('\n')){if(!line.startsWith('root '))break;roots.push(line.slice(5));}
    requirements=roots.join('\n');parseRequirements(requirements);
  }else{
    try{await fs.lstat(file);return fail();}catch(e){if(e.code!=='ENOENT')throw e;}
  }
  const plan=await graphResolutionAction(exe,root,registry,graphFile,pin,budget,catalogPin,graphPin,requirements,current);
  if(!plan.ok||plan.report.plan_sha256!==lockPin||!await current())return fail();
  const expected=Buffer.from(plan.report.canonical);
  if(mode==='verify'&&!original.equals(expected))return fail();
  const rootMembers=(await fs.readdir(root)).sort(),active=[];
  for(const name of ['dur.deps','dur.deps.next'])if(rootMembers.includes(name))active.push([name,await readFile(path.join(root,name),4096)]);
  const graphBefore=await readFile(graphFile,16384);if(digest(graphBefore)!==graphPin)return fail();
  const args=['typed','project',mode==='lock'?'deps-graph-lock':'deps-verify-graph-lock',root,'--lock-sha256',pin,'--registry',registry.file,'--catalog-sha256',catalogPin,'--graph',graphFile,'--graph-sha256',graphPin,...(mode==='verify'?['--graph-lock-sha256',lockPin]:[]),'--budget',budget,...(mode==='lock'?parseRequirements(requirements).flatMap(r=>['--require',...r]):[])];
  if(!await current())return fail();if(mode==='lock')attempted=true;
  const c=await new Promise(resolve=>execFile(exe,args,{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:16384},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
  if(c.error||c.stderr.length||!await current()||!await same(source,'root'))return fail();
  const canonical=plan.report.canonical,lines=canonical.split('\n'),count=p=>lines.filter(l=>l.startsWith(p+' ')).length;
  const receipt={profile:'genesis-typed-external-graph-lock-v1',action:mode==='lock'?'locked':'verified',project_lock_sha256:pin,catalog_sha256:catalogPin,graph_sha256:graphPin,graph_lock_sha256:lockPin,root_count:count('root'),package_count:count('package'),edge_count:count('edge'),file:'dur.graphlock',canonical_plan_verified:true,active_dependencies_changed:false,package_native_dependencies:false,linked:false,signature_verified:false,executed:false,wrote_files:mode==='lock'};
  if(!c.stdout.equals(Buffer.from(JSON.stringify(receipt)+'\n'))||!(await readFile(file,32768)).equals(expected)||!(await readFile(graphFile,16384)).equals(graphBefore))return fail();
  if(JSON.stringify((await fs.readdir(root)).sort())!==JSON.stringify((mode==='lock'?[...rootMembers,'dur.graphlock']:rootMembers).sort()))return fail();
  for(const [name,bytes] of active)if(!(await readFile(path.join(root,name),4096)).equals(bytes))return fail();
  const after=await graphResolutionAction(exe,root,registry,graphFile,pin,budget,catalogPin,graphPin,requirements,current);
  if(!after.ok||JSON.stringify(after.report)!==JSON.stringify(plan.report)||!await current())return fail();
  return {ok:true,status:receipt.action,profile:'typed',stderr:'',report:{...receipt,canonical}};
 }catch{return fail();}
}

module.exports={graphLockAction,parseGraph,graphPlan,graphResolutionAction,parseRows,parseList,canonical,validateAudit,dependencyAction,parseIntent,applyIntent,intentAction,activationDelta,activationAction,parseRequirements,parseCatalog,resolveRequirements,resolutionAction};
