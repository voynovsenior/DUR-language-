'use strict';
// Recovered source is a read-only text preview. Never pass it to the active
// editor, build/run path, clipboard, or file writer implicitly.
(function(root){
  const LANGS=['c','rust','python','go','javascript','java','typescript','kotlin','csharp','swift','zig','cpp','wat'],MODES=['source','metadata'];
  function createImportPanel({api,panel,toggle,mode,language,jsOption,javaOption,tsOption,kotlinOption,csharpOption,swiftOption,zigOption,cppOption,watOption,start,status,output,hint,projectControls,projectPin,projectName,projectStart,projectLang,projectHint}){
    let visible=false,busy=false,revision=0;
    const sourceOnly=()=>mode.value==='metadata'&&['javascript','java','typescript','kotlin','csharp','swift','zig','cpp','wat'].includes(language.value);
    const sourceOnlyMessage=()=> (language.value==='wat'?'WAT: только ограниченный текстовый модуль':language.value==='cpp'?'C++17: только явно типизированный скалярный исходник':language.value==='zig'?'Zig: только явно типизированный скалярный исходник':language.value==='swift'?'Swift: только явно типизированный скалярный исходник':language.value==='csharp'?'C#: только явно типизированный скалярный исходник':language.value==='kotlin'?'Kotlin: только явно типизированный скалярный исходник':language.value==='java'?'Java: только примитивный исходник':language.value==='typescript'?'TypeScript: только явно типизированный скалярный исходник':'JavaScript: только аннотированный исходник')+', без IR8 metadata.';
    function setStatus(text,cls=''){status.textContent=text;status.className=cls;}
    function clear(){output.textContent='';}
    const projectLanguage=()=>projectLang?.value||'go';
    const validProject=()=>['go','rust','c','python','typescript','javascript','cpp'].includes(projectLanguage())&&/^[a-f0-9]{64}$/.test(projectPin?.value||'')&&/^[a-z][a-z0-9_-]{0,63}$/.test(projectName?.value||'')&&!/^(con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(projectName.value);
    function sync(){
      panel.hidden=!visible;panel.setAttribute('aria-busy',String(busy));
      toggle.setAttribute('aria-expanded',String(visible));
      mode.disabled=language.disabled=!visible||busy;
      if(jsOption)jsOption.disabled=mode.value==='metadata';
      if(javaOption)javaOption.disabled=mode.value==='metadata';
      if(tsOption)tsOption.disabled=mode.value==='metadata';
      if(kotlinOption)kotlinOption.disabled=mode.value==='metadata';
      if(csharpOption)csharpOption.disabled=mode.value==='metadata';
      if(swiftOption)swiftOption.disabled=mode.value==='metadata';
      if(zigOption)zigOption.disabled=mode.value==='metadata';
      if(cppOption)cppOption.disabled=mode.value==='metadata';
      if(watOption)watOption.disabled=mode.value==='metadata';
      start.disabled=!visible||busy||sourceOnly();
      if(projectStart){projectPin.disabled=projectName.disabled=!visible||busy;projectStart.disabled=!visible||busy||!validProject();if(projectLang)projectLang.disabled=!visible||busy;if(projectHint)projectHint.textContent=projectLanguage()==='cpp'?'C++17: cpp.import (CPPSOURCEPROJECT 1, namespace dur_source, обязательный durproject.hpp, entry lib.cpp и 1–7 modules с SHA-256). Только канонический заголовок и проверяемые скалярные функции. Без компиляции, выполнения, сети или автоматического открытия.':projectLanguage()==='javascript'?'JavaScript: javascript.import (JAVASCRIPTSOURCEPROJECT 1, modules independent, entry durmain.mjs, 1–7 durunit*.mjs с SHA-256). Поддерживаемые скалярные функции с JSDoc, точные локальные .mjs ESM импорты. Без запуска Node, установки, сети или автоматического открытия.':projectLanguage()==='typescript'?'TypeScript: typescript.import (TYPESCRIPTSOURCEPROJECT 1, modules independent, entry durmain.mts, 1–7 durunit*.mts с SHA-256). Поддерживаемые скалярные функции, точные локальные .mjs ESM импорты. Без компиляции TypeScript, запуска Node, установки, сети или автоматического открытия.':projectLanguage()==='python'?'Python: python.import (PYTHONSOURCEPROJECT 1, modules independent, entry durmain.py, 1–7 durunit*.py с SHA-256). Только поддерживаемые скалярные функции и явные локальные from-import. Без запуска Python, установки, сети или автоматического открытия.':projectLanguage()==='c'?'C11: c.import (CSOURCEPROJECT 1, library durproject, обязательный durproject.h, entry lib.c и 1–7 modules с SHA-256). Только канонический заголовок, без произвольного препроцессора, зависимости, запуска или сети.':projectLanguage()==='rust'?'Rust: rust.import (RUSTSOURCEPROJECT 1, crate durproject, entry lib.rs и 1–7 modules с SHA-256). Только канонические локальные include!, без Cargo, запуска, сети или автоматического открытия.':'Go: go.import (GOSOURCEPROJECT 1, package durproject, entry + 1–7 modules с SHA-256). Без запуска, сети или автоматического открытия. Независимый SHA-256; исходная папка не изменяется.';}
      hint.textContent=mode.value==='metadata'
        ?'Неизменённый экспорт до 2 МиБ и соответствующий .durir до 256 КиБ.'
        :language.value==='javascript'?'Только канонические JSDoc bigint/boolean, .js или .mjs до 64 КиБ, без запуска. Произвольный JS и обычный экспорт не импортируются.':language.value==='java'?'Один public final class с public static long/boolean методами; имя .java должно соответствовать классу, до 64 КиБ. Без объектов, произвольных Java-программ, metadata и запуска.':language.value==='typescript'?'Только явно типизированные bigint/boolean функции и локальные значения, .ts или .mts до 64 КиБ. Без произвольных TS-программ, metadata и запуска.':language.value==='kotlin'?'Только явно типизированные top-level fun Long/Boolean, локальные val/var, .kt до 64 КиБ; ограниченная арифметика, без package/import, комментариев, произвольных Kotlin-программ, metadata и запуска.':language.value==='csharp'?'Один public static class, методы public static long/bool, .cs до 64 КиБ. Ограниченная арифметика, без произвольных C#-проектов, metadata и запуска.':language.value==='swift'?'Только скалярные func Int64/Bool, аргументы без меток (_), явные литералы Int64(...), .swift до 64 КиБ. Без произвольных Swift-проектов, metadata и запуска.':language.value==='zig'?'Только публичные pub fn с i64/bool, явные литералы @as(i64,...), .zig до 64 КиБ. Ограниченная проверяемая арифметика, без произвольных Zig-проектов, metadata и запуска.':language.value==='cpp'?'Только namespace dur_source, #include <cstdint>, скалярные std::int64_t/bool и явные std::int64_t{...}, .cpp до 64 КиБ. Без произвольных C++-проектов, metadata и запуска.':language.value==='wat'?'Только текстовый .wat до 64 КиБ: именованные функции i64, параметры только для чтения, точные export, проверяемые операции и вызовы. Без бинарного .wasm, произвольных модулей, metadata и запуска.':'Поддерживаемое подмножество исходного языка, файл до 64 КиБ.';
    }
    function open(){visible=true;revision++;clear();setStatus(sourceOnly()?sourceOnlyMessage():'Выбери режим и язык.',sourceOnly()?'error':'');sync();}
    function close(){visible=false;revision++;clear();setStatus('');if(projectPin)projectPin.value='';if(projectName)projectName.value='';if(projectLang)projectLang.value='go';if(projectStart)Promise.resolve(api.invalidateProjectImport?.()).catch(()=>{});sync();}
    function changed(){revision++;if(projectStart)Promise.resolve(api.invalidateProjectImport?.()).catch(()=>{});clear();setStatus(sourceOnly()?sourceOnlyMessage():'Выбери файлы заново.',sourceOnly()?'error':'');sync();}
    async function run(){
      if(!visible||busy)return;
      const selectedMode=mode.value,selectedLanguage=language.value;
      if(!MODES.includes(selectedMode)||!LANGS.includes(selectedLanguage)||(selectedMode==='metadata'&&['javascript','java','typescript','kotlin','csharp','swift','zig','cpp','wat'].includes(selectedLanguage))){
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
    function projectChanged(){revision++;clear();setStatus('Введи независимый SHA-256 и имя новой папки.');Promise.resolve(api.invalidateProjectImport?.()).catch(()=>{});sync();}
    async function importProject(){
      if(!visible||busy||!validProject())return;
      const ticket=++revision,pin=projectPin.value,name=projectName.value,lang=projectLanguage();busy=true;clear();setStatus('Выбери исходный проект '+(lang==='cpp'?'C++17':lang==='javascript'?'JavaScript':lang==='typescript'?'TypeScript':lang==='python'?'Python':lang==='c'?'C11':lang==='rust'?'Rust':'Go')+', затем папку для нового проекта DUR…');sync();
      try{const r=await (lang==='cpp'?api.importCppProject(pin,name):lang==='javascript'?api.importJavaScriptProject(pin,name):lang==='typescript'?api.importTypeScriptProject(pin,name):lang==='python'?api.importPythonProject(pin,name):lang==='c'?api.importCProject(pin,name):lang==='rust'?api.importRustProject(pin,name):api.importGoProject(pin,name));if(!visible||ticket!==revision)return;
        if(r?.ok!==true||r.status!=='imported'||r.report?.profile!=='genesis-typed-'+lang+'-project-source-import-v1'||r.report.source_manifest_sha256!==pin||r.report.executed!==false||r.report.proof!==false||typeof r.summary!=='string'||r.summary.length>32768||r.destination!==name){setStatus(r?.status==='cancelled'?'Импорт отменён.':r?.stderr||'Импорт проекта не подтверждён.',r?.status==='cancelled'?'':'error');return;}
        output.textContent=r.summary;setStatus('Проект DUR создан и проверен · '+name,'ok');
      }catch{if(visible&&ticket===revision){clear();setStatus('Импорт проекта не подтверждён. Проверь новую папку.','error');}}
      finally{busy=false;sync();}
    }
    if(projectStart){projectStart.onclick=importProject;projectPin.oninput=projectChanged;projectName.oninput=projectChanged;if(projectLang)projectLang.onchange=()=>{projectPin.value='';projectChanged();};}
    mode.onchange=language.onchange=changed;start.onclick=run;sync();
    return {open,close,run};
  }
  if(typeof module==='object'&&module.exports)module.exports={createImportPanel};
  else root.createImportPanel=createImportPanel;
})(typeof window==='object'?window:globalThis);
