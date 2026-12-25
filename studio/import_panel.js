'use strict';
// Recovered source is a read-only text preview. Never pass it to the active
// editor, build/run path, clipboard, or file writer implicitly.
(function(root){
  const LANGS=['c','rust','python','go','javascript','java','typescript'],MODES=['source','metadata'];
  function createImportPanel({api,panel,toggle,mode,language,jsOption,javaOption,tsOption,start,status,output,hint}){
    let visible=false,busy=false,revision=0;
    const sourceOnly=()=>mode.value==='metadata'&&['javascript','java','typescript'].includes(language.value);
    const sourceOnlyMessage=()=> (language.value==='java'?'Java: только примитивный исходник':language.value==='typescript'?'TypeScript: только явно типизированный скалярный исходник':'JavaScript: только аннотированный исходник')+', без IR8 metadata.';
    function setStatus(text,cls=''){status.textContent=text;status.className=cls;}
    function clear(){output.textContent='';}
    function sync(){
      panel.hidden=!visible;panel.setAttribute('aria-busy',String(busy));
      toggle.setAttribute('aria-expanded',String(visible));
      mode.disabled=language.disabled=!visible||busy;
      if(jsOption)jsOption.disabled=mode.value==='metadata';
      if(javaOption)javaOption.disabled=mode.value==='metadata';
      if(tsOption)tsOption.disabled=mode.value==='metadata';
      start.disabled=!visible||busy||sourceOnly();
      hint.textContent=mode.value==='metadata'
        ?'Неизменённый экспорт до 2 МиБ и соответствующий .durir до 256 КиБ.'
        :language.value==='javascript'?'Только канонические JSDoc bigint/boolean, .js или .mjs до 64 КиБ, без запуска. Произвольный JS и обычный экспорт не импортируются.':language.value==='java'?'Один public final class с public static long/boolean методами; имя .java должно соответствовать классу, до 64 КиБ. Без объектов, произвольных Java-программ, metadata и запуска.':language.value==='typescript'?'Только явно типизированные bigint/boolean функции и локальные значения, .ts или .mts до 64 КиБ. Без произвольных TS-программ, metadata и запуска.':'Поддерживаемое подмножество исходного языка, файл до 64 КиБ.';
    }
    function open(){visible=true;revision++;clear();setStatus(sourceOnly()?sourceOnlyMessage():'Выбери режим и язык.',sourceOnly()?'error':'');sync();}
    function close(){visible=false;revision++;clear();setStatus('');sync();}
    function changed(){revision++;clear();setStatus(sourceOnly()?sourceOnlyMessage():'Выбери файлы заново.',sourceOnly()?'error':'');sync();}
    async function run(){
      if(!visible||busy)return;
      const selectedMode=mode.value,selectedLanguage=language.value;
      if(!MODES.includes(selectedMode)||!LANGS.includes(selectedLanguage)||(selectedMode==='metadata'&&['javascript','java','typescript'].includes(selectedLanguage))){
        clear();setStatus('Недопустимый режим или язык.','error');return;
      }
      const ticket=++revision;busy=true;clear();
      setStatus('Выбор файлов и локальный импорт…');sync();
      try{
        const r=await api.importTypedFiles(selectedMode,selectedLanguage);
        if(!visible||ticket!==revision)return;
        if(!r||r.mode!==selectedMode||r.language!==selectedLanguage||typeof r.ok!=='boolean'||
          typeof r.stdout!=='string'||typeof r.stderr!=='string'||
          !Number.isFinite(r.elapsed)||r.elapsed<0||
          (r.ok?(r.status!=='imported'||!r.stdout.trim()||r.stderr!==''||
            new TextEncoder().encode(r.stdout).length>65536):
            (!['error','cancelled'].includes(r.status)||r.stdout!=='')))
          throw Error('Некорректный результат импорта.');
        if(r.ok){output.textContent=r.stdout;setStatus('Импорт готов · только чтение · '+r.elapsed+' мс','ok');}
        else if(r.status==='cancelled')setStatus('Выбор отменён.');
        else setStatus(r.stderr.slice(0,512)||'Импорт недоступен.','error');
      }catch{if(visible&&ticket===revision){clear();setStatus('Импорт не выполнен.','error');}}
      finally{busy=false;sync();}
    }
    mode.onchange=language.onchange=changed;start.onclick=run;sync();
    return {open,close,run};
  }
  if(typeof module==='object'&&module.exports)module.exports={createImportPanel};
  else root.createImportPanel=createImportPanel;
})(typeof window==='object'?window:globalThis);
