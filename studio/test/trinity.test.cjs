'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const core=require('../trinity_core.cjs'),{createTrinityPanel}=require('../trinity_panel.js');
const source='int add(int a,int b){return a+b;} int main(){return add(40,2);}';
const vectors=Buffer.from('DURVECTORS 1\nmain\nadd 40 2\nadd 9223372036854775807 1\n');
test('canonical bounded vectors reject malformed framing, numbers and oversized suites',()=>{
  assert.deepEqual(core.validateVectors(vectors),['main','add','add']);
  for(const s of ['DURVECTORS 1\nmain -0\n','DURVECTORS 1\nmain +1\n','DURVECTORS 1\nmain  1\n','DURVECTORS 1\nmain 9223372036854775808\n','DURVECTORS 1\nmain','DURVECTORS 1\n\n','DURVECTORS 1\n'+'main\n'.repeat(65)])assert.throws(()=>core.validateVectors(Buffer.from(s)));
});
test('actual native Trinity source/vectors/pin; VM and Node values and arithmetic trap, wrong pin refusal; Windows explicit unsupported',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
 const node=await fs.realpath(process.execPath),pin=core.sha(await fs.readFile(node)),bin=path.resolve(process.env.DUR_GENESIS_PATH);
 const call=(p=pin)=>core.runTrinity(bin,source,vectors,node,p,()=>true);
 const r=await call();
 if(process.platform==='win32'){assert.equal(r.ok,false);assert.match(r.message,/Windows/);return;}
 assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.report.status,'MATCHED_TESTS',JSON.stringify(r.report));assert.equal(r.report.proof,false);assert.equal(r.report.matched,3);
 assert.deepEqual(r.report.observations.map(x=>x.vm),[['i64','42'],['i64','42'],['trap','overflow']]);assert.deepEqual(r.report.observations.map(x=>x.vm),r.report.observations.map(x=>x.node));
 const refusal=await call('0'.repeat(64));assert.equal(refusal.ok,true,JSON.stringify(refusal));assert.equal(refusal.report.status,'UNSUPPORTED');assert.equal(refusal.report.observations.length,0);
 const parse=(v,code=0)=>core.validateReport(JSON.stringify(v),code,Buffer.from(source),vectors,pin);
 assert.throws(()=>parse({...r.report,proof:true}));assert.throws(()=>parse({...r.report,node_sha256:'0'.repeat(64)}));assert.throws(()=>parse({...r.report,matched:2}));assert.throws(()=>parse(r.report,1));
 const mutated=structuredClone(r.report);mutated.observations[0].node=['i64','41'];assert.throws(()=>parse(mutated));
 mutated.status='FAILED';mutated.matched=2;mutated.mismatches=[mutated.observations[0]];
 assert.equal(parse(mutated,1).status,'FAILED'); // schema validation fixture, not runtime evidence
 assert.equal((await core.runTrinity(bin,source,vectors,node,pin,()=>false)).ok,false);
});
test('renderer explicit launch, independent pin, stale clearing, unsupported platform',async()=>{
 const make=()=>({value:'',children:[],textContent:'',addEventListener(k,f){this[k]=f;},setAttribute(){},append(...x){this.children.push(...x);},replaceChildren(){this.children=[];}});
 const [panel,toggle,vectorsPick,nodePick,vectorsName,nodeName,pin,run,status,results]=Array.from({length:10},make);
 let supported=true,calls=0,resolve,active={name:'main.dur',text:source};
 const c=createTrinityPanel({api:{trinitySupported:async()=>supported,pickTrinity:async k=>({selected:true,name:k}),invalidateTrinity(){},runTrinity(){calls++;return new Promise(r=>resolve=r);}},panel,toggle,vectorsPick,nodePick,vectorsName,nodeName,pin,run,status,results,getActive:()=>active,doc:{createElement:()=>make()}});
 await c.open();assert.equal(calls,0);await vectorsPick.onclick();await nodePick.onclick();assert.equal(pin.value,'');assert.equal(run.disabled,true);pin.value='a'.repeat(64);pin.input();assert.equal(run.disabled,false);
 const p=run.onclick();assert.equal(calls,1);active.text='int main(){return 0;}';c.invalidate();resolve({ok:true,report:{profile:'genesis-trinity-native-js-v1',proof:false,status:'MATCHED_TESTS',matched:3,vector_count:3}});await p;assert.equal(results.children.length,0);
 c.close();supported=false;await c.open();assert.equal(run.disabled,true);assert.match(status.textContent,/недоступна/);
});
