'use strict';
// Navigation is display-only through actual VM snapshots. No new VM calls
// from step/back/jump and no mutable state is synthesized.
(function(root){
  function formatCell(cell){return Object.hasOwn(cell,'int')?'i64: '+cell.int:'bool: '+String(cell.bool);}
  function createTimePanel({api,panel,toggle,start,first,back,next,last,position,status,summary,event,stack,locals,getActive}){
    let visible=false,busy=false,revision=0,timeline=null,index=0;
    function setStatus(s,c=''){status.textContent=s;status.className=c;}
    function clear(){
      timeline=null;index=0;summary.textContent='';event.textContent='';stack.textContent='';locals.textContent='';position.textContent='—';
      if(busy)Promise.resolve(api.invalidateTrace()).catch(()=>{});
    }
    function sync(){
      panel.hidden=!visible;toggle.setAttribute('aria-expanded',String(visible));panel.setAttribute('aria-busy',String(busy));
      start.disabled=!visible||busy;const n=timeline?.trace?.length||0;
      first.disabled=back.disabled=!visible||busy||!n||index===0;
      next.disabled=last.disabled=!visible||busy||!n||index>=n-1;
    }
    function open(){visible=true;revision++;clear();setStatus('Нажми «Записать VM», чтобы выполнить текущий буфер в ограниченной typed VM.');sync();}
    function close(){visible=false;revision++;clear();setStatus('');sync();}
    function invalidate(){revision++;clear();if(visible)setStatus('Снимок устарел. Запиши VM заново.');sync();}
    function render(){
      const e=timeline.trace[index];
      position.textContent=(index+1)+' / '+timeline.trace.length;
      event.textContent=e.function+' · pc '+e.pc+' · '+e.phase+' · '+e.op+'\nГлубина: '+e.depth+' · fuel: '+e.fuel_used+
        '\nДиапазон функции (байты): '+e.span[0]+'–'+e.span[1];
      stack.textContent=e.stack.length?e.stack.map((v,i)=>i+': '+formatCell(v)).join('\n'):'[пусто]';
      locals.textContent=e.locals.length?e.locals.map((v,i)=>i+': '+formatCell(v)).join('\n'):'[пусто]';
      sync();
    }
    async function record(){
      const doc=getActive();if(!visible||busy||!doc)return;
      const snapshot=doc.text,name=doc.name,ticket=++revision;clear();busy=true;
      setStatus('VM записывает снимки…');sync();
      const stale=()=>!visible||ticket!==revision||getActive()!==doc||doc.text!==snapshot||doc.name!==name;
      try{
        const r=await api.traceTyped(snapshot);
        if(stale())return;
        if(!r?.ok||r.profile!=='typed'||r.stderr!==''||r.report?.profile!=='genesis-typed-vm-v1'||
           !Array.isArray(r.report.trace)||r.report.trace.length<1||r.report.trace.length>512){
          setStatus(String(r?.stderr||'Некорректная запись.').slice(0,512),'error');return;
        }
        timeline=r.report;index=0;
        const outcome=timeline.outcome==='returned'?'Возврат: '+formatCell(timeline.value):
          'Ловушка: '+timeline.trap.kind+' · '+timeline.trap.function+' pc '+timeline.trap.pc;
        summary.textContent=outcome+' · Всего fuel: '+timeline.fuel_used+
          (timeline.trace_truncated?' · ОБРЕЗАНО: доступен только записанный префикс':' · Полная запись');
        setStatus('Запись готова · '+name+' · Только просмотр',timeline.outcome==='trapped'?'error':'ok');
        render();
      }catch{if(!stale()){clear();setStatus('Не удалось записать VM.','error');}}
      finally{busy=false;sync();}
    }
    function move(to){if(!visible||busy||!timeline||!Number.isInteger(to)||to<0||to>=timeline.trace.length)return;index=to;render();}
    start.onclick=record;first.onclick=()=>move(0);back.onclick=()=>move(index-1);next.onclick=()=>move(index+1);last.onclick=()=>move((timeline?.trace.length||0)-1);sync();
    return {open,close,invalidate};
  }
  if(typeof module==='object'&&module.exports)module.exports={createTimePanel,formatCell};
  else root.createTimePanel=createTimePanel;
})(typeof globalThis==='object'?globalThis:this);
