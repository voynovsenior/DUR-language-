'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {pickerFixtureDir}=require('../smoke_temp.cjs');
test('synthetic picker on an aliased OS temp directory supplies a canonical file path',async t=>{
  const root=await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()),'dur-fixture-test-'));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const physical=path.join(root,'physical'),alias=path.join(root,'alias');
  await fs.mkdir(physical);await fs.symlink(physical,alias,process.platform==='win32'?'junction':'dir');
  const raw=await fs.mkdtemp(path.join(alias,'old-')), old=path.join(raw,'project.durpkg');
  await fs.writeFile(old,'old');assert.notEqual(await fs.realpath(old),old);
  const fixed=await pickerFixtureDir('studio-package-smoke-',alias),picked=path.join(fixed,'project.durpkg');
  await fs.writeFile(picked,'new');assert.equal(await fs.realpath(picked),picked);
  assert.equal(path.dirname(fixed),physical);
  await assert.rejects(pickerFixtureDir('../escape-',alias));
});
