'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const core=require('../core.cjs');
const {createInspectPanel,editorSelection,validSourceSpans}=require('../inspect_panel.js');
const source='// Привет 🌌\r\nbool gate(bool b){return !b;}\r\nint main(){return 42;}\r\n';
const offsets=fragment=>{
  const start=source.indexOf(fragment),end=start+fragment.length;
  return {start,end,byteStart:Buffer.byteLength(source.slice(0,start)),byteEnd:Buffer.byteLength(source.slice(0,end))};
};
const expected=[{name:'gate',...offsets('!b')},{name:'main',...offsets('42')}];
const wire='DURIR 8 i64-bool-checked\n'+
  'fn gate '+expected[0].byteStart+' '+expected[0].byteEnd+' bool b:bool\narg 0\nnot\nret\nend\n'+
  'fn main '+expected[1].byteStart+' '+expected[1].byteEnd+' i64\nconst 42\nret\nend\n';
test('exact UTF8 byte span to UTF16 source index including non-ASCII and supplementary character',()=>{
  const spans=core.inspectionSourceSpans(wire,source);
  assert.deepEqual(spans,expected);
  assert.equal(source.slice(spans[0].start,spans[0].end),'!b');
  assert.equal(source.slice(spans[1].start,spans[1].end),'42');
  assert.ok(spans[0].byteStart>spans[0].start);
  assert.deepEqual(validSourceSpans(spans,source),spans);
});
test('malformed span headers or non-boundary byte offsets fail closed',()=>{
  const mid=Buffer.byteLength(source.slice(0,source.indexOf('🌌')))+1;
  for(const bad of [
    wire.replace('fn gate '+expected[0].byteStart,'fn gate '+mid),
    wire.replace('fn gate '+expected[0].byteStart,'fn gate 99999'),
    wire.replace('fn gate '+expected[0].byteStart,'fn gate 0'+expected[0].byteStart),
    wire.replace('fn gate','fn main'),wire.replace('fn main','fn other'),
    wire.replace('fn gate','fn gate?'),wire.replace('b:bool','b:bool b:bool'),
    wire.replace('arg 0\nnot\nret\nend\n','arg 0\nnot\nret\n'),
    wire.replace('ret\nend\n','end\n'),wire+'\n'
  ])assert.throws(()=>core.inspectionSourceSpans(bad,source));
  assert.throws(()=>core.inspectionSourceSpans(wire,source+'\ud800'));
  assert.deepEqual(validSourceSpans([{...expected[0],start:expected[0].start+1}],source),[]);
  assert.deepEqual(validSourceSpans([{...expected[0],byteStart:mid}],source),[]);
});
test('textarea normalization maps CRLF without splitting UTF16 scalar or CRLF pair',()=>{
  const e=expected[1],normalized=source.replace(/\r\n?/g,'\n');
  const range=editorSelection(source,e.start,e.end,normalized);
  assert.equal(normalized.slice(...range),'42');assert.equal(range[0],e.start-2);
  assert.deepEqual(editorSelection(source,e.start,e.end,source),[e.start,e.end]);
  assert.equal(editorSelection(source,e.start,e.end,normalized+'changed'),null);
  const emoji=source.indexOf('🌌');assert.equal(editorSelection(source,emoji+1,emoji+2,normalized),null);
  const cr=source.indexOf('\r');assert.equal(editorSelection(source,cr+1,cr+2,normalized),null);
});
test('explicit navigator only selects current receipt, malformed/LLVM/stale spans disabled',async()=>{
  const make=()=>({value:'',textContent:'',className:'',hidden:true,disabled:false,setAttribute(){},replaceChildren(...kids){this.children=kids;}});
  const obj=Object.fromEntries(['panel','toggle','mode','start','save','status','output','spanSelect','jump','spanHint'].map(n=>[n,make()]));
  obj.mode.value='ir';let doc={name:'main.dur',text:source},mode='ir',spans=expected;
  const calls=[];
  const panel=createInspectPanel({...obj,document:{createElement:()=>make()},selectRange:(...args)=>{calls.push(args);return true;},getActive:()=>doc,api:{
    invalidateInspection:async()=>{},
    inspectTyped:async()=>({ok:true,mode,stdout:mode==='ir'?wire:'; DUR Genesis Turbo IR8 typed v1\nsource_filename = "genesis_typed"\ntarget triple = "aarch64-unknown-linux-gnu"\n',stderr:'',elapsed:0,receipt:'12345678-1234-1234-1234-123456789abc',sourceSpans:spans})
  }});
  panel.open();assert.equal(obj.jump.disabled,true);panel.navigate();assert.equal(calls.length,0);
  await panel.run();assert.equal(obj.jump.disabled,false);assert.equal(calls.length,0);
  obj.spanSelect.value='1';panel.navigate();assert.deepEqual(calls,[[source,expected[1].start,expected[1].end]]);
  obj.spanSelect.value='999';panel.navigate();assert.equal(calls.length,1);
  // A stale doc mutation even without a formal input callback is refused.
  doc.text='changed';obj.spanSelect.value='0';panel.navigate();assert.equal(calls.length,1);assert.equal(obj.jump.disabled,true);
  doc={name:'main.dur',text:source};spans=[{...expected[0],byteEnd:0}];await panel.run();assert.equal(obj.jump.disabled,true);
  assert.equal(obj.save.disabled,false);assert.equal(obj.output.textContent,wire);
  spans=expected;obj.mode.value='arm64-linux';mode='arm64-linux';obj.mode.onchange();await panel.run();
  assert.equal(obj.jump.disabled,true);assert.equal(obj.spanSelect.children.length,0);
  obj.mode.value='ir';mode='ir';obj.mode.onchange();await panel.run();panel.close();
  assert.equal(obj.jump.disabled,true);assert.equal(obj.spanSelect.children.length,0);
});
test('real typed compiler source spans with Unicode comment and CRLF',{skip:!process.env.DUR_GENESIS_PATH},async()=>{
  const binary=path.resolve(process.env.DUR_GENESIS_PATH),r=await core.inspectTyped(binary,'ir',source);
  assert.equal(r.ok,true,r.stderr);
  const spans=core.inspectionSourceSpans(r.stdout,source);
  assert.deepEqual(spans,expected);
  const normalized=source.replace(/\r\n?/g,'\n');
  assert.equal(normalized.slice(...editorSelection(source,spans[0].start,spans[0].end,normalized)),'!b');
});
