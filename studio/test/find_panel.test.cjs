'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {matches,bindFind}=require('../find_panel.js');
test('literal exact nonoverlapping search, Unicode units, bounds',()=>{
 assert.deepEqual(matches('🌌a🌌a','a'),[2,5]);assert.deepEqual(matches('aaa','aa'),[0]);
 assert.deepEqual(matches('A.a.','.'),[1,3]);assert.deepEqual(matches('A.a.','A'),[0]);
 assert.deepEqual(matches('abc',''),[]);assert.deepEqual(matches('a'.repeat(65537),'a'),[]);
 assert.equal(matches('a'.repeat(65536),'a').length,65536);
});
test('navigation wraps; edits and switches invalidate; no execution',()=>{
 const make=()=>({hidden:false,events:{},value:'',addEventListener(k,f){this.events[k]=f;},setAttribute(){},focus(){},select(){}});
 const [source,bar,toggle,input,count,next,previous,close,doc]=Array.from({length:9},make);
 Object.assign(source,{value:'x🌌 x🌌',selectionStart:2,selectionEnd:2,setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;}});
 globalThis.getComputedStyle=()=>({lineHeight:'18px'});
 try {
 bar.hidden=true;const f=bindFind({source,bar,toggle,input,count,next,previous,close,doc});
 toggle.onclick();input.value='🌌';input.events.input();next.onclick();assert.deepEqual([source.selectionStart,source.selectionEnd],[5,7]);
 next.onclick();assert.equal(source.selectionStart,1);previous.onclick();assert.equal(source.selectionStart,5);
 source.value='different';f.refresh();assert.equal(count.textContent,'Нет совпадений');assert.ok(next.disabled);
 close.onclick();assert.ok(bar.hidden);
 }finally{delete globalThis.getComputedStyle;}
});
