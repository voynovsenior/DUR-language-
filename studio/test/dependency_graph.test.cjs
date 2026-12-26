'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {parseGraph,graphPlan,graphResolutionAction,parseRequirements,graphLockAction}=require('../dependency_core.cjs'),{identity}=require('../registry_core.cjs');
const bin=process.env.DUR_GENESIS_PATH,hash=b=>createHash('sha256').update(b).digest('hex');
const rows=[['helper','1.0.0','a'.repeat(64)],['pkg','1.2.0','b'.repeat(64)],['pkg','1.10.0','c'.repeat(64)]],cp='d'.repeat(64),gp='e'.repeat(64),lock='f'.repeat(64);
const graph=(cat,rs)=>'DURGRAPH 1\ncatalog '+cat+'\n'+rs.map(x=>x[2]).sort().map(p=>'node '+p+'\n'+(p===rs[1][2]?'require helper =1.0.0\n':p===rs[2][2]?'require helper =2.0.0\n':'')).join('');
test('canonical graph membership, independently constructed bounded plan with fallback and dependency-first lexical order',()=>{
 const raw=graph(cp,rows),nodes=parseGraph(raw,cp,rows),plan=graphPlan(lock,cp,gp,rows,nodes,parseRequirements('pkg >=1.0.0,<2.0.0'));
 assert.deepEqual(plan.chosen,rows.slice(0,2));assert.deepEqual(plan.ordered,['helper','pkg']);assert.match(plan.canonical,/edge pkg helper =1\.0\.0\norder helper\norder pkg\n$/);
 assert.throws(()=>parseGraph(raw,lock,rows));assert.throws(()=>parseGraph(raw.replace('require helper =1.0.0\n','require helper =1.0.0\nrequire helper =1.0.0\n'),cp,rows));assert.throws(()=>graphPlan(lock,cp,gp,rows,nodes,parseRequirements('pkg =1.10.0')));
});
test('actual local graph resolver uses explicit independent pins and no project/registry/graph writes',{skip:!bin},async()=>{
 const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-deps-graph-'))),app=path.join(root,'app'),reg=path.join(root,'registry'),file=path.join(root,'graph.drg');
 try{await fs.mkdir(reg);const cli=(...a)=>execFileSync(bin,a,{encoding:'utf8'});async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),`DURPROJECT 2\nname ${name}\nversion ${v}\nprofile typed\nentry main.dur\n`);await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
 async function pack(folder,name,v){const lock=await create(folder,name,v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),pin=hash(raw);await fs.writeFile(path.join(reg,pin+'.durpkg'),raw);return [name,v,pin];}
 const pin=await create(app,'app','1.0.0'),all=[await pack(path.join(root,'h'),'helper','1.0.0'),await pack(path.join(root,'low'),'pkg','1.2.0'),await pack(path.join(root,'high'),'pkg','1.10.0')],registry=await identity(reg,'root');
 await fs.writeFile(path.join(app,'dur.deps'),'old');await fs.writeFile(path.join(app,'dur.deps.next'),'candidate');const before=Object.fromEntries(await Promise.all((await fs.readdir(app)).map(async f=>[f,await fs.readFile(path.join(app,f))])));
 const cat='DURREGISTRY 1\n'+all.map(x=>'package '+x.join(' ')+'\n').join(''),trusted=hash(cat),raw=graph(trusted,all),gpin=hash(raw);await fs.writeFile(file,raw);
 const invoke=(c=trusted,g=gpin,req='pkg >=1.0.0,<2.0.0',current=async()=>true)=>graphResolutionAction(bin,app,registry,file,pin,'100',c,g,req,current),r=await invoke();assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.canonical,graphPlan(pin,trusted,gpin,all,parseGraph(raw,trusted,all),parseRequirements('pkg >=1.0.0,<2.0.0')).canonical);assert.equal(r.report.dependency_count,2);assert.equal(r.report.wrote_files,false);assert.equal(r.report.executed,false);
 assert.equal((await invoke('0'.repeat(64))).ok,false);assert.equal((await invoke(trusted,'0'.repeat(64))).ok,false);assert.equal((await invoke(trusted,gpin,'pkg =1.10.0')).ok,false);assert.equal((await invoke(trusted,gpin,'pkg =1.2.0',async()=>false)).ok,false);
 const lockFile=path.join(app,'dur.graphlock'),lockPin=r.report.plan_sha256,lockRequest=(mode,p=lockPin)=>graphLockAction(bin,app,registry,file,mode,pin,'100',trusted,gpin,mode==='lock'?'pkg >=1.0.0,<2.0.0':'',p,async()=>true);
 assert.equal((await lockRequest('verify')).ok,false);assert.equal((await lockRequest('lock','0'.repeat(64))).ok,false);await assert.rejects(fs.stat(lockFile));
 const written=await lockRequest('lock');assert.equal(written.ok,true,JSON.stringify(written));assert.equal(written.report.wrote_files,true);assert.equal(written.report.active_dependencies_changed,false);assert.equal(written.report.executed,false);assert.equal(await fs.readFile(lockFile,'utf8'),r.report.canonical);
 assert.equal((await lockRequest('lock')).ok,false);assert.equal((await lockRequest('verify','0'.repeat(64))).ok,false);
 const verified=await lockRequest('verify');assert.equal(verified.ok,true,JSON.stringify(verified));assert.equal(verified.report.wrote_files,false);assert.equal(verified.report.canonical,r.report.canonical);assert.equal(await fs.readFile(lockFile,'utf8'),r.report.canonical);
 for(const [f,v] of Object.entries(before))assert.deepEqual(await fs.readFile(path.join(app,f)),v);assert.deepEqual((await fs.readdir(app)).sort(),[...Object.keys(before),'dur.graphlock'].sort());assert.equal(await fs.readFile(file,'utf8'),raw);
 }finally{await fs.rm(root,{recursive:true,force:true});}
});
