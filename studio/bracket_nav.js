'use strict';
// Bounded lexical matching only: not a parser or a syntax validity claim.
(function(root){
  function matchingBracket(text,start,end=start){
    if(typeof text!=='string'||text.length>65536||!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||
       start<0||end<start||end>text.length||end-start>1)return null;
    const pairs={'(':')','[':']','{':'}'}, closes=new Set(Object.values(pairs)),stack=[],matches=new Map();
    let mode='code';
    for(let i=0;i<text.length;i++){
      const c=text[i],n=text[i+1];
      if(mode==='line'){if(c==='\n')mode='code';continue;}
      if(mode==='block'){if(c==='*'&&n==='/'){i++;mode='code';}continue;}
      if(mode==='"'||mode==="'"){if(c==='\\'){i++;continue;}if(c===mode)mode='code';continue;}
      if(c==='/'&&n==='/'){i++;mode='line';continue;}
      if(c==='/'&&n==='*'){i++;mode='block';continue;}
      if(c==='"'||c==="'"){mode=c;continue;}
      if(Object.hasOwn(pairs,c))stack.push([c,i]);
      else if(closes.has(c)){
        if(stack.length&&pairs[stack.at(-1)[0]]===c){
          const [,opener]=stack.pop();matches.set(opener,i);matches.set(i,opener);
        }else stack.length=0; // no cross-mismatch navigation
      }
    }
    const candidate=end>start?[start]:[start,start-1];
    for(const i of candidate)if(matches.has(i))return {from:i,to:matches.get(i)};
    return null;
  }
  function bindBracketNav({source,button,status,doc}){
    function clear(){status.textContent='';}
    function navigate(){
      const result=matchingBracket(source.value,source.selectionStart,source.selectionEnd);
      if(!result){status.textContent='Парная скобка рядом с курсором не найдена';return;}
      source.focus();source.setSelectionRange(result.to,result.to+1);
      const line=source.value.slice(0,result.to).split('\n').length-1,h=parseFloat(root.getComputedStyle(source).lineHeight);
      if(Number.isFinite(h)&&((line+1)*h>source.scrollTop+source.clientHeight||line*h<source.scrollTop))
        source.scrollTop=Math.max(0,line*h-source.clientHeight/2);
      status.textContent='Парная скобка выделена';
    }
    button.onclick=navigate;
    doc.addEventListener('keydown',e=>{
      if((e.ctrlKey||e.metaKey)&&e.shiftKey&&!e.altKey&&e.code==='KeyM'&&e.target===source){
        e.preventDefault();navigate();
      }
    });
    return {clear};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={matchingBracket,bindBracketNav};
  else root.bindBracketNav=bindBracketNav;
})(globalThis);
