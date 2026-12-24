'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const core=require('../core.cjs');
const {createMorphScheduler}=require('../morph_scheduler.js');
const IR6='int combine(int a, int b) { return ((a & b) | (a ^ b)) ^ ~0; } int main(){ return combine(5,3); }';
const genesis=process.env.DUR_GENESIS_PATH && path.resolve(process.env.DUR_GENESIS_PATH);
const settle=()=>new Promise(resolve=>setImmediate(resolve));

test('Morph rejects untrusted target and oversized UTF-8 before compiler launch',async()=>{
  for(const name of ['shell','../rust','--to','llvm','C',''])
    await assert.rejects(()=>core.morphPreview('unused',name,'int main(){return 1;}'),/язык Morph/);
  await assert.rejects(()=>core.morphPreview('unused','rust','ё'.repeat(32769)),/Размер/);
  await assert.rejects(()=>core.morphPreview(null,'c','int main(){return 1;}'),/недоступен/);
});
test('Morph failure cannot show partial output; missing compiler is explicit',async()=>{
  const result=await core.morphPreview(path.join(__dirname,'not-a-compiler'), 'c',IR6);
  assert.equal(result.ok,false);assert.equal(result.stdout,'');assert.ok(result.stderr);
});
test('real Genesis IR6 renders all three documented targets and clears rejected buffer',
     {skip:!genesis},async()=>{
  for(const lang of ['c','rust','python']){
    const result=await core.morphPreview(genesis,lang,IR6);
    assert.equal(result.ok,true,result.stderr);
    assert.match(result.stdout,/combine/);
    if(lang==='c') assert.match(result.stdout,/int64_t/);
    else if(lang==='rust') assert.match(result.stdout,/fn /);
    else assert.match(result.stdout,/def /);
    assert.match(result.stdout,/[&|^~!]/);
  }
  const bad=await core.morphPreview(genesis,'rust','int main(){return unknown;}');
  assert.equal(bad.ok,false);assert.equal(bad.stdout,'');assert.ok(bad.stderr);
  const repaired=await core.morphPreview(genesis,'rust','int main(){return 6*7;}');
  assert.equal(repaired.ok,true,repaired.stderr);
  assert.match(repaired.stdout,/checked_mul/);
});
test('real Genesis short-circuit conditions render all three targets',{skip:!genesis},async()=>{
  const text='int lazycheck(int x){if(x==0 || (84/x==42 && !(x==1))){return 21;}else{return 0;}} int main(){return lazycheck(0);}';
  for(const [lang,marker] of [['c','int64_t'],['rust','fn '],['python','def ']]){
    const result=await core.morphPreview(genesis,lang,text);
    assert.equal(result.ok,true,result.stderr);
    assert.ok(result.stdout.includes('lazycheck'));
    assert.ok(result.stdout.includes(marker));
  }
});
test('real Genesis Boolean literal guards render all three targets',{skip:!genesis},async()=>{
  const text='int boolgate(int x){if(false && 1/x>0){return 1;}else{if(true || 1/x>0){return 42;}else{return 0;}}} int main(){return boolgate(0);}';
  for(const [lang,marker] of [['c','int64_t'],['rust','fn '],['python','def ']]){
    const result=await core.morphPreview(genesis,lang,text);
    assert.equal(result.ok,true,result.stderr);
    assert.ok(result.stdout.includes('boolgate'));
    assert.ok(result.stdout.includes(marker));
  }
});
test('real Genesis Go target renders checked Boolean guard',{skip:!genesis},async()=>{
  const text='int select(int x){if(x==0 || 1/x>0){return 42;}else{return 0;}} int main(){return select(0);}';
  const result=await core.morphPreview(genesis,'go',text);
  assert.equal(result.ok,true,result.stderr);
  assert.match(result.stdout,/package main/);
  assert.match(result.stdout,/select/);
});
function schedulerFixture(){
  let serial=0,pending=0;const timers=new Map(),requests=[],shown=[];
  const scheduler=createMorphScheduler({
    request:(target,text)=>new Promise((resolve,reject)=>requests.push({target,text,resolve,reject})),
    pending:()=>{pending++;},
    result:value=>shown.push(value),
    schedule:fn=>{timers.set(++serial,fn);return serial;},
    cancel:id=>timers.delete(id)
  });
  const flush=()=>{const jobs=[...timers.values()];timers.clear();for(const job of jobs)job();};
  return {scheduler,requests,shown,flush,get pending(){return pending;}};
}
test('debounce and single-flight latest only discard stale editor/target results',async()=>{
  const f=schedulerFixture();
  f.scheduler.refresh('c','first');
  f.scheduler.refresh('c','last typed');
  f.flush();await settle();
  assert.equal(f.requests.length,1);assert.equal(f.requests[0].text,'last typed');
  f.scheduler.refresh('rust','other tab');
  f.flush();await settle();
  assert.equal(f.requests.length,1); // old child has not completed
  f.requests[0].resolve({ok:true,stdout:'stale'});await settle();
  assert.equal(f.shown.length,0);assert.equal(f.requests.length,2);
  assert.equal(f.requests[1].target,'rust');assert.equal(f.requests[1].text,'other tab');
  f.requests[1].resolve({ok:true,stdout:'correct'});await settle();
  assert.deepEqual(f.shown,[{ok:true,stdout:'correct'}]);
});
test('closing Morph stops scheduled work and ignores in-flight results; reopening recovers',async()=>{
  const f=schedulerFixture();
  f.scheduler.refresh('python','never');f.scheduler.stop();f.flush();await settle();
  assert.equal(f.requests.length,0);
  f.scheduler.refresh('python','old');f.flush();await settle();
  f.scheduler.stop();f.scheduler.refresh('c','new');f.flush();await settle();
  f.requests[0].reject(new Error('stale failure'));await settle();
  assert.equal(f.shown.length,0);assert.equal(f.requests.length,2);
  f.requests[1].reject(new Error('current failure'));await settle();
  assert.deepEqual(f.shown,[{ok:false,stdout:'',stderr:'current failure'}]);
  f.scheduler.refresh('rust','fixed');f.flush();await settle();
  f.requests[2].resolve({ok:true,stdout:'fixed'});await settle();
  assert.equal(f.shown[1].stdout,'fixed');
});
