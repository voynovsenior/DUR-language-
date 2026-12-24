'use strict';
// Explicit read-only compiler snapshot. Saving requires an opaque receipt
// and native Save As; never runs or certifies the intermediate text.
(function(root){
  const modes=new Map([
    ['ir','DURIR 8 i64-bool-checked\n'],['arm64-macos','arm64-apple-macosx11.0.0'],
    ['arm64-linux','aarch64-unknown-linux-gnu'],['x86_64-linux','x86_64-unknown-linux-gnu']
  ]);
  function createInspectPanel({api,panel,toggle,mode,start,save,status,output,getActive}){
    let visible=false,busy=false,saving=false,revision=0,receipt=null;
    function setStatus(text,cls=''){status.textContent=text;status.className=cls;}
    function clear(){
      const revoke=receipt!==null||busy||saving;receipt=null;output.textContent='';
      if(revoke)Promise.resolve(api.invalidateInspection()).catch(()=>{});
    }
    function sync(){
      panel.hidden=!visible;panel.setAttribute('aria-busy',String(busy||saving));
      toggle.setAttribute('aria-expanded',String(visible));
      start.disabled=mode.disabled=!visible||busy||saving;
      save.disabled=!visible||busy||saving||receipt===null;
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
          setStatus('Готово · '+name+' · только чтение · '+r.elapsed+' мс','ok');
        }else setStatus(r.stderr.slice(0,512)||'Инспекция недоступна.','error');
      }catch{if(!stale()){clear();setStatus('Инспекция не выполнена.','error');}}
      finally{busy=false;sync();}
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
    start.onclick=run;save.onclick=saveAs;mode.onchange=invalidate;sync();
    return {open,close,invalidate,run,saveAs};
  }
  if(typeof module==='object'&&module.exports)module.exports={createInspectPanel};
  else root.createInspectPanel=createInspectPanel;
})(typeof window==='object'?window:globalThis);
