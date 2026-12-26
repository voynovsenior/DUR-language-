'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {select,act,validatePython,validateMetadata}=require('../phase80_core.cjs');
const sha=x=>createHash('sha256').update(x).digest('hex');
const pybin=process.env.DUR_PHASE80_PYTHON_CLI||process.env.DUR_GENESIS_PATH, sdkbin=process.env.DUR_PHASE80_SDK_CLI||process.env.DUR_GENESIS_PATH;
async function fixture(t,bin){
 const temp=await fs.mkdtemp(path.join(os.tmpdir(),'studio-phase80-'));t.after(()=>fs.rm(temp,{recursive:true,force:true}));
 const root=path.join(temp,'src'),exported=path.join(temp,'export'),pkg=path.join(root,'project.durpkg'),meta=path.join(temp,'metadata.txt');
 await fs.mkdir(root);await fs.writeFile(path.join(root,'dur.project'),'DURPROJECT 3\nname phase80\nversion 1.0.0\nprofile typed\nentry main.dur\nmodule util.dur\n');
 await fs.writeFile(path.join(root,'main.dur'),'int main(){return square(6)+6;}\n');await fs.writeFile(path.join(root,'util.dur'),'int square(int x){return x*x;}\n');
 const cli=(...a)=>execFileSync(bin,a,{encoding:'utf8'});cli('typed','project','lock',root);cli('typed','project','build',root);
 const pin=sha(await fs.readFile(path.join(root,'dur.lock')));
 return {temp,root,exported,pin,cli,pkg,meta};
}
test('real pinned Python project, finite observations, wrong pin and stale selection refusal',{skip:!pybin||!process.env.DUR_PYTHON_PATH||process.platform!=='linux'},async t=>{
 const {temp,root,exported,pin,cli}=await fixture(t,pybin),v=path.join(temp,'vectors.txt'),python=await fs.realpath(process.env.DUR_PYTHON_PATH);
 cli('typed','project','convert',root,'--to','python','--lock-sha256',pin,'--into',exported);
 const vector=Buffer.from('DURVECTORS 1\nmain\nsquare 6\n');await fs.writeFile(v,vector);
 const picks={project:await select('project',root),exported:await select('exported',exported),vectors:await select('vectors',v),interpreter:await select('interpreter',python)},ip=sha(await fs.readFile(python));
 const r=await act(pybin,'python',picks,pin,ip,'',()=>true);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.status,'MATCHED_TESTS');assert.equal(r.report.matched,2);assert.equal(r.report.observations[0].vm[1],'42');assert.throws(()=>validatePython(JSON.stringify({...r.report,proof:true})+'\n',0,pin,ip,vector));
 const wrong=await act(pybin,'python',picks,pin,'0'.repeat(64),'',()=>true);assert.equal(wrong.ok,true);assert.equal(wrong.report.status,'UNSUPPORTED');assert.equal(wrong.report.interpreter_invoked,false);
 assert.equal((await act(pybin,'python',picks,pin,ip,'',()=>false)).ok,false);
});
test('read-only canonical metadata and independent pinned recheck',{skip:!sdkbin},async t=>{
 const {root,pin,cli,pkg,meta}=await fixture(t,sdkbin);cli('typed','project','pack',root,'--lock-sha256',pin,'--budget','65536');
 const pp=sha(await fs.readFile(pkg)),picks={package:await select('package',pkg)},r=await act(sdkbin,'metadata',picks,pp,'','65536',()=>true);
 assert.equal(r.ok,true,JSON.stringify(r));assert.match(r.report,/^DURPKGMETA 1\n/);await fs.writeFile(meta,r.report);picks.metadata=await select('metadata',meta);const mp=sha(r.report);
 const verified=await act(sdkbin,'verify-metadata',picks,pp,mp,'65536',()=>true);assert.equal(verified.ok,true,JSON.stringify(verified));assert.equal(verified.report.canonical_metadata_verified,true);assert.throws(()=>validateMetadata(JSON.stringify({...verified.report,executed:true})+'\n',pp,mp));
 assert.equal((await act(sdkbin,'verify-metadata',picks,pp,'0'.repeat(64),'65536',()=>true)).ok,false);
});
