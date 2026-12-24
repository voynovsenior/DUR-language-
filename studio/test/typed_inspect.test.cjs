'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const sync=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const core=require('../core.cjs');
const {createInspectPanel}=require('../inspect_panel.js');
const modes=['ir','arm64-macos','arm64-linux','x86_64-linux'];
const triple={'arm64-macos':'arm64-apple-macosx11.0.0','arm64-linux':'aarch64-unknown-linux-gnu','x86_64-linux':'x86_64-unknown-linux-gnu'};
const header=m=>m==='ir'?'DURIR 8 i64-bool-checked\n':'; DUR Genesis Turbo IR8 typed v1\nsource_filename = "genesis_typed"\ntarget triple = "'+triple[m]+'"\n';
const code='bool gate(bool b){return !b;} int main(){if(gate(false)){return 42;}else{return 0;}}';
async function temp(t){const d=await fs.mkdtemp(path.join(os.tmpdir(),'studio-inspect-test-'));t.after(()=>fs.rm(d,{recursive:true,force:true}));return await fs.realpath(d);}
test('strict inspection-only enums and UTF-8 byte limit before subprocess',async()=>{
  for(const k of ['typed:ir','ir --out a','arm64-apple-macosx11.0.0','aarch64','run','shell',null,{}])await assert.rejects(()=>core.inspectTyped('unused',k,code));
  await assert.rejects(()=>core.inspectTyped('unused','ir','ё'.repeat(32769)));
  assert.equal((await core.inspectTyped('','ir',code)).ok,false);
});
test('fixed typed argv, exact result, wrong target and partial refusal discarded',{skip:process.platform==='win32'},async t=>{
  const dir=await temp(t),binary=path.join(dir,'fixture'),log=path.join(dir,'log');
  await fs.writeFile(binary,'#!/usr/bin/env node\n'+
    'const fs=require("node:fs"),a=process.argv.slice(2),s=fs.readFileSync(a[2],"utf8");'+
    'fs.appendFileSync('+JSON.stringify(log)+',JSON.stringify({a,s})+"\\n");'+
    'if(s==="REFUSE"){process.stdout.write("partial");process.stderr.write("private/path");process.exit(1);}'+
    'if(s==="WRONG"){process.stdout.write("not an IR header\\n");process.exit(0);}'+
    'if(s==="TOOBIG"){process.stdout.write("x".repeat(262145));process.exit(0);}'+
    'if(s==="WARN"){process.stderr.write("private/path");}'+
    'const h='+JSON.stringify(Object.fromEntries(modes.map(m=>[m,header(m)])))+';process.stdout.write(h[a[1]==="ir"?"ir":a[4]]);\n',{mode:0o700});
  for(const m of modes){const r=await core.inspectTyped(binary,m,code);assert.equal(r.ok,true,r.stderr);assert.equal(r.stdout,header(m));}
  for(const text of ['REFUSE','WRONG','TOOBIG','WARN']){
    const r=await core.inspectTyped(binary,'ir',text);assert.equal(r.ok,false);assert.equal(r.stdout,'');assert.ok(!r.stderr.includes('private/path'));
  }
  const r=(await fs.readFile(log,'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(r.length,8);
  for(let i=0;i<4;i++){const m=modes[i],a=r[i];assert.deepEqual([a.a[0],a.a[1],path.basename(a.a[2]),...a.a.slice(3)],
    m==='ir'?['typed','ir','buffer.dur']:['typed','llvm','buffer.dur','--target',m]);assert.equal(a.s,code);await assert.rejects(fs.stat(path.dirname(a.a[2])));}
});
test('preload permits only fixed mode/source text arguments',()=>{
  let publicApi;const calls=[];
  vm.runInNewContext(sync.readFileSync(path.join(__dirname,'../preload.cjs'),'utf8'),{require:name=>{
    assert.equal(name,'electron');return {contextBridge:{exposeInMainWorld:(_name,api)=>{publicApi=api;}},ipcRenderer:{invoke:(...args)=>{calls.push(args);}}};
  }});
  publicApi.inspectTyped('ir',code);publicApi.inspectTyped('arm64-linux',code);
  for(const args of [[],['ir',code,'/tmp/output'],['ir',{}],['llvm',code],['arm64-linux --out x',code]])assert.throws(()=>publicApi.inspectTyped(...args));
  assert.deepEqual(calls,[['dur:inspectTyped','ir',code],['dur:inspectTyped','arm64-linux',code]]);
});
test('inspection panel read-only explicit snapshots and stale results discarded',async()=>{
  const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){},replaceChildren(...children){this.children=children;}});
  const obj=Object.fromEntries(['panel','toggle','mode','start','save','status','output','spanSelect','jump','spanHint'].map(n=>[n,make()]));
  obj.mode.value='ir';let doc={name:'main.dur',text:code},resolve;const calls=[];
  const panel=createInspectPanel({...obj,document:{createElement:()=>make()},selectRange:()=>true,getActive:()=>doc,api:{invalidateInspection:()=>Promise.resolve(),inspectTyped:(...args)=>{calls.push(args);return new Promise(r=>{resolve=r;});}}});
  const good={ok:true,mode:'ir',stdout:header('ir')+'fn gate\n',stderr:'',elapsed:0,receipt:'12345678-1234-1234-1234-123456789abc'};
  panel.open();assert.equal(calls.length,0);let run=panel.run();assert.deepEqual(calls,[['ir',code]]);
  resolve(good);await run;assert.equal(obj.output.textContent,good.stdout);assert.equal(doc.text,code);
  obj.mode.value='arm64-macos';obj.mode.onchange();assert.equal(obj.output.textContent,'');
  run=panel.run();resolve({...good,mode:'arm64-macos',stdout:header('arm64-macos')});await run;assert.equal(obj.status.className,'ok');
  run=panel.run();doc.text='changed';panel.invalidate();resolve({...good,mode:'arm64-macos',stdout:header('arm64-macos')});await run;assert.equal(obj.output.textContent,'');
  doc={name:'main.dur',text:code};obj.mode.value='ir';obj.mode.onchange();run=panel.run();panel.close();resolve(good);await run;assert.equal(obj.output.textContent,'');
  panel.open();run=panel.run();resolve({...good,mode:'x86_64-linux'});await run;assert.equal(obj.status.className,'error');
  assert.equal(doc.text,code);
});
test('real IR8 and LLVM inspection matches direct CLI on all target triples',{skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const binary=path.resolve(process.env.DUR_GENESIS_PATH),dir=await temp(t),source=path.join(dir,'source.dur');await fs.writeFile(source,code);
  for(const m of modes){
    const args=m==='ir'?['typed','ir',source]:['typed','llvm',source,'--target',m];
    const expected=execFileSync(binary,args,{encoding:'utf8',shell:false});
    const result=await core.inspectTyped(binary,m,code);
    assert.equal(result.ok,true,result.stderr);assert.equal(result.stdout,expected);
    assert.ok(result.stdout.startsWith(header(m)));
    const wrong=await core.inspectTyped(binary,m,'int main(){return unknown;}');
    assert.equal(wrong.ok,false);assert.equal(wrong.stdout,'');
  }
  assert.equal(await fs.readFile(source,'utf8'),code);
});
