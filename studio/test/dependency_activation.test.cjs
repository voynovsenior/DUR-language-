'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {canonical,activationDelta,activationAction}=require('../dependency_core.cjs'),{identity}=require('../registry_core.cjs');
const bin=process.env.DUR_GENESIS_PATH,hash=b=>createHash('sha256').update(b).digest('hex');
test('activation delta exact one add/remove/update only',()=>{
 const a=['a','1.0.0','a'.repeat(64)],b=['b','1.0.0','b'.repeat(64)],c=['a','2.0.0','c'.repeat(64)];
 assert.equal(activationDelta([a],[a,b]).action,'add');assert.equal(activationDelta([a,b],[a]).action,'remove');assert.equal(activationDelta([a],[c]).action,'update');
 for(const [old,next] of [[[a],[a]],[[a],[b]],[[a],[b,c]],[[a],[['a','1.0.0',c[2]]]],[[a],[['a','2.0.0',a[2]]]]])assert.throws(()=>activationDelta(old,next));
});
test('real activation review and separate new project, original and registry unchanged, stale or clobber refused',{skip:!bin},async()=>{
 const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-deps-activate-'))),app=path.join(root,'app'),reg=path.join(root,'registry'),output=path.join(root,'activated');
 try{
  await fs.mkdir(reg);const cli=(...a)=>execFileSync(bin,a,{encoding:'utf8'});async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),`DURPROJECT 2\nname ${name}\nversion ${v}\nprofile typed\nentry main.dur\n`);await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
  async function pack(folder,name,v){const lock=await create(folder,name,v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),pin=hash(raw);await fs.writeFile(path.join(reg,pin+'.durpkg'),raw);return [name,v,pin];}
  const pin=await create(app,'app','1.0.0'),old=await pack(path.join(root,'old'),'pkg','1.0.0'),updated=await pack(path.join(root,'updated'),'pkg','2.0.0');
  const bytes=Buffer.from(canonical(pin,[old])),proposed=Buffer.from(canonical(pin,[updated])),dp=hash(bytes),pp=hash(proposed);await fs.writeFile(path.join(app,'dur.deps'),bytes);await fs.writeFile(path.join(app,'dur.deps.next'),proposed);await fs.writeFile(path.join(app,'project.durir'),'stale artifact must regenerate');await fs.writeFile(path.join(app,'unrelated'),'do not copy');
  const before=Object.fromEntries(await Promise.all((await fs.readdir(app)).map(async f=>[f,await fs.readFile(path.join(app,f))]))),registry=await identity(reg,'root'),parent=await identity(root,'root');
  const registryBefore=Object.fromEntries(await Promise.all((await fs.readdir(reg)).map(async f=>[f,await fs.readFile(path.join(reg,f))])));
  const invoke=(mode,proposedPin=pp,destParent=parent,name=mode==='activate'?'activated':'',current=async()=>true)=>activationAction(bin,app,registry,mode,pin,'100',dp,proposedPin,destParent,name,current);
  const review=await invoke('review');assert.equal(review.ok,true,JSON.stringify(review));assert.equal(review.report.canonical,proposed.toString());assert.equal(review.report.action,'update');assert.equal(review.report.wrote_files,false);await assert.rejects(fs.access(output));
  assert.equal((await invoke('review','0'.repeat(64))).ok,false);assert.equal((await invoke('activate','0'.repeat(64))).ok,false);assert.equal((await invoke('activate',pp,await identity(app,'root'))).ok,false);assert.equal((await invoke('activate',pp,registry)).ok,false);assert.equal((await invoke('activate',pp,parent,'../bad')).ok,false);assert.equal((await invoke('activate',pp,parent,'activated',async()=>false)).ok,false);await assert.rejects(fs.access(output));
  const result=await invoke('activate');assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.report.new_project,true);assert.equal(result.report.original_project_changed,false);assert.equal(result.report.executed,false);assert.equal(result.report.artifact_regenerated,true);assert.deepEqual((await fs.readdir(output)).sort(),['dur.deps','dur.lock','dur.project','main.dur','project.durir']);assert.deepEqual(await fs.readFile(path.join(output,'dur.deps')),proposed);assert.notDeepEqual(await fs.readFile(path.join(output,'project.durir')),before['project.durir']);assert.equal((await invoke('activate')).ok,false);
  for(const [f,v] of Object.entries(before))assert.deepEqual(await fs.readFile(path.join(app,f)),v);assert.deepEqual((await fs.readdir(app)).sort(),Object.keys(before).sort());for(const [f,v] of Object.entries(registryBefore))assert.deepEqual(await fs.readFile(path.join(reg,f)),v);
  await fs.appendFile(path.join(reg,old[2]+'.durpkg'),'bad');assert.equal((await invoke('review')).ok,false);assert.equal((await invoke('activate',pp,parent,'refused')).ok,false);await assert.rejects(fs.access(path.join(root,'refused')));
 }finally{await fs.rm(root,{recursive:true,force:true});}
});
