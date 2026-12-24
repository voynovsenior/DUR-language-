'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createExecutionPanel}=require('../execution_panel.js');
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
function fixture(){
  let active={name:'main.dur',text:'int main(){return 42;}',saved:''};
  const profile={value:'legacy',attrs:{},setAttribute(key,v){this.attrs[key]=v;}};
  const check={},run={},task={},messages=[],states=[],errors=[],calls=[],pending=[];
  const control=createExecutionPanel({profile,check,run,task,state:s=>states.push(s),log:(kind,txt)=>messages.push([kind,txt]),report:e=>errors.push(String(e.message)),getActive:()=>active,
    api:{execute(...args){calls.push(args);const d=deferred();pending.push(d);return d.promise;}}});
  return {profile,check,run,task,messages,states,errors,calls,pending,control,get active(){return active;},set active(d){active=d;}};
}
const legacyOk={ok:true,profile:'legacy',stdout:'42\n',stderr:'',elapsed:2};
const typedChecked={ok:true,profile:'typed',stdout:'',stderr:'',elapsed:3,outcome:'checked'};
const typedReturned={ok:true,profile:'typed',stdout:'-9223372036854775808\n',stderr:'',elapsed:4,outcome:'returned',value:{int:'-9223372036854775808'}};
const typedTrap={ok:false,profile:'typed',stdout:'',stderr:'division_by_zero <script>',elapsed:3,outcome:'trapped'};
function typed(f){f.profile.value='typed';f.profile.onchange();}
async function finish(f,mode,result){const p=f.control.command(mode);f.pending.at(-1).resolve(result);await p;}
test('actual markup explicitly offers two execution profiles independent of Morph',()=>{
  const html=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8'),js=fs.readFileSync(path.join(__dirname,'../renderer.js'),'utf8');
  assert.match(html,/label for="executionProfile"/);assert.match(html,/id="executionProfile"[^>]*><option value="legacy" selected>/);
  assert.match(html,/id="executionProfile"[^>]*><option[^>]*>[^<]+<\/option><option value="typed">Genesis · IR8 Bool/);
  assert.match(html,/id="morphProfile"/);assert.ok(html.indexOf('src="execution_panel.js"')<html.indexOf('src="renderer.js"'));
  assert.match(js,/window\.createExecutionPanel\(\{/);assert.match(js,/if\(e\.key==='F5'\).*await command\('run'\)/);
  assert.match(js,/\$\('#check'\)\.onclick=\(\)=>command\('check'\)/);
  assert.match(js,/else if\(k==='Enter'\).*await command\('check'\)/);
  assert.match(js,/e\.textContent=txt/);
});
test('default legacy and explicitly selected typed mode route unchanged source with exact profile',async()=>{
  const f=fixture();assert.equal(f.profile.attrs['data-profile'],'legacy');
  await finish(f,'run',legacyOk);assert.deepEqual(f.calls[0],['run',f.active.text,'legacy']);assert.equal(f.task.textContent,'ГОТОВО');
  typed(f);assert.match(f.states.at(-1),/Genesis · IR8 Bool/);assert.equal(f.profile.attrs['data-profile'],'typed');
  f.active.text='bool flip(bool x){return !x;} int main(){return 42;}';
  await finish(f,'check',typedChecked);assert.deepEqual(f.calls[1],['check',f.active.text,'typed']);assert.equal(f.task.textContent,'ГОТОВО');
  await finish(f,'run',typedReturned);assert.deepEqual(f.calls[2],['run',f.active.text,'typed']);
  assert.ok(f.messages.some(([k,v])=>k==='out'&&v==='-9223372036854775808'));assert.match(f.states.at(-1),/Genesis · IR8 Bool/);
});
test('typed trap and refusal log diagnostics and never retry ordinary compiler',async()=>{
  const f=fixture();typed(f);await finish(f,'run',typedTrap);
  assert.equal(f.calls.length,1);assert.equal(f.task.textContent,'ОШИБКА');assert.equal(f.profile.value,'typed');
  assert.ok(f.messages.some(([k,v])=>k==='error'&&v==='division_by_zero <script>'));assert.match(f.states.at(-1),/Ловушка выполнения/);
  await finish(f,'check',{...typedTrap,stderr:'unsupported',outcome:'error'});assert.equal(f.calls.length,2);
  assert.equal(f.profile.value,'typed');assert.equal(f.task.textContent,'ОШИБКА');
});
test('pending operation locks controls and stale buffer result is explicitly attributed to snapshot',async()=>{
  const f=fixture();typed(f);const sent=f.active.text;const running=f.control.command('run');
  assert.equal(f.profile.disabled,true);assert.equal(f.run.disabled,true);assert.equal(f.check.disabled,true);
  await f.control.command('check');assert.equal(f.calls.length,1);f.active.text='int main(){return 7;}';
  f.pending[0].resolve(typedReturned);await running;assert.deepEqual(f.calls[0],['run',sent,'typed']);
  assert.match(f.states.at(-1),/предыдущий снимок/);assert.equal(f.profile.disabled,false);assert.equal(f.run.disabled,false);
});
test('wrong response profile, invalid typed value and missing compiler all fail closed',async()=>{
  const f=fixture();typed(f);await finish(f,'run',legacyOk);assert.equal(f.errors.length,1);assert.equal(f.task.textContent,'ОШИБКА');assert.ok(!f.messages.some(([k])=>k==='out'));
  await finish(f,'run',{...typedReturned,value:{int:'1'}});assert.equal(f.errors.length,2);
  await finish(f,'check',{...typedChecked,outcome:'returned'});assert.equal(f.errors.length,3);
  await finish(f,'run',{...typedReturned,value:{int:'9223372036854775808'},stdout:'9223372036854775808'});assert.equal(f.errors.length,4);
  await finish(f,'run',{...typedTrap,stdout:'partial'});assert.equal(f.errors.length,5);
  const p=f.control.command('run');f.pending.at(-1).reject(new Error('DUR Genesis недоступен.'));await p;
  assert.equal(f.errors.length,6);assert.equal(f.calls.length,6);assert.equal(f.profile.value,'typed');
  assert.equal(f.task.textContent,'ОШИБКА');assert.equal(f.check.disabled,false);
});
test('invalid profile cannot invoke any compiler',async()=>{
  const f=fixture();f.profile.value='typed --other';await f.control.command('run');assert.deepEqual(f.calls,[]);assert.equal(f.errors.length,1);
});
