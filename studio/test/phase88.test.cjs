'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFileSync}=require('node:child_process'),{createHash}=require('node:crypto');
const {importCppProject,parseManifest}=require('../project_import_core.cjs'),{identity}=require('../registry_core.cjs');
const sha=x=>createHash('sha256').update(x).digest('hex');
const bin=process.env.DUR_PHASE88_CPP_CLI||process.env.DUR_GENESIS_PATH;
test('C++17 project canonical pinned header and source-only locked import',{skip:!bin},async t=>{
 const d=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'studio-phase88-')));t.after(()=>fs.rm(d,{recursive:true,force:true}));
 const src=path.join(d,'src'),out=path.join(d,'out');await fs.mkdir(src);await fs.mkdir(out);
 const header='#ifndef DURPROJECT_HPP\n#define DURPROJECT_HPP\n#include <cstdint>\nnamespace dur_source {\nstd::int64_t answer();\nstd::int64_t main();\n}\n#endif\n',main='#include "durproject.hpp"\nnamespace dur_source {\nstd::int64_t main() { return answer(); }\n}\n',lib='#include "durproject.hpp"\nnamespace dur_source {\nstd::int64_t answer() { return std::int64_t{42}; }\n}\n',manifest='CPPSOURCEPROJECT 1\nname demo\nversion 0.1.0\nnamespace dur_source\nheader durproject.hpp '+sha(header)+'\nentry lib.cpp '+sha(main)+'\nmodule unit.cpp '+sha(lib)+'\n';
 const files=[['cpp.import',manifest],['durproject.hpp',header],['lib.cpp',main],['unit.cpp',lib]];for(const [n,s] of files)await fs.writeFile(path.join(src,n),s);
 const pin=sha(manifest),root=await identity(src,'root'),parent=await identity(out,'root');
 const parsed=parseManifest(manifest,'cpp');assert.equal(parsed.files.length,2);assert.equal(parsed.sourceHeader.source_sha256,sha(header));assert.throws(()=>parseManifest(manifest.replace('durproject.hpp','wrong.hpp'),'cpp'));
 const r=await importCppProject(bin,root,parent,'converted',pin,()=>true);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.executed,false);assert.equal(r.report.proof,false);assert.equal(r.report.source_header_sha256,sha(header));assert.equal(r.report.source_units.length,2);
 const vm=JSON.parse(execFileSync(bin,['typed','run',path.join(out,'converted','project.durir')],{encoding:'utf8'}));assert.equal(vm.value.int,'42');
 assert.equal((await importCppProject(bin,root,parent,'converted',pin,()=>true)).ok,false);
 assert.equal((await importCppProject(bin,root,parent,'wrong','0'.repeat(64),()=>true)).ok,false);
 assert.equal((await importCppProject(bin,root,parent,'cancel',pin,()=>false)).ok,false);
 assert.deepEqual(await fs.readdir(out),['converted']);for(const [n,s] of files)assert.equal(await fs.readFile(path.join(src,n),'utf8'),s);
 // Separate explicit execution of this known, own test fixture only, outside importer.
 if(process.env.DUR_CXX_PATH&&process.platform==='linux'){
  const cxx=process.env.DUR_CXX_PATH,driver=path.join(d,'driver.cpp'),native=path.join(d,'native');await fs.writeFile(driver,'#include "durproject.hpp"\n#include <iostream>\nint main() { std::cout << dur_source::main() << "\\n"; }\n');
  const args=['-std=c++17','-Wall','-Wextra','-pedantic-errors','-I',src];for(const unit of ['lib','unit'])execFileSync(cxx,[...args,'-c',path.join(src,unit+'.cpp'),'-o',path.join(d,unit+'.o')]);execFileSync(cxx,[...args,driver,path.join(d,'lib.o'),path.join(d,'unit.o'),'-o',native]);assert.equal(execFileSync(native,[],{encoding:'utf8'}),'42\n');
 }
});
