'use strict';
(function(root){
function createTrinityPanel({api,panel,toggle,vectorsPick,nodePick,vectorsName,nodeName,pin,run,status,results,getActive,doc}){
  let visible=false,busy=false,revision=0,vectors=null,node=null,supported=false;
  const valid=()=>/^[a-f0-9]{64}$/.test(pin.value);
  const set=(s,c='')=>{status.textContent=s;status.className=c;};
  const clear=()=>results.replaceChildren();
  const sync=()=>{panel.hidden=!visible;toggle.setAttribute('aria-expanded',String(visible));panel.setAttribute('aria-busy',String(busy));
    vectorsPick.disabled=nodePick.disabled=pin.disabled=!visible||busy||!supported;
    run.disabled=!visible||busy||!supported||!vectors||!node||!valid()||!getActive();};
  const invalidate=()=>{revision++;clear();if(busy)void Promise.resolve(api.invalidateTrinity()).catch(()=>{});
    if(visible&&supported)set('Выбери векторы и доверенный Node; введи независимый SHA-256.');sync();};
  const open=async()=>{visible=true;supported=false;invalidate();set('Проверяется доступность Native Trinity…');const rev=revision;
    try{const r=await api.trinitySupported();if(!visible||rev!==revision)return;supported=r===true;
      set(supported?'Выбери векторы и доверенный Node; введи независимый SHA-256.':'Native Trinity недоступна на этой платформе.','');}
    catch{if(visible&&rev===revision)set('Native Trinity недоступна.','error');}finally{sync();}};
  const close=()=>{visible=false;invalidate();set('');};
  async function pick(kind){
    if(!visible||busy||!supported)return;
    const rev=++revision;clear();busy=true;sync();
    try{const r=await api.pickTrinity(kind);if(!visible||rev!==revision)return;
      if(r?.selected&&typeof r.name==='string'){
        if(kind==='vectors'){vectors=r.name;vectorsName.textContent=vectors;}
        else{node=r.name;nodeName.textContent=node;pin.value='';}
        set('Выбор сохранён. Запуск только по кнопке.');
      }else if(!r?.canceled)set('Не удалось выбрать файл.','error');
    }catch{if(visible&&rev===revision)set('Не удалось выбрать файл.','error');}finally{busy=false;sync();}
  }
  function line(label,value){const row=doc.createElement('div'),l=doc.createElement('strong'),v=doc.createElement('code');
    row.className='shield-row';l.textContent=label;v.textContent=value;row.append(l,v);results.append(row);}
  async function act(){
    const a=getActive();if(!visible||busy||!supported||!vectors||!node||!valid()||!a)return;
    const text=a.text,p=pin.value,rev=++revision;busy=true;clear();set('Сравниваются выбранные векторы VM и Node…');sync();
    const stale=()=>!visible||rev!==revision||getActive()!==a||a.text!==text||pin.value!==p;
    try{const x=await api.runTrinity(text,p);if(stale())return;
      if(!x?.ok){set(x?.message||'Результат не подтверждён.','error');return;}
      const r=x.report;
      if(r?.profile!=='genesis-trinity-native-js-v1'||r.proof!==false||!['MATCHED_TESTS','FAILED','UNSUPPORTED'].includes(r.status))throw Error('report');
      set(r.status==='MATCHED_TESTS'?'MATCHED_TESTS · '+r.matched+' / '+r.vector_count+' · не доказательство':
        r.status==='FAILED'?'FAILED · обнаружено различие':'UNSUPPORTED · '+r.reason,r.status==='MATCHED_TESTS'?'ok':'error');
      line('Исходник',r.source_sha256||'нет');line('Векторы',r.vectors_sha256||'нет');line('Node SHA',r.node_sha256||'нет');
      line('IR SHA',r.ir_sha256||'нет');line('JavaScript SHA',r.javascript_sha256||'нет');
      for(const row of r.observations)line('#'+(row.index+1)+' '+row.function+' · '+(JSON.stringify(row.vm)===JSON.stringify(row.node)?'MATCH':'DIFF'),'VM '+JSON.stringify(row.vm)+' | Node '+JSON.stringify(row.node));
    }catch{if(!stale()){clear();set('Не удалось подтвердить отчёт Trinity.','error');}}finally{busy=false;sync();}
  }
  vectorsPick.onclick=()=>pick('vectors');nodePick.onclick=()=>pick('node');run.onclick=act;pin.addEventListener('input',invalidate);sync();
  return {open,close,invalidate};
}
if(typeof module!=='undefined'&&module.exports)module.exports={createTrinityPanel};else root.createTrinityPanel=createTrinityPanel;
})(globalThis);
