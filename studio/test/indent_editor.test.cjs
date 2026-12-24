'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {indentEdit,bindIndent}=require('../indent_editor.js');
const apply=(text,r)=>text.slice(0,r.from)+r.replacement+text.slice(r.to);
test('multiline selection indent and outdent preserve exact touched lines and Unicode',()=>{
 const text='🌌first\n  second\nthird';
 const first=indentEdit(text,2,17),out=apply(text,first);
 assert.equal(out,'    🌌first\n      second\nthird');
 assert.equal(first.start,6);assert.equal(first.end,25);
 const back=indentEdit(out,first.start,first.end,true);
 assert.equal(apply(out,back),text);assert.equal(back.start,2);assert.equal(back.end,17);
 assert.equal(indentEdit(text,1,1),null);
});
test('single caret, newline boundary, mixed indentation, capacity',()=>{
 let r=indentEdit('a\nb',0,2);assert.equal(apply('a\nb',r),'    a\nb');assert.deepEqual([r.start,r.end],[0,6]);
 r=indentEdit('  a\n\tb\n   c',0,11,true);assert.equal(apply('  a\n\tb\n   c',r),'a\nb\nc');
 r=indentEdit('abc',2,2);assert.equal(apply('abc',r),'ab    c');assert.equal(r.start,6);
 r=indentEdit('    a',1,1,true);assert.equal(apply('    a',r),'a');assert.equal(r.start,0);
 assert.equal(indentEdit('x'.repeat(65536),0,0),null);assert.equal(indentEdit('x',0,1,true),null);
});
test('one browser undo transaction, preserved selection, no modified text on refusal',()=>{
 let handler;const source={value:'x\ny',selectionStart:0,selectionEnd:3,selectionDirection:'backward',
 addEventListener(_n,h){handler=h;},setSelectionRange(a,b,d){this.selectionStart=a;this.selectionEnd=b;if(d)this.selectionDirection=d;}};
 let count=0;const doc={execCommand(cmd,_flag,text){count++;assert.equal(cmd,'insertText');source.value=source.value.slice(0,source.selectionStart)+text+source.value.slice(source.selectionEnd);}};
 bindIndent({source,doc});const key=(shiftKey=false,ctrlKey=false)=>({key:'Tab',shiftKey,ctrlKey,preventDefault(){}});
 handler(key());assert.equal(source.value,'    x\n    y');assert.equal(count,1);assert.deepEqual([source.selectionStart,source.selectionEnd,source.selectionDirection],[0,11,'backward']);
 handler(key(true));assert.equal(source.value,'x\ny');assert.equal(count,2);handler(key(false,true));assert.equal(count,2);
});
