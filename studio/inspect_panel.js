'use strict';
// Explicit read-only compiler snapshot. Saving requires an opaque receipt
// and native Save As; never runs or certifies the intermediate text.
(function(root){
  const modes=new Map([
    ['ir','DURIR 8 i64-bool-checked\n'],['arm64-macos','arm64-apple-macosx11.0.0'],
    ['arm64-linux','aarch64-unknown-linux-gnu'],['x86_64-linux','x86_64-unknown-linux-gnu']
  ]);
  function scalarBoundary(text,index) {
    if(!Number.isSafeInteger(index)||index<0||index>text.length)return false;
    if(index===0||index===text.length)return true;
    const before=text.charCodeAt(index-1),after=text.charCodeAt(index);
    return !(before>=0xd800&&before<=0xdbff&&after>=0xdc00&&after<=0xdfff);
  }
  // Browser textarea normalizes CRLF/CR to LF. Preserve the exact source
  // snapshot relationship, and never select a split surrogate or CRLF pair.
  function editorSelection(snapshot,start,end,editorText) {
    if(typeof snapshot!=='string'||typeof editorText!=='string'||start>=end||
       !scalarBoundary(snapshot,start)||!scalarBoundary(snapshot,end))return null;
    if(editorText===snapshot)return [start,end];
    const normalized=snapshot.replace(/\r\n?/g,'\n');
    if(editorText!==normalized)return null;
    const split=i=>i>0&&snapshot[i-1]==='\r'&&snapshot[i]==='\n';
    if(split(start)||split(end))return null;
    return [snapshot.slice(0,start).replace(/\r\n?/g,'\n').length,
      snapshot.slice(0,end).replace(/\r\n?/g,'\n').length];
  }
  function validSourceSpans(rows,snapshot) {
    if(!Array.isArray(rows)||rows.length>128)return [];
    let previous='';
    const result=[], encoder=new TextEncoder();
    for(const row of rows){
      if(!row||Object.keys(row).length!==5||typeof row.name!=='string'||!/^[A-Za-z_][A-Za-z0-9_]{0,127}$/.test(row.name)||
        row.name<=previous||!scalarBoundary(snapshot,row.start)||!scalarBoundary(snapshot,row.end)||
        row.start>=row.end||!Number.isSafeInteger(row.byteStart)||!Number.isSafeInteger(row.byteEnd)||
        row.byteStart<0||row.byteEnd>65536||row.byteStart>=row.byteEnd||
        encoder.encode(snapshot.slice(0,row.start)).length!==row.byteStart||
        encoder.encode(snapshot.slice(0,row.end)).length!==row.byteEnd)return [];
      previous=row.name;
      result.push({name:row.name,byteStart:row.byteStart,byteEnd:row.byteEnd,start:row.start,end:row.end});
    }
    return result;
  }
  function createInspectPanel({api,panel,toggle,mode,start,save,status,output,getActive,spanSelect,jump,spanHint,document,selectRange}){
    let visible=false,busy=false,saving=false,revision=0,receipt=null,navigation=null;
    function setStatus(text,cls=''){status.textContent=text;status.className=cls;}
    function clear(){
      const revoke=receipt!==null||busy||saving;receipt=null;output.textContent='';
      navigation=null;spanSelect.replaceChildren();spanHint.textContent='';
      if(revoke)Promise.resolve(api.invalidateInspection()).catch(()=>{});
    }
    function sync(){
      panel.hidden=!visible;panel.setAttribute('aria-busy',String(busy||saving));
      toggle.setAttribute('aria-expanded',String(visible));
      start.disabled=mode.disabled=!visible||busy||saving;
      save.disabled=!visible||busy||saving||receipt===null;
      spanSelect.disabled=jump.disabled=!visible||busy||saving||!navigation;
    }
    function open(){visible=true;revision++;clear();setStatus('Выбери формат и нажми «Показать».');sync();}
    function close(){visible=false;revision++;clear();setStatus('');sync();}
    function invalidate(){revision++;clear();if(visible)setStatus('Снимок устарел. Нажми «Показать».');sync();}
    async function run(){
      const doc=getActive();
      if(!visible||busy||saving||!doc)return;
      const selected=mode.value,snapshot=doc.text,name=doc.name;
      if(!modes.has(selected)){clear();setStatus('Неизвестный вид инспекции.','error');return;}
      const ticket=++revision;clear();busy=true;setStatus('Компилятор формирует IR…');sync();
      const stale=()=>!visible||ticket!==revision||getActive()!==doc||doc.text!==snapshot||doc.name!==name;
      try{
        const r=await api.inspectTyped(selected,snapshot);
        if(stale())return;
        if(!r||r.mode!==selected||typeof r.ok!=='boolean'||typeof r.stdout!=='string'||
           typeof r.stderr!=='string'||!Number.isFinite(r.elapsed)||r.elapsed<0||
           (!r.ok&&r.stdout!==''))throw Error('Некорректный результат.');
        if(r.ok){
          const bytes=new TextEncoder().encode(r.stdout).length;
          const header=selected==='ir'?modes.get('ir'):
            '; DUR Genesis Turbo IR8 typed v1\nsource_filename = "genesis_typed"\ntarget triple = "'+modes.get(selected)+'"\n';
          if(!r.stdout.startsWith(header)||r.stderr!==''||bytes>(selected==='ir'?262144:2097152)||
             typeof r.receipt!=='string'||!/^[a-f0-9-]{36}$/.test(r.receipt))
            throw Error('Некорректный результат.');
          receipt=r.receipt;output.textContent=r.stdout;
          if(selected==='ir'){
            const spans=validSourceSpans(r.sourceSpans,snapshot);
            if(spans.length){
              navigation={doc,snapshot,name,receipt,spans};
              spanSelect.replaceChildren(...spans.map((span,index)=>{
                const option=document.createElement('option');option.value=String(index);
                option.textContent=span.name+' · '+span.byteStart+'–'+span.byteEnd+' байт';return option;
              }));
              spanSelect.value='0';
              spanHint.textContent='Границы терминального выражения/ветвей в текущем снимке.';
            }else spanHint.textContent='Диапазоны исходника недоступны.';
          }else spanHint.textContent='Переход к исходнику доступен только для DURIR 8.';
          setStatus('Готово · '+name+' · только чтение · '+r.elapsed+' мс','ok');
        }else setStatus(r.stderr.slice(0,512)||'Инспекция недоступна.','error');
      }catch{if(!stale()){clear();setStatus('Инспекция не выполнена.','error');}}
      finally{busy=false;sync();}
    }
    function navigate(){
      const nav=navigation;
      if(!visible||busy||saving||!nav||mode.value!=='ir'||nav.receipt!==receipt||
         getActive()!==nav.doc||nav.doc.text!==nav.snapshot||nav.doc.name!==nav.name){
        if(nav)invalidate();return;
      }
      const key=spanSelect.value;
      if(!/^(?:0|[1-9][0-9]{0,2})$/.test(key)||Number(key)>=nav.spans.length)return;
      const span=nav.spans[Number(key)];
      if(!selectRange(nav.snapshot,span.start,span.end)){invalidate();return;}
      setStatus('Исходник · '+span.name+' · байты '+span.byteStart+'–'+span.byteEnd,'ok');
    }
    async function saveAs(){
      if(!visible||busy||saving||receipt===null)return;
      const selected=receipt,ticket=revision;
      saving=true;setStatus('Выбери новое имя файла…');sync();
      try{
        const r=await api.saveInspection(selected);
        if(!visible||ticket!==revision||selected!==receipt)return;
        if(!r||typeof r.ok!=='boolean'||typeof r.message!=='string')throw Error('Некорректный результат сохранения.');
        if(r.ok&&r.status==='saved'&&typeof r.name==='string'&&r.name.length<=128)
          setStatus('Сохранено: '+r.name+' · только чтение','ok');
        else if(!r.ok&&r.status==='cancelled')setStatus('Сохранение отменено.');
        else if(!r.ok&&r.status==='error')setStatus(r.message.slice(0,512)||'Не удалось сохранить.','error');
        else throw Error('Некорректный результат сохранения.');
      }catch{if(visible&&ticket===revision)setStatus('Не удалось сохранить.','error');}
      finally{saving=false;sync();}
    }
    start.onclick=run;save.onclick=saveAs;jump.onclick=navigate;mode.onchange=invalidate;sync();
    return {open,close,invalidate,run,saveAs,navigate};
  }
  if(typeof module==='object'&&module.exports)module.exports={createInspectPanel,editorSelection,validSourceSpans};
  else {root.createInspectPanel=createInspectPanel;root.inspectionEditorSelection=editorSelection;}
})(typeof window==='object'?window:globalThis);
