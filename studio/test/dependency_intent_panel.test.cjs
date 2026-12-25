'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createDpmPanel}=require('../dpm_panel.js');
const pin='a'.repeat(64),deps='b'.repeat(64),proposed='c'.repeat(64),tuple='pkg 1.0.0 '+'d'.repeat(64);
class E{constructor(){this.value='';this.textContent='';this.className='';this.children=[];this.disabled=false;this.hidden=false;}setAttribute(){}append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}scrollIntoView(){}}
test('dependency intent UI requires explicit successful current plan, stage click, no automatic pin or activation',async()=>{
 const nodes=Object.fromEntries(['panel','toggle','pick','run','profileSelect','selectedLabel','status','results','pinInput','budgetInput','depsControls','depsRows','depsPin','depsPlan','depsAudit','intentControls','intentAction','intentTuple','intentHint','intentPlan','intentStage'].map(k=>[k,new E()]));
 const calls=[];let pending;
 const api={pickTestProject:async()=>({selected:true,name:'project',profile:'typed'}),invalidateInventory(){},projectDependencyIntent(...args){calls.push(args);return new Promise(r=>pending=r);}};
 const panel=createDpmPanel({api,...nodes,document:{createElement:()=>new E()}});
 const theReport=(stage=false)=>({ok:true,status:stage?'staged':'planned',report:{profile:stage?'genesis-typed-dependency-edit-v1':'genesis-typed-dependency-intent-v1-studio',action:'add',project_lock_sha256:pin,previous_deps_sha256:deps,proposed_deps_sha256:proposed,canonical:'DURDEPS 1\n',dependency_count:0,dependencies:[],active_dependencies_changed:false,linked:false,resolved_transitively:false,signature_verified:false,executed:false,wrote_files:stage,...(stage?{file:'dur.deps.next'}:{})}});
 panel.open();nodes.profileSelect.value='typed';nodes.profileSelect.onchange();await nodes.pick.onclick();assert.equal(nodes.intentStage.disabled,true);assert.equal(calls.length,0);
 for(const [key,value] of [['pinInput',pin],['budgetInput','100'],['depsPin',deps],['intentTuple',tuple]]){nodes[key].value=value;nodes[key].oninput();}
 nodes.intentAction.value='add';nodes.intentAction.onchange();assert.equal(nodes.intentPlan.disabled,false);assert.equal(nodes.intentStage.disabled,true);
 const p=nodes.intentPlan.onclick();assert.deepEqual(calls[0],['typed','plan',pin,'100',deps,'add',tuple,'']);pending(theReport());await p;assert.equal(nodes.intentStage.disabled,false);assert.equal(calls.length,1);assert.equal(nodes.depsPin.value,deps);
 nodes.intentTuple.value='bad';nodes.intentTuple.oninput();assert.equal(nodes.intentStage.disabled,true);assert.equal(nodes.results.children.length,0);
 nodes.intentTuple.value=tuple;nodes.intentTuple.oninput();const again=nodes.intentPlan.onclick();pending(theReport());await again;
 const publish=nodes.intentStage.onclick();assert.deepEqual(calls[2],['typed','stage',pin,'100',deps,'add',tuple,proposed]);pending(theReport(true));await publish;assert.equal(nodes.status.className,'ok');assert.equal(nodes.intentStage.disabled,true);
 const obsolete=nodes.intentPlan.onclick();panel.close();pending(theReport());await obsolete;assert.equal(nodes.results.children.length,0);assert.equal(nodes.intentStage.disabled,true);
});
test('preload permits only fixed dependency intent args and requires reviewed hash for stage',()=>{
 let exposed,calls=[];
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../preload.cjs'),'utf8'),{require:name=>{assert.equal(name,'electron');return {contextBridge:{exposeInMainWorld(_k,api){exposed=api;}},ipcRenderer:{invoke(...args){calls.push(args);}}};}});
 const args=['typed','plan',pin,'100',deps,'add',tuple,''];exposed.projectDependencyIntent(...args);
 exposed.projectDependencyIntent('typed','stage',pin,'100',deps,'add',tuple,proposed);
 assert.equal(calls.length,2);
 for(const bad of [[],[...args,'/tmp/project'],['legacy',...args.slice(1)],['typed','stage',...args.slice(2)],['typed','plan',pin,'100',deps,'add',tuple,proposed],['typed','plan',pin,'100',deps,'other',tuple,''],['typed','plan',pin,'0',deps,'add',tuple,'']])assert.throws(()=>exposed.projectDependencyIntent(...bad));
});
