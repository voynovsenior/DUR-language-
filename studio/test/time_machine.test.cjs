'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {recordTypedTimeline,validateTypedTimeline}=require('../core.cjs');
const {createTimePanel}=require('../time_panel.js');
const bin=process.env.DUR_GENESIS_PATH;
const source='int helper(int n){return n+2;} int main(){int x=40;return helper(x);}';
test('real typed VM records complete call/local events, typed Bool, trap and truncated prefix',{skip:!bin},async()=>{
  const r=await recordTypedTimeline(bin,source);assert.equal(r.ok,true,r.stderr);
  assert.deepEqual(r.report.value,{int:'42'});assert.equal(r.report.trace_truncated,false);
  assert.ok(r.report.trace.some(e=>e.depth===2&&e.function==='helper'));
  assert.ok(r.report.trace.some(e=>e.locals.some(v=>v.int==='40')));
  const bool=await recordTypedTimeline(bin,'int main(){bool x=true;if(x){return 42;}else{return 0;}}');
  assert.equal(bool.ok,true,bool.stderr);assert.ok(bool.report.trace.some(e=>e.locals.some(v=>v.bool===true)));
  const trap=await recordTypedTimeline(bin,'int main(){return 1/0;}');
  assert.equal(trap.ok,true,trap.stderr);assert.equal(trap.report.trap.kind,'division_by_zero');assert.equal(trap.report.trace.at(-1).op,'Div');
  assert.equal(trap.report.trace.at(-1).phase,'before');
  const long=await recordTypedTimeline(bin,'int main(){mut int x=0;'+'x=x+1;'.repeat(180)+'return x;}');
  assert.equal(long.ok,true,long.stderr);assert.equal(long.report.trace.length,512);assert.equal(long.report.trace_truncated,true);
  assert.equal((await recordTypedTimeline(bin,'invalid')).ok,false);
});
test('canonical actual replay rejects malformed trace fields, fake sequence, i64, scope and duplicate key',{skip:!bin},async()=>{
  const r=await recordTypedTimeline(bin,source);assert.equal(r.ok,true);
  const bytes=Buffer.byteLength(source,'utf8'),wire=v=>JSON.stringify(v)+'\n';
  assert.deepEqual(validateTypedTimeline(wire(r.report),bytes),r.report);
  for(const mutate of [
    q=>q.trace[0].op='Shell',q=>q.trace[0].depth=2,q=>q.trace[0].fuel_used=1,q=>q.trace[0].phase='after',
    q=>q.trace[0].span=[0,bytes+1],q=>q.trace[0].stack=[{int:'9223372036854775808'}],
    q=>q.trace[0].locals=[{bool:'true'}],q=>q.trace.splice(-1),q=>q.trace[1].fuel_used=0,q=>q.value={int:'00'},
    q=>q.trace[1].function='fake',q=>q.profile='legacy',q=>q.trace[0].extra=0
  ]){const q=structuredClone(r.report);mutate(q);assert.throws(()=>validateTypedTimeline(wire(q),bytes));}
  assert.throws(()=>validateTypedTimeline(wire(r.report).replace('"fuel_used":','"fuel_used":0,"fuel_used":'),bytes));
});
test('renderer opens without execution, exact back/forth is local and stale trace invalidated',async()=>{
  const make=()=>({hidden:true,disabled:false,textContent:'',className:'',setAttribute(){}});
  const nodes=Object.fromEntries(['panel','toggle','start','first','back','next','last','position','status','summary','event','stack','locals'].map(n=>[n,make()]));
  const doc={name:'main.dur',text:source};let calls=0,resolve,revoked=0;
  const panel=createTimePanel({...nodes,getActive:()=>doc,api:{traceTyped:()=>{calls++;return new Promise(r=>resolve=r);},invalidateTrace:()=>{revoked++;return Promise.resolve();}}});
  const events=[{function:'main',pc:0,phase:'before',op:'Const(42)',span:[1,2],depth:1,fuel_used:0,stack:[],locals:[]},{function:'main',pc:0,phase:'after',op:'Const(42)',span:[1,2],depth:1,fuel_used:1,stack:[{int:'42'}],locals:[{bool:true}]}];
  const report={profile:'genesis-typed-vm-v1',outcome:'returned',value:{int:'42'},fuel_used:1,trace_truncated:false,trace:events};
  panel.open();assert.equal(calls,0);assert.equal(nodes.next.disabled,true);
  let p=nodes.start.onclick();resolve({ok:true,profile:'typed',report,stderr:''});await p;
  assert.equal(nodes.position.textContent,'1 / 2');assert.equal(nodes.back.disabled,true);
  nodes.next.onclick();assert.equal(nodes.stack.textContent,'0: i64: 42');assert.equal(nodes.locals.textContent,'0: bool: true');assert.equal(nodes.next.disabled,true);
  nodes.back.onclick();assert.equal(nodes.stack.textContent,'[пусто]');assert.equal(calls,1);
  panel.invalidate();assert.equal(nodes.event.textContent,'');assert.equal(nodes.next.disabled,true);
  p=nodes.start.onclick();panel.close();resolve({ok:true,profile:'typed',report,stderr:''});await p;
  assert.equal(revoked,1);assert.equal(nodes.event.textContent,'');
});
