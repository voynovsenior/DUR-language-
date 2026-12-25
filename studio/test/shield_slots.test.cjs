'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const core=require('../core.cjs'),{createShieldPanel}=require('../shield_panel.js');
const program='int helper(int n){return n+2;} int main(){int x=40;return helper(x);}';
test('actual Shield and bounded VM return/trap, refusal is conservative; exact logical slots',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
 const b=process.env.DUR_GENESIS_PATH,call=(mode,s=program,fuel='100',slots='20')=>core.runTypedShield(b,mode,s,fuel,slots,()=>true);
 const checked=await call('check');assert.equal(checked.ok,true,JSON.stringify(checked));assert.equal(checked.status,'checked');assert.equal(checked.run,null);assert.equal(checked.plan.max_live_scalar_slots,4);assert.equal(checked.plan.max_fuel,9);
 const result=await call('run');assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.run.value.int,'42');assert.equal(result.run.peak_live_scalar_slots,4);assert.equal(result.run.fuel_used,9);
 const trap=await call('run','int main(){return 1/0;}');assert.equal(trap.status,'trapped');assert.equal(trap.run.trap.kind,'division_by_zero');
 const refused=await call('run',program,'100','1');assert.equal(refused.ok,false);assert.equal(refused.run,null);assert.match(refused.message,/слотов: 4 > 1/);
 const low=await call('check',program,'1','20');assert.equal(low.ok,false);assert.match(low.message,/fuel: 9 > 1/);
 assert.equal((await call('check',program,'0','20')).ok,false);
 assert.throws(()=>core.validateShieldRun(JSON.stringify({...result.run,peak_live_scalar_slots:5})+'\n',result.plan,Buffer.byteLength(program)));
 assert.throws(()=>core.validateShieldSlots(JSON.stringify({...result.plan,scope:'OS isolation'})+'\n','100','20'));
});
test('fixed child argv, no VM on static check, stale snapshot stops before launch',{skip:process.platform==='win32'},async t=>{
 const temp=await fs.mkdtemp(path.join(os.tmpdir(),'shield-slot-test-'));t.after(()=>fs.rm(temp,{recursive:true,force:true}));const bin=path.join(temp,'compiler'),log=path.join(temp,'argv');
 const plan={profile:'genesis-typed-shield-v1',scope:'admitted pure typed scalar IR; not OS isolation',function:'main',effects:[],capabilities:[],max_fuel:4,max_call_depth:1,max_frame_stack:2,max_frame_locals:0,budget:100,slot_budget:20,max_live_scalar_slots:2};
 await fs.writeFile(bin,'#!/usr/bin/env node\nconst fs=require("node:fs"),a=process.argv.slice(2);fs.appendFileSync('+JSON.stringify(log)+',JSON.stringify(a)+"\\n");console.log('+JSON.stringify(JSON.stringify(plan))+');',{mode:0o700});
 const r=await core.runTypedShield(bin,'check','int main(){return 42;}','100','20',()=>true);assert.equal(r.status,'checked');
 let calls=0;const stale=await core.runTypedShield(bin,'run','int main(){return 42;}','100','20',()=>++calls===1);assert.equal(stale.ok,false);
 const lines=(await fs.readFile(log,'utf8')).trim().split('\n').map(JSON.parse);assert.equal(lines.length,2);
 for(const args of lines){assert.deepEqual(args.slice(0,2),['typed','shield']);assert.deepEqual(args.slice(3),['--function','main','--budget','100','--slot-budget','20']);}
});
test('renderer no automatic execution; static check and stale edits discard run',async()=>{
 const make=()=>({value:'',children:[],textContent:'',addEventListener(k,f){this[k]=f;},setAttribute(){},append(...x){this.children.push(...x);},replaceChildren(){this.children=[];}});
 const [panel,toggle,check,run,fuel,slots,status,results]=Array.from({length:8},make);fuel.value='100';slots.value='20';
 const active={name:'main.dur',text:program};let calls=[],resolve;const controller=createShieldPanel({api:{runShield(...args){calls.push(args);return new Promise(r=>resolve=r);},invalidateShield(){return Promise.resolve();}},panel,toggle,check,run,fuel,slots,status,results,getActive:()=>active,doc:{createElement:()=>make()}});
 controller.open();assert.equal(calls.length,0);let pending=check.onclick();assert.deepEqual(calls[0],['check',program,'100','20']);resolve({ok:true,status:'checked',plan:{profile:'genesis-typed-shield-v1',budget:100,slot_budget:20},run:null});await pending;
 assert.match(status.textContent,/Код не запускался/);
 pending=run.onclick();active.text='int main(){return 0;}';controller.invalidate();resolve({ok:true,status:'returned',plan:{profile:'genesis-typed-shield-v1',budget:100,slot_budget:20},run:{outcome:'returned',value:{int:'42'}}});await pending;
 assert.equal(results.children.length,0);assert.doesNotMatch(status.textContent,/42/);controller.close();assert.ok(panel.hidden);
});
