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
  const nodes=Object.fromEntries(['panel','toggle','pick','run','documentation','packageControls','packagePick','packageName','packagePin','packageBudget','packageRun','profileSelect','selectedLabel','status','results'].map(key=>[key,new Element()]));
  nodes.panel.hidden=true;
  const calls=[],picker=[],runs=[],docs=[],packages=[],packageRuns=[];
  const api={
    pickTestProject(...args){calls.push(['pick',args]);const d=deferred();picker.push(d);return d.promise;},
    pickPackage(...args){calls.push(['packagePick',args]);const d=deferred();packages.push(d);return d.promise;},
    runPinnedPackage(...args){calls.push(['packageRun',args]);const d=deferred();packageRuns.push(d);return d.promise;},
    docProject(...args){calls.push(['doc',args]);const d=deferred();docs.push(d);return d.promise;},
    testProject(...args){calls.push(['test',args]);const d=deferred();runs.push(d);return d.promise;}
  };
  const controller=createDpmPanel({api,...nodes,document:{createElement:tag=>new Element(tag)}});
  return {controller,...nodes,calls,picker,runs,docs,packages,packageRuns};
}
const report=(failed=false,profile='legacy')=>({profile,ok:!failed,status:failed?'failed':'passed',stderr:'',elapsed:2,report:{
  profile:profile==='typed'?'genesis-typed-project-test-v1':'genesis-project-test-v1',project:'<project>',version:'0.1.0',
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
  f.picker.at(-1).resolve(name===null?{selected:false,profile:f.profileSelect.value}:{selected:true,name,profile:f.profileSelect.value});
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
  for(const id of ['dpmToggle','dpmPanel','dpmPick','dpmRun','dpmProfile','dpmSelected','dpmStatus','dpmResults'])
    assert.match(html,new RegExp('id="'+id+'"'));
  assert.ok(html.indexOf('src="dpm_panel.js"')<html.indexOf('src="renderer.js"'));
  assert.match(html,/id="dpmPanel" hidden/);
  assert.match(html,/id="dpmRun"[^>]* disabled/);
  assert.match(js,/window\.createDpmPanel\(/);
  assert.match(js,/dpm\.setDirty\(d\)/);
  assert.match(js,/if\(morphOpen\)setMorph\(false\)/);
  assert.match(js,/if\(!morphOpen&&dpmOpen\)\{dpmOpen=false;dpm\.close\(\);\}/);
});
test('picker and explicit execution are single-flight with explicit enum-only API calls',async()=>{
  const f=fixture();assert.equal(f.run.disabled,true);assert.equal(f.pick.disabled,true);
  f.controller.open();assert.equal(f.panel.hidden,false);assert.equal(f.pick.disabled,false);assert.equal(f.run.disabled,true);
  await f.run.onclick();assert.deepEqual(f.calls,[]);
  await choose(f,'<b>project</b>');assert.equal(f.selectedLabel.textContent,'<b>project</b>');assert.equal(f.run.disabled,false);
  assert.deepEqual(f.calls,[['pick',['legacy']]]);
  const pending=f.run.onclick();assert.equal(f.panel.attrs['aria-busy'],'true');
  await f.run.onclick();await f.pick.onclick();assert.equal(f.calls.length,2);
  f.runs[0].resolve(report());await pending;
  assert.equal(f.status.className,'ok');assert.match(f.status.textContent,/1\/1/);assert.match(text(f.results),/<script>/);
  assert.equal(f.results.children.length,2);assert.equal(f.panel.attrs['aria-busy'],'false');
  assert.deepEqual(f.calls,[['pick',['legacy']],['test',['legacy']]]);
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
  f.picker.at(-1).resolve({selected:false,profile:'legacy'});await pending;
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
  f.picker[0].resolve({selected:true,name:'stale',profile:'legacy'});await choosing;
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

function selectProfile(f, profile){
  f.profileSelect.value=profile;f.profileSelect.onchange();
}
test('typed mode selects explicitly, renders failure and passes, and cannot reuse a legacy selection',async()=>{
  const f=fixture();f.controller.open();assert.equal(f.profileSelect.value,'legacy');
  await choose(f);await run(f,report());
  selectProfile(f,'typed');
  assert.equal(f.run.disabled,true);assert.equal(f.results.children.length,0);assert.equal(f.selectedLabel.textContent,'Проект не выбран');
  await f.run.onclick();assert.equal(f.calls.length,2);
  await choose(f,'typed-project');assert.deepEqual(f.calls.at(-1),['pick',['typed']]);
  await run(f,report(true,'typed'));assert.deepEqual(f.calls.at(-1),['test',['typed']]);
  assert.match(text(f.results),/Typed · IR8.*test_trap/);assert.equal(f.status.className,'error');
  await run(f,report(false,'typed'));assert.equal(f.status.className,'ok');
  selectProfile(f,'legacy');assert.equal(f.run.disabled,true);assert.equal(f.results.children.length,0);
  await choose(f);await run(f,report());assert.deepEqual(f.calls.at(-1),['test',['legacy']]);assert.equal(f.status.className,'ok');
});
test('profile switch while picker pending drops stale response and requires a new pick',async()=>{
  const f=fixture();f.controller.open();const pending=f.pick.onclick();
  selectProfile(f,'typed');assert.equal(f.run.disabled,true);assert.equal(f.pick.disabled,true);
  f.picker[0].resolve({selected:true,name:'legacy',profile:'legacy'});await pending;
  assert.equal(f.selectedLabel.textContent,'Проект не выбран');assert.equal(f.run.disabled,true);assert.equal(f.pick.disabled,false);
  await choose(f);assert.deepEqual(f.calls,[['pick',['legacy']],['pick',['typed']]]);
});
test('profile switch while test pending drops stale result, even if switched back before completion',async()=>{
  const f=fixture();f.controller.open();selectProfile(f,'typed');await choose(f);
  const pending=f.run.onclick();selectProfile(f,'legacy');selectProfile(f,'typed');
  assert.equal(f.results.children.length,0);assert.equal(f.run.disabled,true);
  f.runs[0].resolve(report(false,'typed'));await pending;
  assert.equal(f.results.children.length,0);assert.equal(f.run.disabled,true);
  await choose(f);await run(f,report(false,'typed'));assert.equal(f.status.className,'ok');
});
test('mismatched and missing response profiles never succeed or initiate fallback',async()=>{
  const f=fixture();f.controller.open();selectProfile(f,'typed');
  let pending=f.pick.onclick();f.picker[0].resolve({selected:true,name:'wrong',profile:'legacy'});await pending;
  assert.equal(f.run.disabled,true);assert.equal(f.status.className,'error');
  await choose(f);await run(f,report(false,'legacy'));assert.equal(f.status.className,'error');assert.equal(f.results.children.length,0);
  const forged=report(false,'typed');forged.report.profile='genesis-project-test-v1';
  await run(f,forged);assert.equal(f.status.className,'error');assert.equal(f.results.children.length,0);
  const missing=report(false,'typed');delete missing.profile;await run(f,missing);assert.equal(f.status.className,'error');
  assert.deepEqual(f.calls.map(x=>x[1]),[['typed'],['typed'],['typed'],['typed'],['typed']]);
});
test('real locked typed and legacy projects render actual Core/CLI reports without fallback',
  {skip:!process.env.DUR_GENESIS_PATH},async t=>{
  const os=require('node:os');const {execFileSync}=require('node:child_process');
  const core=require('../core.cjs');
  // Match actual main picker and runProjectTests canonicalization. Node's
  // sync realpath can use a different spelling (especially Windows).
  const binary=await fs.promises.realpath(path.resolve(process.env.DUR_GENESIS_PATH));
  const tmp=await fs.promises.realpath(await fs.promises.mkdtemp(path.join(os.tmpdir(),'studio-dpm-ui-')));
  t.after(()=>fs.rmSync(tmp,{recursive:true,force:true}));
  const typed=path.join(tmp,'typed-ui'),legacy=path.join(tmp,'legacy-ui');
  const cmd=(...args)=>execFileSync(binary,args,{encoding:'utf8',shell:false});
  cmd('typed','new',typed);
  fs.writeFileSync(path.join(typed,'main.dur'),[
    'bool invert(bool value) { return !value; }',
    'int test_pass() { if (invert(false)) { return 0; } else { return 7; } }',
    'int test_trap() { return 1 / 0; }',
    'int main() { return 5; }',''
  ].join('\n'));
  cmd('typed','project','lock',typed);
  cmd('new',legacy);fs.writeFileSync(path.join(legacy,'main.dur'),'int test_ok() { return 0; }\nint main() { return 9; }\n');
  cmd('project','lock',legacy);
  const f=fixture();f.controller.open();selectProfile(f,'typed');await choose(f,'typed-ui');
  const actualTyped={...await core.runProjectTests(binary,await fs.promises.realpath(typed),'typed'),profile:'typed'};
  assert.equal(actualTyped.status,'failed',actualTyped.stderr);assert.ok(actualTyped.report,actualTyped.stderr);
  assert.equal(actualTyped.profile,'typed');assert.equal(actualTyped.report.profile,'genesis-typed-project-test-v1');
  await run(f,actualTyped);assert.match(f.status.textContent,/1\/2/);assert.match(text(f.results),/Typed · IR8.*test_pass.*test_trap.*division_by_zero/);
  const actualMismatch={...await core.runProjectTests(binary,await fs.promises.realpath(legacy),'typed'),profile:'typed'};
  assert.equal(actualMismatch.status,'error');assert.equal(actualMismatch.report,null);
  await run(f,actualMismatch);assert.equal(f.results.children.length,0);assert.equal(f.status.className,'error');
  selectProfile(f,'legacy');assert.equal(f.run.disabled,true);await choose(f,'legacy-ui');
  const actualLegacy={...await core.runProjectTests(binary,await fs.promises.realpath(legacy),'legacy'),profile:'legacy'};
  assert.equal(actualLegacy.status,'passed',actualLegacy.stderr);assert.ok(actualLegacy.report,actualLegacy.stderr);
  assert.equal(actualLegacy.profile,'legacy');assert.equal(actualLegacy.report.profile,'genesis-project-test-v1');
  await run(f,actualLegacy);assert.equal(f.status.className,'ok');assert.match(text(f.results),/Legacy · IR1–7.*test_ok/);
});

test('documentation only explicitly requested on typed selection, plain text, dirty and closed responses suppressed',async()=>{
 const f=fixture(),doc={ok:true,status:'locked',profile:'typed',report:'<literal>'};
 f.controller.open();assert.ok(f.documentation.disabled);
 await choose(f);assert.ok(f.documentation.disabled);
 f.profileSelect.value='typed';f.profileSelect.onchange();
 await choose(f);assert.equal(f.documentation.disabled,false);
 let op=f.documentation.onclick();assert.deepEqual(f.calls.at(-1),['doc',['typed']]);assert.ok(f.documentation.disabled);
 f.docs.at(-1).resolve(doc);await op;
 assert.equal(f.results.children[0].tag,'pre');assert.equal(f.results.children[0].textContent,'<literal>');
 op=f.documentation.onclick();f.controller.setDirty(true);f.docs.at(-1).resolve(doc);await op;
 assert.equal(f.results.children.length,0);assert.ok(f.documentation.disabled);
 f.controller.setDirty(false);op=f.documentation.onclick();f.controller.close();
 f.docs.at(-1).resolve(doc);await op;assert.equal(f.results.children.length,0);
});

test('package selection never executes; typed pin and budget required; stale result suppressed',async()=>{
 const f=fixture(),token='a'.repeat(36),pin='b'.repeat(64);
 f.controller.open();assert.ok(f.packagePick.disabled);
 f.profileSelect.value='typed';f.profileSelect.onchange();
 assert.ok(f.packageRun.disabled);let pending=f.packagePick.onclick();
 f.packages.at(-1).resolve({selected:true,name:'project.durpkg',token});await pending;
 assert.ok(f.packageRun.disabled);assert.equal(f.packageName.textContent,'project.durpkg');
 f.packagePin.value=pin;f.packagePin.oninput();f.packageBudget.value='100';f.packageBudget.oninput();
 assert.equal(f.packageRun.disabled,false);assert.equal(f.packageRuns.length,0);
 const response={ok:true,status:'returned',report:{profile:'genesis-typed-package-run-v1',project:'demo',version:'0.1.0',package_sha256:pin,budget:100,executed:true,signature_verified:false,outcome:'returned',value:{int:'42'},fuel_used:1,max_fuel:2}};
 pending=f.packageRun.onclick();assert.deepEqual(f.calls.at(-1),['packageRun',[token,pin,'100']]);f.packageRuns.at(-1).resolve(response);await pending;
 assert.equal(f.status.className,'ok');assert.match(text(f.results),/42/);
 f.packagePin.value='c'.repeat(64);f.packagePin.oninput();assert.equal(f.results.children.length,0);
 pending=f.packageRun.onclick();f.controller.close();f.packageRuns.at(-1).resolve(response);await pending;
 assert.equal(f.results.children.length,0);assert.ok(f.packageRun.disabled);
});
