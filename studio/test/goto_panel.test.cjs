'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {offsetAt,coordinate,bindGoto}=require('../goto_panel.js');
test('real textarea coordinates, unicode, EOF and exact line bounds',()=>{
 const text='a🌌b\n\nфайл\n';
 for(const [input,offset] of [['1:3',3],['1:4',4],['2',5],['3:5',10],['4:1',11]]){
   assert.equal(offsetAt(text,input),offset);assert.deepEqual(coordinate(text,offset),input.split(':').length===1?[Number(input),1]:input.split(':').map(Number));
 }
 for(const invalid of ['0','5','1:5','2:2','1:0','2:01','1e2','1:2:3','1:','1.2','-1'])assert.equal(offsetAt(text,invalid),null);
 assert.equal(offsetAt('','1'),0);
});
test('go to does not edit; invalid, stale document and explicit navigation',()=>{
 const make=()=>({hidden:false,value:'',setAttribute(){},addEventListener(){},focus(){},select(){}});
 const [source,bar,toggle,input,submit,status,close,doc]=Array.from({length:8},make);
 Object.assign(source,{value:'a🌌b\nint x;',selectionStart:0,selectionEnd:0,setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;}});
 globalThis.getComputedStyle=()=>({lineHeight:'18px'});
 try{bar.hidden=true;const c=bindGoto({source,bar,toggle,input,submit,status,close,doc});toggle.onclick();input.value='2:9';submit.onclick();assert.match(status.textContent,/вне файла/);
 input.value='1:3';submit.onclick();assert.equal(source.selectionStart,3);assert.ok(bar.hidden);
 toggle.onclick();source.value='changed';c.invalidate();assert.ok(bar.hidden);assert.equal(source.value,'changed');
 }finally{delete globalThis.getComputedStyle;}
});
