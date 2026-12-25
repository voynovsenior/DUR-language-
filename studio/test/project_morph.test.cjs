'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {convertProject,validateReport}=require('../project_morph_core.cjs'),{identity}=require('../registry_core.cjs'),{runProjectInventory}=require('../core.cjs');
const bin=process.env.DUR_GENESIS_PATH;
test('actual pinned multideclaration project exports C/Rust with verified sidecars and no overwrite',{skip:!bin},async()=>{
 const t=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-project-morph-'))),root=path.join(t,'input'),dest=path.join(t,'output');
 try{await fs.mkdir(root);await fs.mkdir(dest);await fs.writeFile(path.join(root,'dur.project'),'DURPROJECT 3\nname project-morph\nversion 1.0.0\nprofile typed\nentry main.dur\nmodule util.dur\n');await fs.writeFile(path.join(root,'main.dur'),'int main(){return square(6)+6;}\n');await fs.writeFile(path.join(root,'util.dur'),'int square(int x){return x*x;}\n');
 const cli=(...a)=>execFileSync(bin,a,{encoding:'utf8'});cli('typed','project','lock',root);cli('typed','project','build',root);
 const inv=await runProjectInventory(bin,root);assert.equal(inv.ok,true);const pin=inv.report.lock_sha256,parent=await identity(dest,'root');const snapshot=async()=>Promise.all((await fs.readdir(root)).sort().map(async f=>[f,createHash('sha256').update(await fs.readFile(path.join(root,f))).digest('hex')]));const original=await snapshot();
 for(const target of ['c','rust']){const r=await convertProject(bin,root,parent,target,target,pin,async()=>true);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.sources.length,2);assert.equal(r.report.executed,false);assert.equal(r.report.proof,false);assert.equal(r.report.units.length,2);const output=path.join(dest,target);assert.equal(JSON.parse(await fs.readFile(path.join(output,'morph.json'),'utf8')).lock_sha256,pin);const bad={...r.report,executed:true};assert.throws(()=>validateReport(JSON.stringify(bad)+'\n',inv.report,target,pin));assert.equal((await convertProject(bin,root,parent,target,target,pin,async()=>true)).ok,false);}
 assert.equal((await convertProject(bin,root,parent,'bad','c','0'.repeat(64),async()=>true)).ok,false);assert.equal((await convertProject(bin,root,parent,'cancel','c',pin,async()=>false)).ok,false);assert.deepEqual((await fs.readdir(dest)).sort(),['c','rust']);assert.deepEqual(await snapshot(),original);
 }finally{await fs.rm(t,{recursive:true,force:true});}
});
