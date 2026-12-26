'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),{execFile}=require('node:child_process'),{createHash}=require('node:crypto');
const {runProjectInventory}=require('./core.cjs'),{identity,same,restoreTarget,validRestoreName}=require('./registry_core.cjs');
const sha=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s),digest=b=>createHash('sha256').update(b).digest('hex');
const version=s=>typeof s==='string'&&s.length<=32&&/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(s)&&s.split('.').every(x=>Number(x)<=0xffffffff);
async function readFile(file,max){
 const st=await fs.lstat(file,{bigint:true});if(!st.isFile()||st.size>BigInt(max)||await fs.realpath(file)!==file)throw Error('file');const f=await fs.open(file,'r');try{const a=await f.stat({bigint:true});if(a.dev!==st.dev||a.ino!==st.ino||a.size!==st.size)throw Error('changed');const b=Buffer.alloc(Number(st.size)+1);let n=0;while(n<b.length){const got=await f.read(b,n,b.length-n,n);if(!got.bytesRead)break;n+=got.bytesRead;}const z=await f.stat({bigint:true});if(n!==Number(st.size)||z.size!==st.size||z.mtimeNs!==st.mtimeNs||z.ctimeNs!==st.ctimeNs)throw Error('changed');return b.subarray(0,n);}finally{await f.close();}
}
const LANG=Object.freeze({
 python:{manifest:'python.import',header:'PYTHONSOURCEPROJECT 1',identity:'modules independent',key:'modules',identityValue:'independent',extension:'.py',title:'Python',profile:'genesis-typed-python-project-source-import-v1',scope:'flat explicit Python scalar declaration units; bounded checked scalar subset, exact explicit local from-imports, independent helper modules, checked cross-unit signatures; no packages, dependencies, execution or metadata recovery'},
 go:{manifest:'go.import',header:'GOSOURCEPROJECT 1',identity:'package durproject',key:'package',extension:'.go',title:'Go',profile:'genesis-typed-go-project-source-import-v1',scope:'flat explicit Go scalar declaration units; bounded static arithmetic, earlier admitted calls only; no imports, dependencies or metadata recovery'},
 c:{manifest:'c.import',header:'CSOURCEPROJECT 1',identity:'library durproject',key:'library',extension:'.c',title:'C11',profile:'genesis-typed-c-project-source-import-v1',scope:'flat explicit C scalar declaration units; bounded static arithmetic, canonical pinned header prototypes, prior admitted calls; no arbitrary preprocessing, dependencies or metadata recovery'},
 rust:{manifest:'rust.import',header:'RUSTSOURCEPROJECT 1',identity:'crate durproject',key:'crate',extension:'.rs',title:'Rust',profile:'genesis-typed-rust-project-source-import-v1',scope:'flat explicit Rust scalar declaration units; bounded static arithmetic, canonical pinned local includes, checked cross-unit signatures; no Cargo, dependencies or metadata recovery'}
});
function languageConfig(language){if(!Object.hasOwn(LANG,language))throw Error('language');return LANG[language];}
function parseManifest(raw,language='go'){
 const cfg=languageConfig(language);
 if(typeof raw!=='string'||raw.length>2048||!/^[\x20-\x7e\n]+$/.test(raw)||!raw.endsWith('\n'))throw Error('manifest');const lines=raw.slice(0,-1).split('\n');if(lines.length<(language==='c'?7:6)||lines.length>(language==='c'?13:12)||lines[0]!==cfg.header||!lines[1].startsWith('name ')||!lines[2].startsWith('version ')||lines[3]!==cfg.identity)throw Error('manifest');
 const project=lines[1].slice(5),v=lines[2].slice(8);if(!validRestoreName(project)||!version(v))throw Error('identity');const files=[];let sourceHeader=null;const start=language==='c'?5:4;
 if(language==='c'){const parts=lines[4].split(' ');if(parts.length!==3||parts[0]!=='header'||parts[1]!=='durproject.h'||!sha(parts[2]))throw Error('header');sourceHeader={source:parts[1],source_sha256:parts[2]};}
 for(let i=start;i<lines.length;i++){const parts=lines[i].split(' '),file=parts[1];if(parts.length!==3||parts[0]!==(i===start?'entry':'module')||!(language==='python'?/^(durmain|durunit[a-z0-9]{1,57})\.py$/:language==='go'?/^([a-z][a-z0-9]{0,63})\.go$/:language==='rust'?/^([a-z][a-z0-9]{0,63})\.rs$/:/^([a-z][a-z0-9]{0,63})\.c$/).test(file)||(language==='python'&&(i===start?file!=='durmain.py':!file.startsWith('durunit')))||(language==='rust'&&i===start&&file!=='lib.rs')||(language==='c'&&i===start&&file!=='lib.c')||!validRestoreName(file.slice(0,-cfg.extension.length))||!sha(parts[2])||files.some(e=>e.source===file)||(i>start+1&&file<=files[files.length-1].source))throw Error('member');files.push({source:file,source_sha256:parts[2]});}
 if(files.length<2||files.length>8)throw Error('count');return {project,version:v,files,...(sourceHeader?{sourceHeader}:{})};
}
async function snapshotSource(root,pin,language='go'){
 const cfg=languageConfig(language);
 if(!await same(root,'root'))throw Error('source');const raw=await readFile(path.join(root.file,cfg.manifest),2048);if(digest(raw)!==pin)throw Error('pin');const p=parseManifest(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(raw),language);
 if((await fs.readdir(root.file)).sort().join(',')!==[cfg.manifest,...(p.sourceHeader?[p.sourceHeader.source]:[]),...p.files.map(e=>e.source)].sort().join(','))throw Error('membership');let total=0;
 for(const e of [...(p.sourceHeader?[p.sourceHeader]:[]),...p.files]){const buf=await readFile(path.join(root.file,e.source),65536-total);total+=buf.length;if(digest(buf)!==e.source_sha256)throw Error('source');}
 if(!await same(root,'root'))throw Error('source');return p;
}
function validateReport(raw,expected,pin,language='go'){
 const cfg=languageConfig(language);
 if(typeof raw!=='string'||Buffer.byteLength(raw)>16384)throw Error('report');const r=JSON.parse(raw);if(JSON.stringify(r)+'\n'!==raw||Object.keys(r).join(',')!=='profile,project,version,source_language,'+cfg.key+',source_manifest_sha256,'+(language==='c'?'source_header,source_header_sha256,':'')+'manifest_format,dur_manifest_sha256,dur_lock_sha256,dur_ir_sha256,source_units,exact_source_membership,source_only,locked,executed,proof,scope'||r.profile!==cfg.profile||r.project!==expected.project||r.version!==expected.version||r.source_language!==language||r[cfg.key]!==(cfg.identityValue||'durproject')||r.source_manifest_sha256!==pin||(language==='c'&&(r.source_header!==expected.sourceHeader.source||r.source_header_sha256!==expected.sourceHeader.source_sha256))||r.manifest_format!==3||!sha(r.dur_manifest_sha256)||!sha(r.dur_lock_sha256)||!sha(r.dur_ir_sha256)||r.exact_source_membership!==true||r.source_only!==true||r.locked!==true||r.executed!==false||r.proof!==false||r.scope!==cfg.scope||!Array.isArray(r.source_units)||r.source_units.length!==expected.files.length)throw Error('report');
 for(let i=0;i<expected.files.length;i++){const e=r.source_units[i],f=expected.files[i];if(Object.keys(e).join(',')!=='source,source_sha256,output,output_sha256'||e.source!==f.source||e.source_sha256!==f.source_sha256||e.output!==f.source.slice(0,-cfg.extension.length)+'.dur'||!sha(e.output_sha256))throw Error('unit');}return r;
}
async function importSourceProject(binary,root,parent,name,pin,current,language){
 const fail=()=>({ok:false,status:'error',report:null,stderr:'Импорт не подтверждён. Проверь независимый SHA-256, точный состав исходной папки и новую папку назначения (могла быть создана).',destination:null});
 if(!sha(pin)||!validRestoreName(name))return fail();
 try{const cfg=languageConfig(language),exe=path.resolve(binary);if(!(await fs.lstat(exe)).isFile()||await fs.realpath(exe)!==exe||!await current())return fail();const out=await restoreTarget(root,parent,name),before=await snapshotSource(root,pin,language);if(!await current())return fail();
 const c=await new Promise(resolve=>execFile(exe,['typed','project','import-source',root.file,'--from',language,'--manifest-sha256',pin,'--into',out],{cwd:path.dirname(exe),encoding:'buffer',shell:false,windowsHide:true,timeout:30000,maxBuffer:16384},(error,stdout,stderr)=>resolve({error,stdout,stderr})));
 if(c.error||c.stderr.length||!await current()||!await same(parent,'root'))return fail();const r=validateReport(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(c.stdout),before,pin,language),dest=await identity(out,'root');
 const names=(await fs.readdir(out)).sort();if(names.join(',')!==['dur.project','dur.lock','project.durir',...r.source_units.map(x=>x.output)].sort().join(','))return fail();
 let total=0;for(const e of r.source_units){const buf=await readFile(path.join(out,e.output),65536-total);total+=buf.length;if(digest(buf)!==e.output_sha256)return fail();}
 for(const [f,h,max] of [['dur.project',r.dur_manifest_sha256,4096],['dur.lock',r.dur_lock_sha256,4096],['project.durir',r.dur_ir_sha256,262144]])if(digest(await readFile(path.join(out,f),max))!==h)return fail();
 const inv=await runProjectInventory(exe,out),expected=r.source_units.map(e=>({file:e.output,sha256:e.output_sha256}));if(!inv.ok||inv.report.project!==r.project||inv.report.version!==r.version||inv.report.manifest_format!==3||inv.report.lock_sha256!==r.dur_lock_sha256||inv.report.ir_sha256!==r.dur_ir_sha256||inv.report.manifest_sha256!==r.dur_manifest_sha256||JSON.stringify(inv.report.sources)!==JSON.stringify(expected)||!await same(dest,'root')||JSON.stringify(await snapshotSource(root,pin,language))!==JSON.stringify(before)||!await current())return fail();
 const summary=[cfg.title+' → DURPROJECT 3 · '+r.project+' '+r.version,'Точное исходное множество · Без выполнения, сети или доказательства','Исходный '+cfg.manifest+' SHA-256: '+r.source_manifest_sha256,...(language==='c'?['Исходный заголовок '+r.source_header+' SHA-256: '+r.source_header_sha256]:[]),'DUR manifest SHA-256: '+r.dur_manifest_sha256,'DUR lock SHA-256: '+r.dur_lock_sha256,'IR8 SHA-256: '+r.dur_ir_sha256,...r.source_units.flatMap(e=>['',e.source+' → '+e.output,'Источник SHA-256: '+e.source_sha256,'Выход SHA-256: '+e.output_sha256])].join('\n');return {ok:true,status:'imported',report:r,summary,destination:name,stderr:''};
 }catch{return fail();}
}
const importGoProject=(...args)=>importSourceProject(...args,'go');
const importRustProject=(...args)=>importSourceProject(...args,'rust');
const importPythonProject=(...args)=>importSourceProject(...args,'python');
const importCProject=(...args)=>importSourceProject(...args,'c');
module.exports={importPythonProject,importCProject,parseManifest,snapshotSource,validateReport,importGoProject,importRustProject};
