'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {sourceDiff}=require('../dpm_panel.js');
test('exact diff reconstructs both sides, preserves spaces, UTF-8 and terminators',()=>{
  const examples=[['a\r\nb\r','a\nb\r'],['a\n','a'],['',''],['','😀\n'],['a\na\nb\n','a\nb\na\n'],['\n\n','\n'],[' x\n','x\n'],['a\r\n\nb','b\r\n']];
  for(const [a,b] of examples){
    const d=sourceDiff(a,b);
    assert.equal(d.equal,a===b);
    assert.equal(d.rows.filter(r=>r.kind!=='added').map(r=>r.text).join(''),a);
    assert.equal(d.rows.filter(r=>r.kind!=='removed').map(r=>r.text).join(''),b);
    assert.equal(d.removed,d.rows.filter(r=>r.kind==='removed').length);
    assert.equal(d.added,d.rows.filter(r=>r.kind==='added').length);
  }
  assert.deepEqual(sourceDiff('a\n','b\n').rows,[
    {kind:'removed',old:1,next:null,text:'a\n'},
    {kind:'added',old:null,next:1,text:'b\n'}]);
});
test('bound refuses too many lines or bytes, exact boundary is accepted',()=>{
  assert.equal(sourceDiff('a\n'.repeat(513),'a'),null);
  assert.equal(sourceDiff('a','😀'.repeat(16385)),null);
  assert.equal(sourceDiff('a'.repeat(65537),'a'),null);
  assert.equal(sourceDiff('a'.repeat(65536),'a'.repeat(65536)).equal,true);
  assert.equal(sourceDiff('a\n'.repeat(512),'b\n'.repeat(512)).rows.length,1024);
  assert.equal(sourceDiff({},'x'),null);
});
test('comparison only uses the current verified preview and editor snapshot; no additional IPC',async()=>{
  const {createDpmPanel}=require('../dpm_panel.js');
  const make=()=>({value:'',className:'',textContent:'',hidden:true,disabled:false,children:[],
    setAttribute(){},replaceChildren(...kids){this.children=kids;},append(...kids){this.children.push(...kids);}});
  const nodes=Object.fromEntries(['panel','toggle','pick','run','inventory','profileSelect','selectedLabel','status','results'].map(n=>[n,make()]));
  const hash='1'.repeat(64),receipt='a'.repeat(36),source='int main(){return 42;}\n';
  let editor=source,calls=[];
  const panel=createDpmPanel({...nodes,document:{createElement:()=>make()},getEditorSnapshot:()=>({name:'editor.dur',text:editor}),api:{
    pickTestProject:async profile=>({selected:true,profile,name:'sample'}),
    inventoryProject:async()=>({ok:true,status:'locked',profile:'typed',receipt,report:{
      profile:'genesis-typed-project-inventory-v1',project:'sample',version:'0.1.0',manifest_format:2,lock_verified:true,
      manifest_sha256:hash,ir_sha256:hash,lock_sha256:hash,sources:[{file:'main.dur',sha256:hash}]
    }}),
    invalidateInventory:async()=>{calls.push('invalidate');},
    previewInventorySource:async(...args)=>{calls.push(args);return {ok:true,status:'previewed',profile:'typed',receipt,file:'main.dur',sha256:hash,text:source,stderr:''};}
  }});
  panel.open();nodes.profileSelect.value='typed';nodes.profileSelect.onchange();await nodes.pick.onclick();await nodes.inventory.onclick();
  const button=nodes.results.children.find(x=>x.className==='dpm-inventory-source').children.find(x=>x.className==='dpm-preview-button');
  const box=()=>nodes.results.children.find(x=>x.className==='dpm-source-preview');
  await button.onclick();
  let old=box().children[2],diff=box().children[3];
  old.onclick();assert.equal(diff.hidden,false);assert.equal(diff.children[2].textContent,'Точное совпадение текста');
  editor='int main(){return 41;}\n';panel.invalidateComparison();assert.equal(diff.hidden,true);assert.equal(diff.children.length,0);
  old.onclick();assert.match(diff.children[2].textContent,/Удалено: 1 · Добавлено: 1/);
  assert.deepEqual(calls,[[receipt,0]]);
  await button.onclick();diff=box().children[3];old.onclick();assert.equal(diff.hidden,true);
  box().children[2].onclick();assert.equal(diff.hidden,false);
  panel.close();old.onclick();assert.equal(nodes.results.children.length,0);
});
