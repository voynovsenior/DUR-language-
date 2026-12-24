'use strict';
// Accurate UTF-8 byte point to normalized textarea caret. A compiler point
// is not a diagnostic range; no token/underline is guessed.
(function(root){
  function diagnosticPoint(snapshot,byte){
    if(typeof snapshot!=='string'||!Number.isSafeInteger(byte)||byte<0)return null;
    let offset=0,index=0;const encoder=new TextEncoder();
    for(const scalar of snapshot){
      if(offset===byte)break;
      const bytes=encoder.encode(scalar).length;
      if(offset+bytes>byte)return null;
      offset+=bytes;index+=scalar.length;
    }
    if(offset!==byte||index>snapshot.length||(index>0&&snapshot[index-1]==='\r'&&snapshot[index]==='\n'))return null;
    const prefix=snapshot.slice(0,index).replace(/\r\n?/g,'\n'),lines=prefix.split('\n');
    return {caret:prefix.length,line:lines.length,column:Array.from(lines.at(-1)).length+1,byte};
  }
  function createDiagnosticPanel({api,panel,toggle,refreshButton,jump,status,detail,location,getActive,selectCaret,schedulerFactory}){
    let visible=false,current=null,point=null;
    const setStatus=(s,c='')=>{status.textContent=s;status.className=c;};
    function clear(){detail.textContent='';location.textContent='';point=null;jump.disabled=true;}
    function result(r){
      const snapshot=current;
      if(!visible||!snapshot||getActive()!==snapshot.doc||snapshot.doc.text!==snapshot.text)return;
      clear();
      if(r?.profile!=='typed'||!['valid','invalid','unavailable'].includes(r.status)||typeof r.message!=='string'||r.message.length>2048){
        setStatus('Проверка недоступна.','error');return;
      }
      detail.textContent=r.message;
      if(r.status==='valid'){
        setStatus('IR8: проверка пройдена · функций '+r.functions+' · код не запускался','ok');
      }else if(r.status==='invalid'){
        setStatus('IR8: ошибка компилятора','error');
        const position=diagnosticPoint(snapshot.text,r.byte);
        if(position){point={...position,snapshot};location.textContent='Байт '+position.byte+' · Строка '+position.line+', столбец '+position.column;jump.disabled=false;}
        else location.textContent='Компилятор не предоставил точную позицию.';
      }else setStatus('Проверка недоступна.','error');
    }
    const scheduler=schedulerFactory({request:(_,text)=>api.diagnoseTyped(text),pending:()=>{clear();setStatus('Проверка IR8…');},result,delay:350});
    function refresh(){
      if(!visible)return;
      const doc=getActive();
      if(!doc){scheduler.stop();clear();current=null;setStatus('Нет открытого документа.');return;}
      current={doc,text:doc.text};scheduler.refresh('typed',doc.text);
    }
    function open(){visible=true;panel.hidden=false;toggle.setAttribute('aria-expanded','true');refreshButton.disabled=false;refresh();}
    function close(){
      visible=false;panel.hidden=true;toggle.setAttribute('aria-expanded','false');refreshButton.disabled=true;scheduler.stop();current=null;clear();setStatus('');
      Promise.resolve(api.invalidateDiagnostics()).catch(()=>{});
    }
    function go(){
      if(!visible||!point||current!==point.snapshot||getActive()!==current.doc||current.doc.text!==current.text)return;
      if(!selectCaret(current.text,point.caret)){clear();setStatus('Снимок изменился.');}
    }
    refreshButton.onclick=refresh;jump.onclick=go;refreshButton.disabled=true;jump.disabled=true;
    return {open,close,refresh};
  }
  if(typeof module==='object'&&module.exports)module.exports={diagnosticPoint,createDiagnosticPanel};
  else root.createDiagnosticPanel=createDiagnosticPanel;
})(typeof globalThis==='object'?globalThis:this);
