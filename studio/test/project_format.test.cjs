'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const core=require('../core.cjs'),{createDpmPanel}=require('../dpm_panel.js');
const {createHash}=require('node:crypto'),sha=x=>createHash('sha256').update(x).digest('hex');
const manifest=(v,extras='')=>'DURPROJECT '+v+'\nname fmt-demo\nversion 1.0.0\nprofile typed\nentry main.dur\n'+extras;
test('real DPM format layout-only clean/unresolved, stale lock ignored, exact source hashes and no write; invalid manifest refused',{skip:!process.env.DUR_GENESIS_PATH},async t=>{
 const b=process.env.DUR_GENESIS_PATH,root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-format-test-')));t.after(()=>fs.rm(root,{recursive:true,force:true}));
 const file=path.join(root,'main.dur'),m=path.join(root,'dur.project');await fs.writeFile(m,manifest(2));await fs.writeFile(file,'int main() {\n    return unresolved;\n}\n');
 const clean=await core.runProjectFormat(b,root);assert.equal(clean.ok,true,JSON.stringify(clean));assert.equal(clean.status,'clean');assert.equal(clean.report.type_checked,false);assert.equal(clean.report.lock_checked,false);assert.equal(clean.report.wrote_files,false);assert.deepEqual((await fs.readdir(root)).sort(),['dur.project','main.dur']);
 const dirty='  int main() {\n\treturn 42;   \n    }\n',aux='int auxiliary() { return 3; }\n',lock='stale lock ignored';
 await fs.writeFile(m,manifest(3,'module alpha.dur\n'));await fs.writeFile(file,dirty);await fs.writeFile(path.join(root,'alpha.dur'),aux);await fs.writeFile(path.join(root,'dur.lock'),lock);await fs.writeFile(path.join(root,'ignored.dur'),Buffer.from([255]));
 const needed=await core.runProjectFormat(b,root);assert.equal(needed.status,'format_needed',JSON.stringify(needed));assert.equal(needed.ok,false);assert.equal(needed.report.clean,false);
 assert.deepEqual(needed.report.sources.map(x=>[x.file,x.status,x.source_sha256]),[['main.dur','format_needed',sha(dirty)],['alpha.dur','clean',sha(aux)]]);
 assert.notEqual(needed.report.sources[0].source_sha256,needed.report.sources[0].formatted_sha256);
 assert.equal(await fs.readFile(file,'utf8'),dirty);assert.equal(await fs.readFile(path.join(root,'alpha.dur'),'utf8'),aux);assert.equal(await fs.readFile(path.join(root,'dur.lock'),'utf8'),lock);assert.deepEqual(await fs.readFile(path.join(root,'ignored.dur')),Buffer.from([255]));
 assert.deepEqual((await fs.readdir(root)).sort(),['alpha.dur','dur.lock','dur.project','ignored.dur','main.dur']);
 assert.equal((await core.runProjectFormat(b,root,()=>false)).status,'error');
 await fs.writeFile(m,manifest(3,'module ../outside.dur\n'));const bad=await core.runProjectFormat(b,root);assert.equal(bad.status,'error');assert.equal(bad.report,null);
});
test('format receipt rejects false scope, inconsistent clean/hash/status, wrong source order or identity',()=>{
 const original='a'.repeat(64),proposed='b'.repeat(64),expected={project:'fmt-demo',version:'1.0.0',manifest_format:2,manifest_sha256:'c'.repeat(64),sources:[{file:'main.dur',source_sha256:original}]};
 const valid={profile:'genesis-typed-project-fmt-check-v1',project:expected.project,version:expected.version,manifest_format:2,manifest_sha256:expected.manifest_sha256,clean:false,sources:[{file:'main.dur',status:'format_needed',source_sha256:original,formatted_sha256:proposed}],scope:'layout-only',lock_checked:false,type_checked:false,wrote_files:false};
 const check=(v,code=1)=>core.validateProjectFormat(JSON.stringify(v)+'\n',code,expected);
 assert.equal(check(valid).clean,false);assert.throws(()=>check({...valid,wrote_files:true}));assert.throws(()=>check({...valid,lock_checked:true}));assert.throws(()=>check({...valid,type_checked:true}));assert.throws(()=>check({...valid,scope:'machine verified'}));assert.throws(()=>check(valid,0));assert.throws(()=>check({...valid,sources:[{...valid.sources[0],source_sha256:proposed}]}));assert.throws(()=>check({...valid,sources:[{...valid.sources[0],formatted_sha256:original}]}));assert.throws(()=>check({...valid,sources:[{...valid.sources[0],file:'../main.dur'}]}));
});
