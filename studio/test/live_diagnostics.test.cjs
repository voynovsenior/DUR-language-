'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {diagnoseTyped,classifyTypedDiagnostic}=require('../core.cjs');
const {diagnosticPoint,createDiagnosticPanel}=require('../diagnostic_panel.js');
const {createMorphScheduler}=require('../morph_scheduler.js');
const parser='// Привет 🌌\nint main(){int x=1 return x;}';
test('exact parser byte position maps UTF-8 / UTF-16 and CRLF, refuses mid-byte/end beyond source',()=>{
  assert.deepEqual(diagnosticPoint(parser,40),{caret:32,line:2,column:20,byte:40});
  assert.deepEqual(diagnosticPoint('🌌\r\nα',6),{caret:3,line:2,column:1,byte:6});
  assert.equal(diagnosticPoint('🌌\r\nα',5),null);
  assert.equal(diagnosticPoint('🌌',1),null);assert.equal(diagnosticPoint('x',2),null);
  assert.deepEqual(diagnosticPoint('🌌',4),{caret:2,line:1,column:2,byte:4});
  assert.equal(classifyTypedDiagnostic(1,'',"DUR Genesis: byte 40: expected ';'\n",parser).byte,40);
  assert.equal(classifyTypedDiagnostic(1,'',"DUR Genesis: byte 4: unexpected\n",'🌌x').byte,4);
  assert.equal(classifyTypedDiagnostic(1,'',"DUR Genesis: byte 1: unexpected\n",'🌌x').byte,null);
  assert.equal(classifyTypedDiagnostic(1,'','DUR Genesis: main: unknown variable: x\n','x').byte,null);
  assert.equal(classifyTypedDiagnostic(1,'','DUR Genesis: error opening /private/user/file\n','x').status,'unavailable');
  assert.equal(classifyTypedDiagnostic(1,'','DUR Genesis: byte 0: bad\ntrailing junk\n','x').status,'unavailable');
});
test('real typed check surfaces actual parser and semantic text, no run, no fake position',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
  const bin=process.env.DUR_GENESIS_PATH;
  const r=await diagnoseTyped(bin,parser);assert.equal(r.status,'invalid');assert.equal(r.byte,40);assert.equal(r.message,"byte 40: expected ';'");
  const semantic=await diagnoseTyped(bin,'int main(){return true;}');assert.equal(semantic.status,'invalid');assert.equal(semantic.byte,null);assert.match(semantic.message,/type mismatch.*Bool/);
  const empty=await diagnoseTyped(bin,'');assert.equal(empty.status,'invalid');assert.equal(empty.message,'missing int main()');
  const valid=await diagnoseTyped(bin,'int main(){return 1/0;}');assert.equal(valid.status,'valid');assert.equal(valid.functions,1);assert.equal(valid.byte,null);
});
test('debounced latest-only panel, no auto-call before open, stale response rejected and caret exact',async()=>{
  const make=()=>({hidden:true,disabled:false,textContent:'',className:'',setAttribute(){}});
  const nodes=Object.fromEntries(['panel','toggle','refreshButton','jump','status','detail','location'].map(n=>[n,make()]));
  let doc={text:parser};let calls=[],resolve,selected=[],timers=[],revokes=0;
  const flush=()=>new Promise(r=>setImmediate(r));
  const schedulerFactory=options=>createMorphScheduler({...options,schedule:fn=>{timers.push(fn);return fn;},cancel:fn=>{timers=timers.filter(x=>x!==fn);}});
  const panel=createDiagnosticPanel({...nodes,getActive:()=>doc,selectCaret:(s,i)=>{selected.push([s,i]);return true;},schedulerFactory,
    api:{diagnoseTyped:text=>{calls.push(text);return new Promise(r=>resolve=r);},invalidateDiagnostics:()=>{revokes++;return Promise.resolve();}}});
  assert.equal(calls.length,0);panel.open();assert.equal(calls.length,0);assert.equal(timers.length,1);
  timers.shift()();await flush();assert.deepEqual(calls,[parser]);
  doc.text='int main(){return true;}';panel.refresh();assert.equal(nodes.detail.textContent,'');timers.shift()();await flush();
  assert.equal(calls.length,1);
  resolve({profile:'typed',status:'invalid',message:'old',byte:40});await flush();
  assert.equal(calls.length,2);assert.equal(nodes.detail.textContent,'');
  resolve({profile:'typed',status:'invalid',message:'semantic',byte:null});await flush();assert.equal(nodes.detail.textContent,'semantic');assert.equal(nodes.jump.disabled,true);
  doc.text=parser;panel.refresh();timers.shift()();await flush();resolve({profile:'typed',status:'invalid',message:'parser',byte:40});await flush();
  nodes.jump.onclick();assert.deepEqual(selected,[[parser,32]]);
  doc=null;panel.refresh();assert.equal(nodes.status.textContent,'Нет открытого документа.');assert.equal(nodes.detail.textContent,'');assert.equal(nodes.jump.disabled,true);
  panel.close();assert.equal(revokes,1);assert.equal(nodes.detail.textContent,'');assert.equal(nodes.jump.disabled,true);
});
