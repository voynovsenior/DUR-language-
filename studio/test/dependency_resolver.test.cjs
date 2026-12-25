'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {canonical,parseRequirements,parseCatalog,resolveRequirements,resolutionAction}=require('../dependency_core.cjs'),{identity}=require('../registry_core.cjs');
const bin=process.env.DUR_GENESIS_PATH,hash=b=>createHash('sha256').update(b).digest('hex');
test('strict numeric range and canonical catalog selection, no arbitrary ties',()=>{
 const rows=[['a','1.2.9','a'.repeat(64)],['a','1.2.10','b'.repeat(64)],['a','1.10.0','c'.repeat(64)]],raw='DURREGISTRY 1\n'+rows.map(x=>'package '+x.join(' ')+'\n').join('');
 assert.deepEqual(parseCatalog(raw),rows);assert.deepEqual(resolveRequirements(parseRequirements('a >=1.0.0,<2.0.0'),rows),[rows[2]]);assert.deepEqual(resolveRequirements(parseRequirements('a =1.2.10'),rows),[rows[1]]);
 for(const s of ['a ^1.0.0','a >=1.0.0,<1.0.0','a >=2.0.0,<1.0.0','a =01.0.0','a =1.0.0\na =2.0.0','a =4294967296.0.0','a =1.0.0-beta','a  =1.0.0'])assert.throws(()=>parseRequirements(s));
 assert.throws(()=>parseCatalog(raw+'package a 1.10.0 '+'d'.repeat(64)+'\n'));assert.throws(()=>resolveRequirements(parseRequirements('a =3.0.0'),rows));assert.throws(()=>parseCatalog('DURREGISTRY 1\n'+rows.slice().reverse().map(x=>'package '+x.join(' ')+'\n').join('')));
});
test('real local numeric resolver, independent full-catalog pin, no writes and unrelated addition invalidates pin',{skip:!bin},async()=>{
 const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-deps-resolver-'))),app=path.join(root,'app'),reg=path.join(root,'registry');
 try{await fs.mkdir(reg);const cli=(...a)=>execFileSync(bin,a,{encoding:'utf8'});async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),`DURPROJECT 2\nname ${name}\nversion ${v}\nprofile typed\nentry main.dur\n`);await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
 async function pack(folder,name,v){const lock=await create(folder,name,v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),pin=hash(raw);await fs.writeFile(path.join(reg,pin+'.durpkg'),raw);return [name,v,pin];}
 const pin=await create(app,'app','1.0.0'),v9=await pack(path.join(root,'v9'),'pkg','1.2.9'),v10=await pack(path.join(root,'v10'),'pkg','1.2.10'),high=await pack(path.join(root,'high'),'pkg','1.10.0'),registry=await identity(reg,'root');
 await fs.writeFile(path.join(app,'dur.deps'),'old');await fs.writeFile(path.join(app,'dur.deps.next'),'candidate');const before=Object.fromEntries(await Promise.all((await fs.readdir(app)).map(async f=>[f,await fs.readFile(path.join(app,f))])));
 const actualCatalog='DURREGISTRY 1\n'+[v9,v10,high].map(x=>'package '+x.join(' ')+'\n').join(''),trusted=hash(actualCatalog),invoke=(mode,catalogPin='',req='',current=async()=>true)=>resolutionAction(bin,app,registry,mode,pin,'100',catalogPin,req,current);
 const local=await invoke('catalog');assert.equal(local.ok,true,JSON.stringify(local));assert.equal(local.report.canonical,actualCatalog);assert.equal(local.report.signature_verified,false);
 const resolved=await invoke('resolve',trusted,'pkg >=1.0.0,<2.0.0');assert.equal(resolved.ok,true,JSON.stringify(resolved));assert.equal(resolved.report.canonical,canonical(pin,[high]));assert.equal(resolved.report.wrote_files,false);assert.equal(resolved.report.executed,false);
 assert.equal((await invoke('resolve',trusted,'pkg =1.2.10')).report.canonical,canonical(pin,[v10]));assert.equal((await invoke('resolve','0'.repeat(64),'pkg =1.2.10')).ok,false);assert.equal((await invoke('resolve',trusted,'pkg =3.0.0')).ok,false);assert.equal((await invoke('resolve',trusted,'pkg =1.2.10',async()=>false)).ok,false);
 await pack(path.join(root,'unrelated'),'other','1.0.0');assert.equal((await invoke('resolve',trusted,'pkg =1.2.10')).ok,false);
 for(const [f,v] of Object.entries(before))assert.deepEqual(await fs.readFile(path.join(app,f)),v);assert.deepEqual((await fs.readdir(app)).sort(),Object.keys(before).sort());
 }finally{await fs.rm(root,{recursive:true,force:true});}
});
