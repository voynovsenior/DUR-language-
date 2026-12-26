'use strict';
(function(){
 const $=id=>document.getElementById(id);
 function bind(){
  let epoch=0,busy=false,picks={},nativeSupported=false,priorMode='python';
  const panel=$('phase80Panel'),toggle=$('phase80Toggle'),mode=$('phase80Mode'),pin=$('phase80Pin'),second=$('phase80Second'),budget=$('phase80Budget'),run=$('phase80Run'),status=$('phase80Status'),output=$('phase80Output');
  const readMetadata=()=>['metadata','registry-metadata'].includes(mode.value);
  const nativeMode=()=>mode.value==='python'||mode.value==='cpp-trinity';
  const required=()=>mode.value==='cpp-trinity'?['project','exported','vectors','compiler']:mode.value==='python'?['project','exported','vectors','interpreter']:mode.value==='metadata'?['package']:mode.value==='registry-metadata'?['registry']:mode.value==='registry-verify-metadata'?['registry','metadata']:['package','metadata'];
  const valid=s=>/^[a-f0-9]{64}$/.test(s);
  function sync(){
   const req=required();
   $('phase80-exported').textContent=mode.value==='cpp-trinity'?'Точный экспорт C++17':'Точный экспорт Python';
   for(const k of ['project','exported','vectors','interpreter','compiler','package','metadata','registry']){$('phase80-'+k).hidden=!req.includes(k);$('phase80-'+k+'Name').hidden=!req.includes(k);$('phase80-'+k).disabled=busy;}
   mode.disabled=pin.disabled=second.disabled=budget.disabled=busy;
   second.hidden=readMetadata();budget.hidden=nativeMode();
   run.disabled=busy||nativeMode()&&!nativeSupported||!req.every(k=>picks[k])||!valid(pin.value)||!readMetadata()&&!valid(second.value)||!nativeMode()&&(!/^[1-9][0-9]{0,4}$/.test(budget.value)||Number(budget.value)>65536);
   run.textContent=mode.value==='cpp-trinity'?'Сравнить — компилировать и запустить C++17':mode.value==='python'?'Сравнить — запустить выбранный Python':'Проверить — без запуска';
   second.placeholder=mode.value==='cpp-trinity'?'Независимый SHA-256 компилятора':mode.value==='python'?'SHA-256 Python':'SHA-256 metadata';
  }
  function invalidate(){epoch++;output.textContent='';status.textContent=nativeMode()&&!nativeSupported?'Недоступно: нужна Linux x64/ARM64.':'Выбери собственные файлы и независимо полученные SHA-256.';status.className='';sync();}
  toggle.onclick=()=>{panel.hidden=!panel.hidden;toggle.setAttribute('aria-expanded',String(!panel.hidden));if(panel.hidden){picks={};pin.value=second.value='';for(const k of Object.keys(labels))$('phase80-'+k+'Name').textContent='Не выбран';void window.studio.phase80Reset();}invalidate();};
  const labels={project:'project',exported:'exported',vectors:'vectors',interpreter:'interpreter',compiler:'compiler',package:'package',metadata:'metadata',registry:'registry'};
  for(const k of Object.keys(labels))$('phase80-'+k).onclick=async()=>{
   if(busy)return;if(k==='compiler'||k==='interpreter')second.value='';delete picks[k];$('phase80-'+k+'Name').textContent='Не выбран';invalidate();const ticket=epoch;busy=true;sync();
   try{const r=await window.studio.phase80Pick(k);if(ticket===epoch&&r?.selected){picks[k]=true;$('phase80-'+k+'Name').textContent=r.name;}}catch{}finally{busy=false;sync();}
  };
  mode.onchange=()=>{if(mode.value==='cpp-trinity'||priorMode==='cpp-trinity')second.value='';priorMode=mode.value;invalidate();};pin.oninput=second.oninput=budget.oninput=invalidate;
  void window.studio.phase80NativeSupported().then(s=>{nativeSupported=s===true;sync();if(!panel.hidden&&nativeMode()&&!nativeSupported)invalidate();}).catch(()=>{});
  run.onclick=async()=>{if(run.disabled)return;invalidate();const ticket=epoch,m=mode.value;busy=true;sync();status.textContent='Проверяется…';
   try{const r=await window.studio.phase80Act(m,pin.value,second.value,budget.value);if(ticket!==epoch)return;
    if(!r?.ok){status.textContent=r?.message||'Проверка отклонена';status.className='error';return;}
    status.textContent=m==='python'||m==='cpp-trinity'?r.report.status+' · '+r.report.matched+' / '+r.report.vector_count+' · не доказательство':['metadata','registry-metadata'].includes(m)?'Канонические метаданные · только чтение':'Точное совпадение · без запуска, подписи и установки';
    status.className=(m==='python'||m==='cpp-trinity')&&r.report.status!=='MATCHED_TESTS'?'error':'ok';output.textContent=typeof r.report==='string'?r.report:JSON.stringify(r.report,null,2);
   }catch{if(ticket===epoch){status.textContent='Проверка отклонена';status.className='error';}}finally{busy=false;sync();}
  };sync();
 }
 if(typeof document!=='undefined')document.addEventListener('DOMContentLoaded',bind);
})();
