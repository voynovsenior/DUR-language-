'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const sync=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const core=require('../core.cjs');
const {createInspectPanel}=require('../inspect_panel.js');
const wire='DURIR 8 i64-bool-checked\nfn main 0 1 i64\nconst 42\nret\nend\n';
const llvm='; DUR Genesis Turbo IR8 typed v1\nsource_filename = "genesis_typed"\ntarget triple = "aarch64-unknown-linux-gnu"\n';
const token='12345678-1234-1234-1234-123456789abc';
async function temp(t){const d=await fs.mkdtemp(path.join(os.tmpdir(),'studio-inspect-save-test-'));t.after(()=>fs.rm(d,{recursive:true,force:true}));return await fs.realpath(d);}
test('exclusive Save As writes exact bytes, never clobbers, cleans own temp, checks suffix',async t=>{
  const dir=await temp(t),first=path.join(dir,'module.durir'),second=path.join(dir,'module');
  assert.equal((await core.saveInspectionOutput(first,'ir',wire,()=>true)).status,'saved');
  assert.deepEqual(await fs.readFile(first),Buffer.from(wire));
  const collision=await core.saveInspectionOutput(first,'ir',wire.replace('42','7'),()=>true);
  assert.equal(collision.status,'error');assert.equal(await fs.readFile(first,'utf8'),wire);
  assert.equal((await core.saveInspectionOutput(second,'arm64-linux',llvm,()=>true)).name,'module.ll');
  assert.equal(await fs.readFile(second+'.ll','utf8'),llvm);
  assert.equal((await core.saveInspectionOutput(path.join(dir,'bad.dur'),'ir',wire,()=>true)).ok,false);
  assert.deepEqual((await fs.readdir(dir)).sort(),['module.durir','module.ll']);
});
test('stale save refuses before staging or immediately before publishing; competing saves no clobber',async t=>{
  const dir=await temp(t),filename=path.join(dir,'output.durir');
  let calls=0;
  assert.equal((await core.saveInspectionOutput(filename,'ir',wire,()=>++calls===1)).ok,false);
  assert.equal(calls,2);assert.deepEqual(await fs.readdir(dir),[]);
  assert.equal((await core.saveInspectionOutput(filename,'ir',wire,()=>false)).ok,false);
  const a=wire,b=wire.replace('42','7');
  const results=await Promise.all([core.saveInspectionOutput(filename,'ir',a,()=>true),core.saveInspectionOutput(filename,'ir',b,()=>true)]);
  assert.equal(results.filter(r=>r.ok).length,1);assert.equal(await fs.readFile(filename,'utf8'),results[0].ok?a:b);
  assert.deepEqual(await fs.readdir(dir),['output.durir']);
});
test('existing symlink and unsupported output refused, no hidden writes',async t=>{
  const dir=await temp(t),source=path.join(dir,'source.dur'),link=path.join(dir,'link.durir');
  await fs.writeFile(source,'untouched');
  if(process.platform!=='win32'){
    await fs.symlink(source,link);
    assert.equal((await core.saveInspectionOutput(link,'ir',wire,()=>true)).ok,false);
    assert.equal(await fs.readFile(source,'utf8'),'untouched');assert.ok((await fs.lstat(link)).isSymbolicLink());
  }
  for(const [mode,output] of [['ir','not IR'],['ir',wire+'x'.repeat(262145)],['arm64-macos',llvm],['shell',wire]])
    await assert.rejects(()=>core.saveInspectionOutput(path.join(dir,'new.durir'),mode,output,()=>true));
});
test('preload Save As accepts only opaque receipt and zero-arg invalidate',()=>{
  let publicApi;const calls=[];
  vm.runInNewContext(sync.readFileSync(path.join(__dirname,'../preload.cjs'),'utf8'),{require:name=>{
    assert.equal(name,'electron');return {contextBridge:{exposeInMainWorld:(_name,api)=>{publicApi=api;}},ipcRenderer:{invoke:(...args)=>{calls.push(args);}}};
  }});
  publicApi.saveInspection(token);publicApi.invalidateInspection();
  for(const args of [[],[token,'/tmp/out'],['/tmp/out'],[{}]])assert.throws(()=>publicApi.saveInspection(...args));
  assert.throws(()=>publicApi.invalidateInspection(token));
  assert.deepEqual(calls,[['dur:saveInspection',token],['dur:invalidateInspection']]);
});
test('UI save is explicit receipt-only, cancel/collision retain result, edit/close disable stale save',async()=>{
  const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){},replaceChildren(...children){this.children=children;}});
  const obj=Object.fromEntries(['panel','toggle','mode','start','save','status','output','spanSelect','jump','spanHint'].map(n=>[n,make()]));
  obj.mode.value='ir';const doc={name:'main.dur',text:'int main(){return 42;}'},calls=[];
  let resolve,saved;
  const panel=createInspectPanel({...obj,document:{createElement:()=>make()},selectRange:()=>true,getActive:()=>doc,api:{
    invalidateInspection:()=>{calls.push(['invalidate']);return Promise.resolve();},
    inspectTyped:async (...args)=>{calls.push(['inspect',...args]);return {ok:true,mode:'ir',stdout:wire,stderr:'',elapsed:0,receipt:token};},
    saveInspection:(...args)=>{calls.push(['save',...args]);return new Promise(r=>{resolve=r;});}
  }});
  panel.open();assert.equal(obj.save.disabled,true);await panel.saveAs();assert.equal(calls.length,0);
  await panel.run();assert.equal(obj.save.disabled,false);assert.equal(obj.output.textContent,wire);
  saved=panel.saveAs();assert.deepEqual(calls.at(-1),['save',token]);resolve({ok:false,status:'cancelled',message:''});await saved;
  assert.equal(obj.output.textContent,wire);assert.equal(obj.save.disabled,false);
  saved=panel.saveAs();resolve({ok:false,status:'error',message:'Файл уже существует.'});await saved;
  assert.equal(obj.output.textContent,wire);
  saved=panel.saveAs();doc.text='changed';panel.invalidate();resolve({ok:true,status:'saved',name:'module.durir',message:''});await saved;
  assert.equal(obj.output.textContent,'');assert.equal(obj.save.disabled,true);assert.ok(calls.some(c=>c[0]==='invalidate'));
  assert.ok(!obj.status.textContent.includes('Сохранено'));
  panel.close();assert.equal(obj.save.disabled,true);
});
