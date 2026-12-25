'use strict';
(function(root){
  function createSentinelPanel({api,panel,toggle,pick,status,summary,raw,doc}){
    let visible=false,busy=false,revision=0;
    const clear=()=>{summary.replaceChildren();raw.textContent='';};
    const sync=()=>{panel.hidden=!visible;toggle.setAttribute('aria-expanded',String(visible));pick.disabled=!visible||busy;panel.setAttribute('aria-busy',String(busy));};
    const set=(text)=>{status.textContent=text;};
    function open(){visible=true;revision++;clear();set('Выбери JSON-отчёт Sentinel. Studio не проверяет его доказательства.');sync();}
    function close(){visible=false;revision++;clear();set('');sync();}
    const el=(tag,text,cls)=>{const e=doc.createElement(tag);e.textContent=text;e.className=cls||'';return e;};
    async function choose(){
      if(!visible||busy)return;
      const request=++revision;clear();busy=true;set('Чтение выбранного файла…');sync();
      try{
        const r=await api.openSentinelReport();if(!visible||request!==revision)return;
        if(!r?.ok){set(r?.canceled?'Выбор отменён.':'Не удалось прочитать поддерживаемый отчёт Sentinel.');return;}
        const v=r.report;
        if(!v||typeof v.raw!=='string'||v.raw.length>65536||!Array.isArray(v.levels)||v.levels.length!==6||
           !/^[0-9a-f]{64}$/.test(v.hash)||typeof r.name!=='string')throw Error('report');
        set('Импортирован · Подлинность и доказательства НЕ проверены');
        summary.append(el('strong',r.name,'sentinel-name'),el('p',v.profile+' · '+v.function,'sentinel-meta'));
        summary.append(el('p','SHA-256 файла: '+v.hash,'sentinel-hash'));
        if(v.compiler)summary.append(el('p','Заявленный SHA-256 компилятора: '+v.compiler,'sentinel-hash'));
        for(const row of v.levels){
          const item=el('div','','sentinel-row');
          item.append(el('strong',row.name+' · В файле: '+row.status),el('p',row.scope));summary.append(item);
        }
        raw.textContent=v.raw;
      }catch{if(visible&&request===revision){clear();set('Не удалось прочитать поддерживаемый отчёт Sentinel.');}}
      finally{busy=false;sync();}
    }
    pick.onclick=choose;sync();return {open,close};
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={createSentinelPanel};
  else root.createSentinelPanel=createSentinelPanel;
})(globalThis);
