'use strict';
// Selected-project DPM panel; no renderer-controlled filesystem path or command.
(function (root) {
  function createDpmPanel({api, panel, toggle, pick, run, inventory, profileSelect, selectedLabel, status, results, document}) {
    let visible=false, selected=null, busy=null, dirty=false, revision=0, profile="legacy";
    const profiles=Object.freeze({legacy:"Legacy · IR1–7",typed:"Typed · IR8"});
    const reportProfiles=Object.freeze({legacy:"genesis-project-test-v1",typed:"genesis-typed-project-test-v1"});
    const clipped=value=>String(value??'').slice(0,4096);
    const setStatus=(message,kind='')=>{
      status.className=kind;
      status.textContent=message;
    };
    const clear=()=>results.replaceChildren();
    function idleStatus(){
      if(busy) setStatus(busy==='pick'?'Выбор папки…':'Предыдущая операция завершается…');
      else if(dirty) setStatus('Есть несохранённые файлы. Сохрани их перед запуском.');
      else if(selected) setStatus('Проект выбран · Запусти тесты');
      else setStatus('Выбери папку проекта DPM с готовым lock-файлом.');
    }
    function sync(){
      selectedLabel.textContent=selected||'Проект не выбран';selectedLabel.title=selected||'';
      profileSelect.value=profile;profileSelect.disabled=!visible;
      profileSelect.setAttribute('data-profile',profile);
      pick.disabled=!!busy||!visible;
      run.disabled=!!busy||!visible||!selected||dirty;
      if(inventory)inventory.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';
      panel.setAttribute('aria-busy',String(!!busy));
      toggle.setAttribute('aria-expanded',String(visible));
    }
    function open(){
      visible=true;panel.hidden=false;idleStatus();sync();
    }
    function close(){
      // A child operation may still finish; never present a hidden or stale
      // result on reopening, and don't imply cancellation of the process.
      visible=false;panel.hidden=true;selected=null;revision++;clear();idleStatus();sync();
    }
    function setDirty(value){
      value=!!value;
      if(dirty===value)return;
      dirty=value;
      if(dirty){revision++;clear();}
      if(visible)idleStatus();
      sync();
    }
    function changeProfile(){
      const next=profileSelect.value;
      if(!visible){sync();return;}
      if(next!=='legacy'&&next!=='typed'){sync();return;}
      if(next===profile)return;
      profile=next;selected=null;revision++;clear();idleStatus();sync();
    }
    async function choose(){
      if(!visible||busy)return;
      busy='pick';selected=null;const request=++revision, requestedProfile=profile;clear();
      setStatus('Выбор папки…');sync();
      try{
        const result=await api.pickTestProject(requestedProfile);
        if(visible&&request===revision){
          if(result?.profile!==requestedProfile){
            setStatus('Профиль выбранного проекта не совпадает.','error');
          }else if(result?.selected===true&&typeof result.name==='string'&&result.name.length){
            selected=clipped(result.name);setStatus(dirty?'Есть несохранённые файлы. Сохрани их перед запуском.':'Проект выбран · Запусти тесты');
          }else if(result?.selected===false){
            setStatus('Выбор отменён · Проект не выбран.');
          }else setStatus('Не удалось выбрать проект.','error');
        }
      }catch(error){
        if(visible&&request===revision)setStatus('Ошибка выбора: '+clipped(error?.message||error),'error');
      }finally{
        busy=null;
        if(visible&&request!==revision)idleStatus();
        sync();
      }
    }
    const make=(tag,cls,text)=>{
      const element=document.createElement(tag);
      if(cls)element.className=cls;
      if(text!==undefined)element.textContent=text;
      return element;
    };
    function renderReport(result, requestedProfile){
      const report=result?.report;
      if(result?.profile!==requestedProfile||!report||report.profile!==reportProfiles[requestedProfile]||
          !['passed','failed'].includes(result.status)||result.ok!==(result.status==='passed')||report.status!==result.status||
          !Array.isArray(report.tests)||report.tests.length<1||report.tests.length>32||
          report.total!==report.tests.length||
          !Number.isSafeInteger(report.passed)||!Number.isSafeInteger(report.failed)||
          report.passed<0||report.failed<0||report.passed+report.failed!==report.total||
          (report.status==='passed')!==(report.failed===0)||
          report.tests.filter(test=>test?.status==='passed').length!==report.passed||
          !Number.isSafeInteger(report.fuel_used)||report.fuel_used<0||
          report.tests.some(test=>!test||typeof test.name!=='string'||
            !['passed','failed'].includes(test.status)||!['returned','trapped'].includes(test.outcome)||
            !Number.isSafeInteger(test.fuel_used)||test.fuel_used<0||
            (test.outcome==='returned'&&typeof test.value!=='string')||
            (test.status==='passed')!==(test.outcome==='returned'&&test.value==='0')||
            (test.outcome==='trapped'&&(!test.trap||typeof test.trap.kind!=='string')))){
        setStatus('Тесты не выполнены: '+clipped(result?.stderr||'Некорректный отчёт DPM'),'error');
        return;
      }
      const passed=result.status==='passed';
      setStatus((passed?'Тесты пройдены: ':'Есть ошибки: ')+report.passed+'/'+report.total+
        ' · не пройдено '+report.failed+' · fuel '+report.fuel_used,passed?'ok':'error');
      const heading=make('div','dpm-report-heading',profiles[requestedProfile]+' · '+clipped(report.project)+' · '+clipped(report.version));
      heading.setAttribute('role','presentation');
      results.append(heading);
      for(const test of report.tests){
        const row=make('div','dpm-test');
        row.setAttribute('role','listitem');
        const line=make('div','dpm-test-line');
        line.append(make('strong','dpm-test-name',clipped(test.name)),
          make('span','dpm-test-status '+(test.status==='passed'?'ok':'error'),
            test.status==='passed'?'ПРОЙДЕН':'НЕ ПРОЙДЕН'));
        const description=test.outcome==='returned'?'Значение: '+clipped(test.value):
          'Ловушка: '+clipped(test.trap.kind)+' · '+clipped(test.trap.function)+' · pc '+clipped(test.trap.pc);
        row.append(line,make('div','dpm-test-detail',description+' · fuel '+test.fuel_used));
        results.append(row);
      }
    }
    function renderInventory(result){
      const report=result?.report;
      const sha=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
      const file=s=>typeof s==='string'&&/^[a-z][a-z0-9_-]{0,63}\.dur$/.test(s);
      if(result?.profile!=='typed'||result.ok!==true||result.status!=='locked'||!report||
         report.profile!=='genesis-typed-project-inventory-v1'||report.lock_verified!==true||
         ![2,3].includes(report.manifest_format)||typeof report.project!=='string'||typeof report.version!=='string'||
         !sha(report.manifest_sha256)||!sha(report.ir_sha256)||!sha(report.lock_sha256)||!Array.isArray(report.sources)||
         (report.manifest_format===2?report.sources.length!==1:report.sources.length<2||report.sources.length>8)||
         report.sources.some((e,i)=>!e||!file(e.file)||!sha(e.sha256)||
           report.sources.slice(0,i).some(p=>p?.file===e.file)||(i>1&&e.file<=report.sources[i-1].file))){
        setStatus('Состав не подтверждён: '+clipped(result?.stderr||'Некорректный отчёт DPM'),'error');return;
      }
      setStatus('Lock проверен · DURPROJECT '+report.manifest_format+' · исходников: '+report.sources.length,'ok');
      const heading=make('div','dpm-report-heading','Typed · IR8 · '+clipped(report.project)+' · '+clipped(report.version));
      results.append(heading);
      for(const [label,digest] of [['Manifest',report.manifest_sha256],['IR8',report.ir_sha256],['Lock',report.lock_sha256]]){
        const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','',digest));results.append(row);
      }
      report.sources.forEach((entry,index)=>{
        const row=make('div','dpm-inventory-source');row.setAttribute('role','listitem');
        row.append(make('strong','dpm-inventory-file',(index===0?'Entry · ':'Module · ')+entry.file),make('code','dpm-inventory-hash',entry.sha256));
        results.append(row);
      });
    }
    async function inspectInventory(){
      if(!visible||busy||dirty||!selected||profile!=='typed')return;
      busy='inventory';const request=++revision;clear();
      setStatus('Проверяется lock и состав проекта…');sync();
      try{
        const result=await api.inventoryProject('typed');
        if(visible&&request===revision)renderInventory(result);
      }catch{if(visible&&request===revision)setStatus('Не удалось проверить состав проекта.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function execute(){
      if(!visible||busy||dirty||!selected)return;
      busy='run';const request=++revision, requestedProfile=profile;clear();
      setStatus('Выполняются тесты проекта…');sync();
      try{
        const result=await api.testProject(requestedProfile);
        if(visible&&request===revision)renderReport(result,requestedProfile);
      }catch(error){
        if(visible&&request===revision)setStatus('Тесты не выполнены: '+clipped(error?.message||error),'error');
      }finally{
        busy=null;
        if(visible&&request!==revision)idleStatus();
        sync();
      }
    }
    pick.onclick=choose;run.onclick=execute;if(inventory)inventory.onclick=inspectInventory;profileSelect.onchange=changeProfile;sync();
    return Object.freeze({open,close,setDirty});
  }
  if(typeof module==='object'&&module.exports)module.exports={createDpmPanel};
  else root.createDpmPanel=createDpmPanel;
})(typeof globalThis==='object'?globalThis:this);
