'use strict';
// This is an explicit read-only compiler snapshot. It never writes, runs,
// compiles to an executable, or certifies the displayed intermediate text.
(function(root){
  const modes=new Map([
    ['ir','DURIR 8 i64-bool-checked\n'],['arm64-macos','arm64-apple-macosx11.0.0'],
    ['arm64-linux','aarch64-unknown-linux-gnu'],['x86_64-linux','x86_64-unknown-linux-gnu']
  ]);
  function createInspectPanel({api,panel,toggle,mode,start,status,output,getActive}){
    let visible=false,busy=false,revision=0;
    function setStatus(text,cls=''){status.textContent=text;status.className=cls;}
    function clear(){output.textContent='';}
    function sync(){
      panel.hidden=!visible;panel.setAttribute('aria-busy',String(busy));
      toggle.setAttribute('aria-expanded',String(visible));
      start.disabled=mode.disabled=!visible||busy;
    }
    function open(){visible=true;revision++;clear();setStatus('Выбери формат и нажми «Показать».');sync();}
    function close(){visible=false;revision++;clear();setStatus('');sync();}
    function invalidate(){revision++;clear();if(visible)setStatus('Снимок устарел. Нажми «Показать».');sync();}
    async function run(){
      const doc=getActive();
      if(!visible||busy||!doc)return;
      const selected=mode.value,snapshot=doc.text,name=doc.name;
      if(!modes.has(selected)){clear();setStatus('Неизвестный вид инспекции.','error');return;}
      const ticket=++revision;busy=true;clear();setStatus('Компилятор формирует IR…');sync();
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
          if(!r.stdout.startsWith(header)||r.stderr!==''||bytes>(selected==='ir'?262144:2097152))
            throw Error('Некорректный результат.');
          output.textContent=r.stdout;
          setStatus('Готово · '+name+' · только чтение · '+r.elapsed+' мс','ok');
        }else setStatus(r.stderr.slice(0,512)||'Инспекция недоступна.','error');
      }catch{if(!stale()){clear();setStatus('Инспекция не выполнена.','error');}}
      finally{busy=false;sync();}
    }
    start.onclick=run;mode.onchange=invalidate;sync();
    return {open,close,invalidate,run};
  }
  if(typeof module==='object'&&module.exports)module.exports={createInspectPanel};
  else root.createInspectPanel=createInspectPanel;
})(typeof window==='object'?window:globalThis);
