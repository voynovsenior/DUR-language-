'use strict';
(function(root){
  function createShieldPanel({api,panel,toggle,check,run,fuel,slots,status,results,getActive,doc}){
    let visible=false,busy=false,revision=0;
    const valid=v=>typeof v==='string'&&/^[1-9][0-9]{0,4}$/.test(v)&&Number(v)<=65536;
    const clear=()=>results.replaceChildren();
    const set=(s,cls='')=>{status.textContent=s;status.className=cls;};
    const sync=()=>{panel.hidden=!visible;toggle.setAttribute('aria-expanded',String(visible));panel.setAttribute('aria-busy',String(busy));
      fuel.disabled=slots.disabled=!visible||busy;check.disabled=run.disabled=!visible||busy||!getActive()||!valid(fuel.value)||!valid(slots.value);};
    function invalidate(){
      revision++;clear();if(busy)Promise.resolve(api.invalidateShield()).catch(()=>{});
      if(visible)set('Снимок обновлён. Укажи лимиты и выбери действие.');sync();
    }
    function open(){visible=true;invalidate();}
    function close(){visible=false;invalidate();set('');}
    function line(label,value){const row=doc.createElement('div'),l=doc.createElement('strong'),v=doc.createElement('code');
      row.className='shield-row';l.textContent=label;v.textContent=String(value);row.append(l,v);results.append(row);}
    async function act(mode){
      const active=getActive();
      if(!visible||busy||!active||!valid(fuel.value)||!valid(slots.value))return;
      const snapshot=active.text,name=active.name,f=fuel.value,s=slots.value,ticket=++revision;
      clear();busy=true;set(mode==='check'?'Проверяется статическая граница…':'Проверка лимитов и явный запуск VM…');sync();
      const stale=()=>!visible||ticket!==revision||getActive()!==active||active.text!==snapshot||active.name!==name||fuel.value!==f||slots.value!==s;
      try{
        const r=await api.runShield(mode,snapshot,f,s);if(stale())return;
        if(!r?.ok){set(r?.message||'Shield не подтвердил снимок.','error');return;}
        const p=r.plan,v=r.run;
        if(p?.profile!=='genesis-typed-shield-v1'||p.budget!==Number(f)||p.slot_budget!==Number(s)||
           (mode==='check'?(r.status!=='checked'||v!==null):(!['returned','trapped'].includes(r.status)||v?.outcome!==r.status)))throw Error('report');
        set(mode==='check'?'Статическая граница принята · Код не запускался':r.status==='returned'?'VM вернула: '+v.value.int:'VM trap: '+v.trap.kind,r.status==='trapped'?'error':'ok');
        line('Снимок',name);line('Верхняя граница fuel',p.max_fuel+' / '+p.budget);
        line('Верхняя граница логических слотов',p.max_live_scalar_slots+' / '+p.slot_budget);
        line('Глубина вызовов',p.max_call_depth);line('Стек / кадр',p.max_frame_stack);line('Локальные слоты / кадр',p.max_frame_locals);
        if(mode==='run'){line('Fuel использовано',v.fuel_used);line('Фактический пик логических слотов',v.peak_live_scalar_slots);line('Результат / trap',r.status==='returned'?v.value.int:v.trap.kind);}
      }catch{if(!stale()){clear();set('Не удалось получить подтверждённый результат Shield/VM.','error');}}
      finally{busy=false;sync();}
    }
    check.onclick=()=>act('check');run.onclick=()=>act('run');
    fuel.addEventListener('input',invalidate);slots.addEventListener('input',invalidate);sync();
    return {open,close,invalidate};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={createShieldPanel};
  else root.createShieldPanel=createShieldPanel;
})(globalThis);
