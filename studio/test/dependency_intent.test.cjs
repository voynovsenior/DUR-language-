'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {parseIntent,applyIntent,canonical,intentAction}=require('../dependency_core.cjs'),{identity}=require('../registry_core.cjs');
const bin=process.env.DUR_GENESIS_PATH,hash=b=>createHash('sha256').update(b).digest('hex');
test('dependency intent exact single add/remove/update tuple refuses ambiguity and no-op',()=>{
 const a='a'.repeat(64),b='b'.repeat(64),base=[['pkg','1.0.0',a]];
 assert.deepEqual(applyIntent(base,'add',parseIntent('add','next 2.0.0 '+b)),[['next','2.0.0',b],...base]);
 assert.deepEqual(applyIntent(base,'remove',parseIntent('remove','pkg 1.0.0 '+a)),[]);
 assert.deepEqual(applyIntent(base,'update',parseIntent('update','pkg 1.0.0 '+a+' 2.0.0 '+b)),[['pkg','2.0.0',b]]);
 for(const [op,text] of [['update','pkg 1.0.0 '+a+' 1.0.0 '+b],['update','pkg 1.0.0 '+a+' 2.0.0 '+a],['add','pkg 01.0.0 '+a],['remove','pkg 1.0.0 '+a+'\n'],['add','pkg  1.0.0 '+a],['remove','con 1.0.0 '+a],['auto','pkg 1.0.0 '+a]])assert.throws(()=>parseIntent(op,text));
 for(const [op,text] of [['add','pkg 2.0.0 '+b],['remove','pkg 2.0.0 '+a],['update','pkg 1.0.0 '+b+' 2.0.0 '+a],['add','next 1.0.0 '+a]])assert.throws(()=>applyIntent(base,op,parseIntent(op,text)));
});
test('real dependency intent plan and explicit reviewed staging; no active writes or clobber, exact package checks',{skip:!bin},async()=>{
 const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-deps-intent-'))),app=path.join(root,'app'),reg=path.join(root,'registry'),next=path.join(app,'dur.deps.next'),active=path.join(app,'dur.deps');
 try{
  await fs.mkdir(reg);const cli=(...a)=>execFileSync(bin,a,{encoding:'utf8'});async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),`DURPROJECT 2\nname ${name}\nversion ${v}\nprofile typed\nentry main.dur\n`);await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
  async function pack(folder,name,v){const lock=await create(folder,name,v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),pin=hash(raw);await fs.writeFile(path.join(reg,pin+'.durpkg'),raw);return [name,v,pin];}
  const pin=await create(app,'app','1.0.0'),old=await pack(path.join(root,'old'),'pkg','1.0.0'),updated=await pack(path.join(root,'updated'),'pkg','2.0.0'),extra=await pack(path.join(root,'extra'),'extra','1.0.0');
  const bytes=Buffer.from(canonical(pin,[old])),dp=hash(bytes);await fs.writeFile(active,bytes);const registry=await identity(reg,'root');
  const before=Object.fromEntries(await Promise.all((await fs.readdir(app)).map(async f=>[f,await fs.readFile(path.join(app,f))])));
  const invoke=(mode,op,text,reviewed='',deps=dp,current=async()=>true)=>intentAction(bin,app,registry,mode,pin,'100',deps,op,text,reviewed,current);
  const op='update',input=old.join(' ')+' '+updated.slice(1).join(' ');
  for(const [action,tuple,expected] of [['add',extra.join(' '),[extra,old]],['remove',old.join(' '),[]],[op,input,[updated]]]){const r=await invoke('plan',action,tuple);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.canonical,canonical(pin,expected));assert.equal(r.report.wrote_files,false);assert.equal(r.report.active_dependencies_changed,false);await assert.rejects(fs.access(next));}
  const r=await invoke('plan',op,input);assert.equal(r.ok,true,JSON.stringify(r));const approved=r.report.proposed_deps_sha256;
  assert.equal((await invoke('stage',op,input,'0'.repeat(64))).ok,false);assert.equal((await invoke('stage',op,input,approved,'0'.repeat(64))).ok,false);assert.equal((await invoke('stage',op,input,approved,dp,async()=>false)).ok,false);await assert.rejects(fs.access(next));
  const staged=await invoke('stage',op,input,approved);assert.equal(staged.ok,true,JSON.stringify(staged));assert.equal(staged.report.file,'dur.deps.next');assert.equal(staged.report.wrote_files,true);assert.equal(staged.report.executed,false);assert.equal(staged.report.active_dependencies_changed,false);assert.equal(await fs.readFile(next,'utf8'),canonical(pin,[updated]));
  assert.equal((await invoke('stage',op,input,approved)).ok,false);assert.equal(await fs.readFile(next,'utf8'),canonical(pin,[updated]));await fs.unlink(next);
  await fs.mkdir(next);assert.equal((await invoke('stage',op,input,approved)).ok,false);assert.equal((await fs.lstat(next)).isDirectory(),true);await fs.rmdir(next);
  await fs.appendFile(path.join(reg,old[2]+'.durpkg'),'bad');assert.equal((await invoke('plan','remove',old.join(' '))).ok,false);assert.equal((await invoke('stage',op,input,approved)).ok,false);await assert.rejects(fs.access(next));
  for(const [f,v] of Object.entries(before))assert.deepEqual(await fs.readFile(path.join(app,f)),v);assert.deepEqual((await fs.readdir(app)).sort(),Object.keys(before).sort());
 }finally{await fs.rm(root,{recursive:true,force:true});}
});
