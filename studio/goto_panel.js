'use strict';
// Browser textarea offsets are UTF-16. User coordinates count Unicode code points.
(function(root){
  function coordinate(text,offset){
    if(typeof text!=='string'||!Number.isSafeInteger(offset)||offset<0||offset>text.length)return null;
    const prefix=text.slice(0,offset),lines=prefix.split('\n');
    return [lines.length,Array.from(lines.at(-1)).length+1];
  }
  function offsetAt(text,target){
    if(typeof text!=='string'||text.length>65536||typeof target!=='string'||!/^[1-9][0-9]{0,4}(?::[1-9][0-9]{0,4})?$/.test(target))return null;
    const [line,column=1]=target.split(':').map(Number),lines=text.split('\n');
    if(line>lines.length)return null;
    const parts=Array.from(lines[line-1]);
    if(column>parts.length+1)return null;
    let offset=0;for(let i=0;i<line-1;i++)offset+=lines[i].length+1;
    return offset+parts.slice(0,column-1).join('').length;
  }
  function bindGoto({source,bar,toggle,input,submit,status,close,doc}){
    let snapshot=null;
    const hide=(focus=true)=>{bar.hidden=true;snapshot=null;toggle.setAttribute('aria-expanded','false');status.textContent='';if(focus)source.focus();};
    function open(){snapshot=source.value;bar.hidden=false;toggle.setAttribute('aria-expanded','true');
      input.value=coordinate(snapshot,source.selectionStart)?.join(':')||'1:1';status.textContent='';input.focus();input.select();}
    function navigate(){
      if(bar.hidden)return;
      if(source.value!==snapshot){hide();return;}
      const offset=offsetAt(snapshot,input.value);
      if(offset===null){status.textContent='Строка или столбец вне файла';return;}
      const line=coordinate(snapshot,offset)[0]-1;
      hide();source.setSelectionRange(offset,offset);
      const h=parseFloat(root.getComputedStyle(source).lineHeight);
      if(Number.isFinite(h))source.scrollTop=Math.max(0,line*h-source.clientHeight/2);
    }
    toggle.onclick=()=>bar.hidden?open():hide();close.onclick=()=>hide();
    submit.onclick=navigate;input.addEventListener('input',()=>{status.textContent='';});
    doc.addEventListener('keydown',e=>{
      if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.code==='KeyG'){e.preventDefault();open();}
      else if(!bar.hidden&&e.target===input&&e.key==='Escape'){e.preventDefault();hide();}
      else if(!bar.hidden&&e.target===input&&e.key==='Enter'){e.preventDefault();navigate();}
    });
    return {invalidate:()=>{if(!bar.hidden)hide(false);}};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={coordinate,offsetAt,bindGoto};
  else{root.editorCoordinate=coordinate;root.bindEditorGoto=bindGoto;}
})(globalThis);
