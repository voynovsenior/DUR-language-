'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createDpmPanel}=require('../dpm_panel.js');

class Element {
  constructor(tag='div'){this.tag=tag;this.children=[];this.attrs={};this.textContent='';this.className='';this.disabled=false;this.hidden=false;}
  set innerHTML(_){throw new Error('injected HTML forbidden');}
  setAttribute(key,value){this.attrs[key]=value;}
  append(...elements){this.children.push(...elements);}
  replaceChildren(...elements){this.children=elements;}
}
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
function fixture(){
  const nodes=Object.fromEntries(['panel','toggle','pick','run','selectedLabel','status','results'].map(key=>[key,new Element()]));
  nodes.panel.hidden=true;
  const calls=[],picker=[],runs=[];
  const api={
    pickTestProject(...args){calls.push(['pick',args]);const d=deferred();picker.push(d);return d.promise;},
    testProject(...args){calls.push(['test',args]);const d=deferred();runs.push(d);return d.promise;}
  };
  const controller=createDpmPanel({api,...nodes,document:{createElement:tag=>new Element(tag)}});
  return {controller,...nodes,calls,picker,runs};
}
const report=(failed=false)=>({ok:!failed,status:failed?'failed':'passed',stderr:'',elapsed:2,report:{
  profile:'genesis-project-test-v1',project:'<project>',version:'0.1.0',
  status:failed?'failed':'passed',total:failed?3:1,passed:1,failed:failed?2:0,max_tests:32,fuel_per_test:100,fuel_used:failed?11:1,
  tests:failed?[
    {name:'test_ok',status:'passed',outcome:'returned',value:'0',fuel_used:1},
    {name:'test_value',status:'failed',outcome:'returned',value:'-9223372036854775808',fuel_used:4},
    {name:'test_trap',status:'failed',outcome:'trapped',trap:{kind:'division_by_zero',function:'helper',pc:2,span:[10,14]},fuel_used:6}
  ]:[{name:'test_<script>',status:'passed',outcome:'returned',value:'0',fuel_used:1}]
}});
async function choose(f,name='test-project'){
  const pending=f.pick.onclick();
  assert.equal(f.pick.disabled,true);assert.equal(f.run.disabled,true);
  f.picker.at(-1).resolve(name===null?{selected:false}:{selected:true,name});
  await pending;
}
async function run(f,result){
  const pending=f.run.onclick();
  assert.equal(f.pick.disabled,true);assert.equal(f.run.disabled,true);
  f.runs.at(-1).resolve(result);
  await pending;
}
function text(node){return [node.textContent,...node.children.map(text)].join(' ');}

test('actual renderer markup wires local DPM controls and loads CSP-compatible script',()=>{
  const html=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8');
  const js=fs.readFileSync(path.join(__dirname,'../renderer.js'),'utf8');
  for(const id of ['dpmToggle','dpmPanel','dpmPick','dpmRun','dpmSelected','dpmStatus','dpmResults'])
    assert.match(html,new RegExp('id="'+id+'"'));
  assert.ok(html.indexOf('src="dpm_panel.js"')<html.indexOf('src="renderer.js"'));
  assert.match(html,/id="dpmPanel" hidden/);
  assert.match(html,/id="dpmRun"[^>]* disabled/);
  assert.match(js,/window\.createDpmPanel\(/);
  assert.match(js,/dpm\.setDirty\(d\)/);
  assert.match(js,/if\(morphOpen\)setMorph\(false\)/);
  assert.match(js,/if\(!morphOpen&&dpmOpen\)\{dpmOpen=false;dpm\.close\(\);\}/);
});
test('picker and explicit execution are single-flight with zero-argument API calls',async()=>{
  const f=fixture();assert.equal(f.run.disabled,true);assert.equal(f.pick.disabled,true);
  f.controller.open();assert.equal(f.panel.hidden,false);assert.equal(f.pick.disabled,false);assert.equal(f.run.disabled,true);
  await f.run.onclick();assert.deepEqual(f.calls,[]);
  await choose(f,'<b>project</b>');assert.equal(f.selectedLabel.textContent,'<b>project</b>');assert.equal(f.run.disabled,false);
  assert.deepEqual(f.calls,[['pick',[]]]);
  const pending=f.run.onclick();assert.equal(f.panel.attrs['aria-busy'],'true');
  await f.run.onclick();await f.pick.onclick();assert.equal(f.calls.length,2);
  f.runs[0].resolve(report());await pending;
  assert.equal(f.status.className,'ok');assert.match(f.status.textContent,/1\/1/);assert.match(text(f.results),/<script>/);
  assert.equal(f.results.children.length,2);assert.equal(f.panel.attrs['aria-busy'],'false');
  assert.deepEqual(f.calls,[['pick',[]],['test',[]]]);
});
test('failed suite renders every test, signed decimal value, trap and per-test fuel',async()=>{
  const f=fixture();f.controller.open();await choose(f);await run(f,report(true));
  assert.equal(f.status.className,'error');assert.match(f.status.textContent,/1\/3.*fuel 11/);
  assert.equal(f.results.children.length,4);
  const all=text(f.results);
  assert.match(all,/test_ok.*ПРОЙДЕН.*Значение: 0.*fuel 1/);
  assert.match(all,/test_value.*НЕ ПРОЙДЕН.*-9223372036854775808.*fuel 4/);
  assert.match(all,/test_trap.*НЕ ПРОЙДЕН.*division_by_zero.*helper.*pc 2.*fuel 6/);
});
test('picker cancellation clears previously displayed results and prevents execution',async()=>{
  const f=fixture();f.controller.open();await choose(f);await run(f,report());assert.ok(f.results.children.length);
  const pending=f.pick.onclick();assert.equal(f.results.children.length,0);assert.equal(f.selectedLabel.textContent,'Проект не выбран');
  f.picker.at(-1).resolve({selected:false});await pending;
  assert.match(f.status.textContent,/отменён/);assert.equal(f.run.disabled,true);
  await f.run.onclick();assert.equal(f.calls.length,3);
});
test('close and reopen while test pending never presents stale report or starts new work',async()=>{
  const f=fixture();f.controller.open();await choose(f);const pending=f.run.onclick();
  f.controller.close();assert.equal(f.panel.hidden,true);assert.equal(f.results.children.length,0);
  f.controller.open();assert.equal(f.pick.disabled,true);assert.equal(f.run.disabled,true);
  await f.pick.onclick();assert.equal(f.calls.length,2);
  f.runs[0].resolve(report());await pending;
  assert.equal(f.results.children.length,0);assert.equal(f.selectedLabel.textContent,'Проект не выбран');assert.equal(f.pick.disabled,false);assert.equal(f.run.disabled,true);
});
test('closing during picker and dirty changes invalidate pending or previous result',async()=>{
  const f=fixture();f.controller.open();const choosing=f.pick.onclick();f.controller.close();f.controller.open();
  f.picker[0].resolve({selected:true,name:'stale'});await choosing;
  assert.equal(f.selectedLabel.textContent,'Проект не выбран');assert.equal(f.run.disabled,true);
  await choose(f);await run(f,report());
  f.controller.setDirty(true);assert.equal(f.results.children.length,0);assert.equal(f.run.disabled,true);assert.match(f.status.textContent,/несохранённые/);
  f.controller.setDirty(false);assert.equal(f.run.disabled,false);
  const pending=f.run.onclick();f.controller.setDirty(true);f.runs.at(-1).resolve(report());await pending;
  assert.equal(f.results.children.length,0);assert.equal(f.run.disabled,true);
});
test('infrastructure errors and inconsistent reports never present success or old rows',async()=>{
  const f=fixture();f.controller.open();await choose(f);await run(f,report());
  await run(f,{ok:false,status:'error',report:null,stderr:'<script>error</script>',elapsed:0});
  assert.equal(f.results.children.length,0);assert.equal(f.status.className,'error');assert.match(f.status.textContent,/<script>/);
  const invalid=report();invalid.report.tests[0].value='1';
  await run(f,invalid);assert.equal(f.status.className,'error');assert.equal(f.results.children.length,0);
  const pending=f.pick.onclick();f.picker.at(-1).reject(new Error('picker failed'));await pending;
  assert.equal(f.run.disabled,true);assert.match(f.status.textContent,/picker failed/);
});
