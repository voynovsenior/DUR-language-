'use strict';
// Local, exact, case-sensitive search of the active textarea, not the filesystem.
(function(root){
  function matches(text,query){
    if(!query||query.length>256||text.length>65536)return [];
    const result=[];
    for(let i=0;(i=text.indexOf(query,i))!==-1;i+=query.length)result.push(i);
    return result;
  }
  function bindFind({source,bar,toggle,input,count,next,previous,close,doc}){
    let hits=[],index=-1;
    function status(){
      count.textContent=!input.value?'Введи текст':!hits.length?'Нет совпадений':(index<0?'Найдено: '+hits.length:(index+1)+' из '+hits.length);
      next.disabled=previous.disabled=!hits.length;
    }
    function refresh(){
      if(bar.hidden)return;
      hits=matches(source.value,input.value);index=-1;status();
    }
    function move(step){
      if(bar.hidden||!hits.length)return;
      if(index<0){
        if(step>0){index=hits.findIndex(x=>x>=source.selectionStart);if(index<0)index=0;}
        else{index=hits.findLastIndex(x=>x<source.selectionStart);if(index<0)index=hits.length-1;}
      }else index=(index+step+hits.length)%hits.length;
      const at=hits[index];source.focus();source.setSelectionRange(at,at+input.value.length);
      // The textarea overlays syntax colours; scroll both through its normal scroll event.
      const line=source.value.slice(0,at).split('\n').length-1;
      const height=parseFloat(root.getComputedStyle(source).lineHeight);
      if(Number.isFinite(height)&&(line*height<source.scrollTop||(line+1)*height>source.scrollTop+source.clientHeight))
        source.scrollTop=Math.max(0,line*height-source.clientHeight/2);
      status();
    }
    function hide(){bar.hidden=true;hits=[];index=-1;toggle.setAttribute('aria-expanded','false');source.focus();}
    function open(){const selection=source.value.slice(source.selectionStart,source.selectionEnd);
      if(selection&&selection.length<=256&&!/[\r\n]/.test(selection))input.value=selection;
      bar.hidden=false;toggle.setAttribute('aria-expanded','true');refresh();input.focus();input.select();}
    toggle.onclick=()=>bar.hidden?open():hide();close.onclick=hide;
    input.addEventListener('input',refresh);next.onclick=()=>move(1);previous.onclick=()=>move(-1);
    doc.addEventListener('keydown',e=>{
      if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.code==='KeyF'){e.preventDefault();open();return;}
      if(bar.hidden)return;
      if(e.key==='Escape'){e.preventDefault();hide();}
      else if(!e.altKey&&!e.ctrlKey&&!e.metaKey&&(e.key==='F3'||(e.key==='Enter'&&e.target===input))){e.preventDefault();move(e.shiftKey?-1:1);}
    });
    return {refresh};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={matches,bindFind};
  else root.bindEditorFind=bindFind;
})(globalThis);
