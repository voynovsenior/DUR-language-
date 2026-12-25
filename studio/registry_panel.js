'use strict';
(function(root){
  function createRegistryPanel({api,panel,toggle,rootPick,rootName,packagePick,packageName,pin,budget,publish,verify,run,status,results,doc}){
    let visible=false,busy=false,epoch=0,selectedRoot=false,selectedPackage=false;
    const valid=()=>/^[a-f0-9]{64}$/.test(pin.value)&&/^[1-9][0-9]{0,4}$/.test(budget.value)&&Number(budget.value)<=65536;
    const clear=()=>results.replaceChildren();
    const set=(s,cls='')=>{status.textContent=s;status.className=cls;};
    function sync(){
      panel.hidden=!visible;toggle.setAttribute('aria-expanded',String(visible));panel.setAttribute('aria-busy',String(busy));
      rootPick.disabled=!visible||busy;packagePick.disabled=!visible||busy||!selectedRoot;
      pin.disabled=budget.disabled=!visible||busy;
      verify.disabled=run.disabled=!visible||busy||!selectedRoot||!valid();publish.disabled=verify.disabled||!selectedPackage;
    }
    function reset(){
      epoch++;selectedRoot=selectedPackage=false;rootName.textContent='Не выбрана';packageName.textContent='Для публикации';
      pin.value=budget.value='';clear();Promise.resolve(api.invalidateRegistry()).catch(()=>{});sync();
    }
    function open(){visible=true;reset();set('Выбери существующий локальный реестр.');}
    function close(){visible=false;reset();set('');}
    function input(){epoch++;clear();if(visible)set('Укажи независимый SHA и бюджет, затем действие.');sync();}
    function line(label,value){
      const row=doc.createElement('div'),l=doc.createElement('strong'),v=doc.createElement('code');
      row.className='registry-row';l.textContent=label;v.textContent=String(value);row.append(l,v);results.append(row);
    }
    async function pick(kind){
      if(!visible||busy||(kind==='package'&&!selectedRoot))return;
      const ticket=++epoch;clear();busy=true;
      if(kind==='root'){selectedRoot=selectedPackage=false;rootName.textContent='Не выбрана';packageName.textContent='Для публикации';}
      else{selectedPackage=false;packageName.textContent='Для публикации';}
      pin.value='';set('Выбор файла или папки…');sync();
      try{
        const r=await (kind==='root'?api.pickRegistryRoot():api.pickRegistryPackage());
        if(!visible||ticket!==epoch)return;
        if(!r?.selected||typeof r.name!=='string'||!r.name||r.name.length>128){set('Выбор отменён или путь недоступен.');return;}
        if(kind==='root'){selectedRoot=true;rootName.textContent=r.name;}else{selectedPackage=true;packageName.textContent=r.name;}
        set('Выбор готов. SHA не вычисляется автоматически.');
      }catch{if(visible&&ticket===epoch)set('Путь недоступен.','error');}
      finally{busy=false;sync();}
    }
    async function act(mode){
      if(!visible||busy||!selectedRoot||!valid()||(mode==='publish'&&!selectedPackage))return;
      const ticket=++epoch,p=pin.value,b=budget.value;clear();busy=true;
      set(mode==='publish'?'Запрошена публикация одного объекта; закрытие панели её не отменяет.':mode==='verify'?'Проверяется пакет без запуска…':'Проверка pin и явный запуск VM…');sync();
      const stale=()=>!visible||ticket!==epoch||pin.value!==p||budget.value!==b;
      try{
        const r=await api.registryAction(mode,p,b);if(stale())return;
        if(!r?.ok){set(r?.message||'Действие не подтверждено.','error');return;}
        const report=r.report;
        const expected=mode==='publish'?'registry-published':'verified';
        if(!report||report.package_sha256!==p||report.budget!==Number(b)||
          (mode==='run-verified'?report.executed!==true||!['returned','trapped'].includes(r.status)||report.outcome!==r.status:report.executed!==false||report.action!==expected||r.status!==expected))throw Error('report');
        set(mode==='publish'?'Опубликован новый объект · Код не запускался':mode==='verify'?'Пакет проверен · Код не запускался':r.status==='returned'?'VM вернула: '+report.value.int:'VM trap: '+report.trap.kind,r.status==='trapped'?'error':'ok');
        line('Проект',report.project+' '+report.version);line('SHA-256 пакета',report.package_sha256);line('Lock SHA-256',report.lock_sha256);line('IR SHA-256',report.ir_sha256);
        line('Верхняя граница fuel',report.max_fuel+' / '+report.budget);line('Доверие','Не подпись / не изоляция ОС');
        if(mode==='publish')line('Новый объект',p+'.durpkg');
        if(mode==='run-verified'){line('Fuel использовано',report.fuel_used);line('Результат / trap',r.status==='returned'?report.value.int:report.trap.kind);}
      }catch{if(!stale()){clear();set(mode==='publish'?'Публикация не подтверждена. Проверь тот же SHA в реестре.':'Результат не подтверждён.','error');}}
      finally{busy=false;sync();}
    }
    rootPick.onclick=()=>pick('root');packagePick.onclick=()=>pick('package');
    publish.onclick=()=>act('publish');verify.onclick=()=>act('verify');run.onclick=()=>act('run-verified');
    pin.addEventListener('input',input);budget.addEventListener('input',input);sync();
    return {open,close};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={createRegistryPanel};else root.createRegistryPanel=createRegistryPanel;
})(globalThis);
