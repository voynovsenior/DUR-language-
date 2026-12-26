'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {importPythonProject,parseManifest}=require('../project_import_core.cjs'),{identity}=require('../registry_core.cjs'),{select,act}=require('../phase80_core.cjs');
const sha=x=>createHash('sha256').update(x).digest('hex');
const pybin=process.env.DUR_PHASE81_PYTHON_CLI||process.env.DUR_GENESIS_PATH,sdkbin=process.env.DUR_PHASE81_SDK_CLI||process.env.DUR_GENESIS_PATH;
async function scratch(t){const d=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-phase81-')));t.after(()=>fs.rm(d,{recursive:true,force:true}));return d;}
test('Python multi-file source manifest and exact non-executing locked import',{skip:!pybin},async t=>{
 const d=await scratch(t),src=path.join(d,'src'),out=path.join(d,'out');await fs.mkdir(src);await fs.mkdir(out);
 const main='from durunitmath import answer\n\ndef main() -> int:\n    return answer()\n',lib='def answer() -> int:\n    return 40 + 2\n',manifest='PYTHONSOURCEPROJECT 1\nname pyproject\nversion 1.0.0\nmodules independent\nentry durmain.py '+sha(main)+'\nmodule durunitmath.py '+sha(lib)+'\n';
 for(const [n,s] of [['durmain.py',main],['durunitmath.py',lib],['python.import',manifest]])await fs.writeFile(path.join(src,n),s);
 const pin=sha(manifest),root=await identity(src,'root'),parent=await identity(out,'root');
 assert.equal(parseManifest(manifest,'python').files.length,2);
 assert.throws(()=>parseManifest(manifest.replace('durmain.py','wrong.py'),'python'));
 const r=await importPythonProject(pybin,root,parent,'converted',pin,()=>true);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.executed,false);assert.equal(r.report.proof,false);assert.equal(r.report.source_units.length,2);
 const vm=JSON.parse(execFileSync(pybin,['typed','run',path.join(out,'converted','project.durir')],{encoding:'utf8'}));assert.equal(vm.value.int,'42');
 assert.equal((await importPythonProject(pybin,root,parent,'converted',pin,()=>true)).ok,false);
 assert.equal((await importPythonProject(pybin,root,parent,'wrong','0'.repeat(64),()=>true)).ok,false);
 assert.equal((await importPythonProject(pybin,root,parent,'cancel',pin,()=>false)).ok,false);
 assert.deepEqual(await fs.readdir(out),['converted']);assert.equal(await fs.readFile(path.join(src,'durmain.py'),'utf8'),main);
});
test('read-only content-addressed registry metadata and independent pinned recheck',{skip:!sdkbin},async t=>{
 const d=await scratch(t),root=path.join(d,'src'),reg=path.join(d,'reg'),meta=path.join(d,'metadata.txt');await fs.mkdir(reg);
 const cli=(...a)=>execFileSync(sdkbin,a,{encoding:'utf8'});cli('typed','new',root);await fs.writeFile(path.join(root,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',root);cli('typed','project','build',root);
 const pin=sha(await fs.readFile(path.join(root,'dur.lock')));cli('typed','project','pack',root,'--lock-sha256',pin,'--budget','65536');
 const pkg=path.join(root,'project.durpkg'),bytes=await fs.readFile(pkg),pp=sha(bytes),rfile=path.join(reg,pp+'.durpkg');await fs.writeFile(rfile,bytes);
 const picks={registry:await select('registry',reg)};
 const r=await act(sdkbin,'registry-metadata',picks,pp,'','65536',()=>true);assert.equal(r.ok,true,JSON.stringify(r));
 const canonical=cli('typed','package','metadata',pkg,'--sha256',pp,'--budget','65536');assert.equal(r.report,canonical);await fs.writeFile(meta,canonical);
 picks.metadata=await select('metadata',meta);const mp=sha(canonical),v=await act(sdkbin,'registry-verify-metadata',picks,pp,mp,'65536',()=>true);assert.equal(v.ok,true,JSON.stringify(v));assert.equal(v.report.canonical_metadata_verified,true);assert.equal(v.report.executed,false);assert.equal(v.report.wrote_files,false);
 assert.equal((await act(sdkbin,'registry-verify-metadata',picks,pp,'0'.repeat(64),'65536',()=>true)).ok,false);
 assert.deepEqual(await fs.readdir(reg),[pp+'.durpkg']);assert.deepEqual(await fs.readFile(rfile),bytes);
});
