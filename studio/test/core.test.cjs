'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const core=require('../core.cjs');
test('validates UTF-8 bytes, not JS character count',()=>{core.validateText('ё'.repeat(32768));assert.throws(()=>core.validateText('ё'.repeat(32769)));});
test('project listing ignores symlinks, hidden files, build output; UTF-8 loads safely',async t=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-index-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
  await fs.mkdir(path.join(dir,'src'));await fs.mkdir(path.join(dir,'target'));
  for(const name of ['src/main.dur','target/build.dur','notes.txt','.secret.dur'])await fs.writeFile(path.join(dir,name),core.SAMPLE);
  if(process.platform!=='win32')await fs.symlink(path.join(dir,'src'),path.join(dir,'link'));
  const r=await core.indexProject(dir);assert.deepEqual(r.entries,[path.join('src','main.dur')]);assert.equal(r.truncated,false);
  assert.equal(await core.load(path.join(dir,'src','main.dur')),core.SAMPLE);
  await fs.writeFile(path.join(dir,'bad.dur'),Buffer.from([255]));await assert.rejects(()=>core.load(path.join(dir,'bad.dur')));
});
test('rejects unknown task before launching compiler',async()=>{await assert.rejects(()=>core.execute('unused','shell',''));});
test('real DUR alpha: run example twice, check invalid input, then recover',{skip:!process.env.DUR_COMPILER_PATH},async()=>{
  for(let i=0;i<2;i++){
    const run=await core.execute(process.env.DUR_COMPILER_PATH,'run',core.SAMPLE);
    assert.equal(run.ok,true,run.stderr);assert.equal(run.stdout.trim(),'42');
  }
  const bad=await core.execute(process.env.DUR_COMPILER_PATH,'check','int main(){return unknown;}');
  assert.equal(bad.ok,false);assert.match(bad.stderr,/DUR/i);
  const good=await core.execute(process.env.DUR_COMPILER_PATH,'check',core.SAMPLE);
  assert.equal(good.ok,true,good.stderr);assert.equal(good.stdout.trim(),'OK');
});
