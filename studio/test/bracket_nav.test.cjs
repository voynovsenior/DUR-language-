'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {matchingBracket,bindBracketNav}=require('../bracket_nav.js');
test('real lexical matching, nested braces, comments, escaped strings and Unicode offsets',()=>{
 const s='// 🌌 [ignored]\nint main(){ /* } */ if((x[2])){str = "\\" }";} }';
 const start=s.indexOf('{'),end=s.lastIndexOf('}');
 assert.deepEqual(matchingBracket(s,start),{from:start,to:end});
 assert.deepEqual(matchingBracket(s,end,end+1),{from:end,to:start});
 const inner=s.indexOf('[2]');assert.deepEqual(matchingBracket(s,inner+1),{from:inner,to:inner+2});
 assert.equal(matchingBracket(s,s.indexOf('[')),null);
 assert.equal(matchingBracket(s,s.indexOf('}')),null);
 assert.equal(matchingBracket(s,s.indexOf('}"')),null);
 assert.equal(matchingBracket('([)]',0),null);
 assert.equal(matchingBracket('(/* )',0),null);
 assert.equal(matchingBracket('()',0,2),null);
 assert.deepEqual(matchingBracket('()',2),{from:1,to:0});
 assert.equal(matchingBracket('a'.repeat(65537),0),null);
});
test('click selection switches between pair, no mutation and reports unmatched',()=>{
 const make=()=>({value:'',addEventListener(){},focus(){}});
 const [source,button,status,doc]=Array.from({length:4},make);
 Object.assign(source,{value:'{x}',selectionStart:0,selectionEnd:0,setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;}});
 globalThis.getComputedStyle=()=>({lineHeight:'18px'});
 try{const c=bindBracketNav({source,button,status,doc});button.onclick();assert.deepEqual([source.selectionStart,source.selectionEnd],[2,3]);button.onclick();
 assert.deepEqual([source.selectionStart,source.selectionEnd],[0,1]);assert.equal(source.value,'{x}');
 source.value='x';button.onclick();assert.match(status.textContent,/не найдена/);c.clear();assert.equal(status.textContent,'');
 }finally{delete globalThis.getComputedStyle;}
});
