'use strict';
(() => {
  const $ = sel => document.querySelector(sel);
  const el = (tag, cls, txt) => {const e=document.createElement(tag); if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;};
  const source=$('#source'), colour=$('#colour'), gutter=$('#gutter'), numbers=$('#numbers'), consoleBox=$('#console');
  const finder=window.bindEditorFind({source,bar:$('#findBar'),toggle:$('#findToggle'),input:$('#findInput'),count:$('#findCount'),next:$('#findNext'),previous:$('#findPrevious'),close:$('#findClose'),doc:document});
  const goto=window.bindEditorGoto({source,bar:$('#gotoBar'),toggle:$('#gotoToggle'),input:$('#gotoInput'),submit:$('#gotoSubmit'),status:$('#gotoStatus'),close:$('#gotoClose'),doc:document});
  const bracketNav=window.bindBracketNav({source,button:$('#bracketNav'),status:$('#bracketStatus'),doc:document});
  const api=window.studio, docs=[];
  const sample='// Первый проект на DUR\nint main() {\n    int answer = 6 * 7;\n    return answer;\n}\n';
  let active, project, counter=1, morphOpen=false, dpmOpen=false, importOpen=false, inspectOpen=false,timeOpen=false,diagnosticOpen=false,sentinelOpen=false,shieldOpen=false,registryOpen=false,trinityOpen=false;
  const dpm=window.createDpmPanel({api,document,panel:$('#dpmPanel'),toggle:$('#dpmToggle'),
    pick:$('#dpmPick'),run:$('#dpmRun'),inventory:$('#dpmInventory'),documentation:$('#dpmDocumentation'),format:$('#dpmFormat'),morphControls:$('#dpmMorphControls'),morphTarget:$('#dpmMorphTarget'),morphName:$('#dpmMorphName'),morphExport:$('#dpmMorphExport'),morphVerify:$('#dpmMorphVerify'),depsControls:$('#dpmDepsControls'),depsRows:$('#dpmDepsRows'),depsPin:$('#dpmDepsPin'),depsPlan:$('#dpmDepsPlan'),depsAudit:$('#dpmDepsAudit'),intentControls:$('#dpmIntentControls'),intentAction:$('#dpmIntentAction'),intentTuple:$('#dpmIntentTuple'),intentHint:$('#dpmIntentHint'),intentPlan:$('#dpmIntentPlan'),intentStage:$('#dpmIntentStage'),activationControls:$('#dpmActivationControls'),activationPin:$('#dpmActivationPin'),activationName:$('#dpmActivationName'),activationReview:$('#dpmActivationReview'),activationRun:$('#dpmActivationRun'),resolverControls:$('#dpmResolverControls'),resolverCatalog:$('#dpmResolverCatalog'),resolverPin:$('#dpmResolverPin'),resolverRows:$('#dpmResolverRows'),resolverRun:$('#dpmResolverRun'),graphControls:$('#dpmGraphControls'),graphPin:$('#dpmGraphPin'),graphRun:$('#dpmGraphRun'),graphLock:$('#dpmGraphLock'),graphLockPin:$('#dpmGraphLockPin'),graphVerify:$('#dpmGraphVerify'),createLock:$('#dpmCreateLock'),verifyControls:$('#dpmVerifyControls'),packageControls:$('#dpmPackageControls'),packagePick:$('#dpmPackagePick'),packageName:$('#dpmPackageName'),packagePin:$('#dpmPackagePin'),packageBudget:$('#dpmPackageBudget'),packageRun:$('#dpmPackageRun'),pinInput:$('#dpmPin'),budgetInput:$('#dpmBudget'),verify:$('#dpmVerify'),profileSelect:$('#dpmProfile'),selectedLabel:$('#dpmSelected'),
    status:$('#dpmStatus'),results:$('#dpmResults'),getEditorSnapshot:()=>active?{name:active.name,text:source.value}:null});
  const importer=window.createImportPanel({api,panel:$('#importPanel'),toggle:$('#importToggle'),
    mode:$('#importMode'),language:$('#importLanguage'),jsOption:$('#importJsOption'),javaOption:$('#importJavaOption'),tsOption:$('#importTsOption'),kotlinOption:$('#importKotlinOption'),csharpOption:$('#importCsharpOption'),swiftOption:$('#importSwiftOption'),zigOption:$('#importZigOption'),cppOption:$('#importCppOption'),watOption:$('#importWatOption'),start:$('#importStart'),status:$('#importStatus'),
    output:$('#importCode'),hint:$('#importHint'),projectControls:$('#goProjectImportControls'),projectPin:$('#goProjectImportPin'),projectName:$('#goProjectImportName'),projectStart:$('#goProjectImportStart'),projectLang:$('#morphProjectLanguage'),projectHint:$('#morphProjectHint')});
  const inspector=window.createInspectPanel({api,panel:$('#inspectPanel'),toggle:$('#inspectToggle'),
    mode:$('#inspectMode'),start:$('#inspectStart'),save:$('#inspectSave'),status:$('#inspectStatus'),output:$('#inspectCode'),getActive:()=>active,spanSelect:$('#inspectSpan'),jump:$('#inspectJump'),
    spanHint:$('#inspectSpanHint'),document,selectRange:(snapshot,start,end)=>{
      const range=window.inspectionEditorSelection(snapshot,start,end,source.value);
      if(!range)return false;
      source.focus();source.setSelectionRange(range[0],range[1]);
      const line=source.value.slice(0,range[0]).split('\n').length-1;
      const lineHeight=parseFloat(getComputedStyle(source).lineHeight);
      if(Number.isFinite(lineHeight))source.scrollTop=Math.max(0,line*lineHeight-source.clientHeight/3);
      syncScroll();position();return true;
    }});
  const timePanel=window.createTimePanel({api,panel:$('#timePanel'),toggle:$('#timeToggle'),start:$('#timeStart'),first:$('#timeFirst'),
    back:$('#timeBack'),next:$('#timeNext'),last:$('#timeLast'),position:$('#timePosition'),status:$('#timeStatus'),summary:$('#timeSummary'),
    event:$('#timeEvent'),stack:$('#timeStack'),locals:$('#timeLocals'),getActive:()=>active});
  const diagnostic=window.createDiagnosticPanel({api,panel:$('#diagnosticPanel'),toggle:$('#diagnosticToggle'),refreshButton:$('#diagnosticRefresh'),jump:$('#diagnosticJump'),
    status:$('#diagnosticStatus'),detail:$('#diagnosticDetail'),location:$('#diagnosticLocation'),getActive:()=>active,schedulerFactory:window.createMorphScheduler,
    selectCaret:(snapshot,caret)=>{
      if(source.value!==snapshot.replace(/\r\n?/g,'\n')||caret<0||caret>source.value.length)return false;
      source.focus();source.setSelectionRange(caret,caret);
      const line=source.value.slice(0,caret).split('\n').length-1;
      const lineHeight=parseFloat(getComputedStyle(source).lineHeight);
      if(Number.isFinite(lineHeight))source.scrollTop=Math.max(0,line*lineHeight-source.clientHeight/3);
      syncScroll();position();return true;
    }});
  const trinity=window.createTrinityPanel({api,panel:$('#trinityPanel'),toggle:$('#trinityToggle'),vectorsPick:$('#trinityVectorsPick'),nodePick:$('#trinityNodePick'),vectorsName:$('#trinityVectorsName'),nodeName:$('#trinityNodeName'),pin:$('#trinityPin'),run:$('#trinityRun'),status:$('#trinityStatus'),results:$('#trinityResults'),getActive:()=>active,doc:document});
  function closeTrinity(){if(trinityOpen){trinityOpen=false;trinity.close();}}
  $('#trinityToggle').onclick=()=>{
    if(trinityOpen){closeTrinity();return;}closeRegistry();closeShield();closeSentinel();closeDiagnostic();closeTime();closeInspect();closeImport();if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    trinityOpen=true;void trinity.open();
  };
  const registry=window.createRegistryPanel({api,panel:$('#registryPanel'),toggle:$('#registryToggle'),rootPick:$('#registryRootPick'),rootName:$('#registryRootName'),packagePick:$('#registryPackagePick'),packageName:$('#registryPackageName'),pin:$('#registryPin'),budget:$('#registryBudget'),publish:$('#registryPublish'),inventory:$('#registryInventory'),verify:$('#registryVerify'),run:$('#registryRun'),parentPick:$('#registryParentPick'),parentName:$('#registryParentName'),restoreName:$('#registryRestoreName'),restore:$('#registryRestore'),status:$('#registryStatus'),results:$('#registryResults'),doc:document});
  function closeRegistry(){if(registryOpen){registryOpen=false;registry.close();}}
  $('#registryToggle').onclick=()=>{
    if(registryOpen){closeRegistry();return;}closeTrinity();
    closeShield();closeSentinel();closeDiagnostic();closeTime();closeInspect();closeImport();if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    registryOpen=true;registry.open();
  };
  const shield=window.createShieldPanel({api,panel:$('#shieldPanel'),toggle:$('#shieldToggle'),check:$('#shieldCheck'),run:$('#shieldRun'),fuel:$('#shieldFuel'),slots:$('#shieldSlots'),status:$('#shieldStatus'),results:$('#shieldResults'),getActive:()=>active,doc:document});
  function closeShield(){if(shieldOpen){shieldOpen=false;shield.close();}}
  $('#shieldToggle').onclick=()=>{
    if(shieldOpen){closeShield();return;}closeTrinity();closeRegistry();
    closeSentinel();closeDiagnostic();closeTime();closeInspect();closeImport();if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    shieldOpen=true;shield.open();
  };
  const sentinel=window.createSentinelPanel({api,panel:$('#sentinelPanel'),toggle:$('#sentinelToggle'),pick:$('#sentinelPick'),status:$('#sentinelStatus'),summary:$('#sentinelSummary'),raw:$('#sentinelRaw'),doc:document});
  function closeSentinel(){if(sentinelOpen){sentinelOpen=false;sentinel.close();}}
  $('#sentinelToggle').onclick=()=>{
    if(sentinelOpen){closeSentinel();return;}closeTrinity();closeRegistry();closeShield();
    closeDiagnostic();closeTime();closeInspect();closeImport();if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    sentinelOpen=true;sentinel.open();
  };
  function closeDiagnostic(){if(diagnosticOpen){diagnosticOpen=false;diagnostic.close();}}
  $('#diagnosticToggle').onclick=()=>{
    if(diagnosticOpen){closeDiagnostic();return;}closeTrinity();closeRegistry();closeShield();closeSentinel();
    closeTime();closeInspect();closeImport();if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    diagnosticOpen=true;diagnostic.open();
  };
  function closeTime(){if(timeOpen){timeOpen=false;timePanel.close();}}
  $('#timeToggle').onclick=()=>{
    if(timeOpen){closeTime();return;}closeTrinity();closeRegistry();closeShield();closeSentinel();
    closeDiagnostic();closeInspect();closeImport();if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    timeOpen=true;timePanel.open();
  };
  function closeInspect(){if(inspectOpen){inspectOpen=false;inspector.close();}}
  $('#inspectToggle').onclick=()=>{
    if(inspectOpen){closeInspect();return;}closeTrinity();closeRegistry();closeShield();closeSentinel();
    closeDiagnostic();closeTime();closeImport();if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    inspectOpen=true;inspector.open();
  };
  function closeImport(){if(importOpen){importOpen=false;importer.close();}}
  $('#importToggle').onclick=()=>{
    if(importOpen){closeImport();return;}closeTrinity();closeRegistry();closeShield();closeSentinel();
    closeDiagnostic();closeTime();closeInspect();
    if(morphOpen)setMorph(false);
    if(dpmOpen){dpmOpen=false;dpm.close();}
    importOpen=true;importer.open();
  };
  const morphPanel=$('#morphPanel'), morphTarget=$('#morphTarget'), morphProfile=$('#morphProfile'), morphStatus=$('#morphStatus'),
    morphCode=$('#morphCode');
  const morphScheduler=window.createMorphScheduler({
    request:(target,text)=>api.morphPreview(target,text),
    pending:()=>{morphCode.textContent='';morphStatus.className='';morphStatus.textContent='Преобразование Genesis…';},
    result:value=>{
      morphCode.textContent=value.ok?value.stdout:'';
      morphStatus.className=value.ok?'ok':'error';
      morphStatus.textContent=value.ok?'Экспорт готов · '+value.elapsed+' мс · только чтение':
        'Экспорт недоступен: '+String(value.stderr||'ошибка преобразования').slice(0,4096);
    }
  });
  function refreshMorph(){
    const typed=morphProfile.value==='typed';
    $('#morphJsOption').disabled=$('#morphCppOption').disabled=$('#morphTsOption').disabled=$('#morphJavaOption').disabled=$('#morphWatOption').disabled=$('#morphZigOption').disabled=$('#morphKotlinOption').disabled=$('#morphCsharpOption').disabled=$('#morphSwiftOption').disabled=!typed;
    if(!morphOpen||!active)return;
    if(!typed&&['javascript','cpp','typescript','java','wat','zig','kotlin','csharp','swift'].includes(morphTarget.value)){
      morphScheduler.stop();morphCode.textContent='';morphStatus.className='error';
      morphStatus.textContent=(morphTarget.value==='cpp'?'C++17':morphTarget.value==='typescript'?'TypeScript':morphTarget.value==='java'?'Java':morphTarget.value==='wat'?'WebAssembly WAT':morphTarget.value==='zig'?'Zig 0.14':morphTarget.value==='kotlin'?'Kotlin/JVM':morphTarget.value==='csharp'?'C# / .NET':morphTarget.value==='swift'?'Swift 6':'JavaScript')+' доступен только в Typed IR8; выбери профиль или язык.';
      return;
    }
    morphScheduler.refresh((typed?'typed:':'')+morphTarget.value,active.text);
  }
  function setMorph(open){
    morphOpen=open;morphPanel.hidden=!open;
    $('#morphToggle').setAttribute('aria-expanded',String(open));
    if(open)refreshMorph();else morphScheduler.stop();
  }
  $('#morphToggle').onclick=()=>{
    if(!morphOpen){closeTrinity();closeRegistry();closeShield();closeSentinel();closeDiagnostic();closeTime();closeInspect();closeImport();}
    if(!morphOpen&&dpmOpen){dpmOpen=false;dpm.close();}
    setMorph(!morphOpen);
  };
  $('#dpmToggle').onclick=()=>{
    dpmOpen=!dpmOpen;
    if(dpmOpen){closeTrinity();closeRegistry();closeShield();closeSentinel();closeDiagnostic();closeTime();closeInspect();closeImport();}
    if(dpmOpen){if(morphOpen)setMorph(false);dpm.open();}
    else dpm.close();
  };
  morphTarget.onchange=refreshMorph;
  morphProfile.onchange=refreshMorph;
  function log(cls,txt){while(consoleBox.childElementCount>=250)consoleBox.firstElementChild.remove();consoleBox.append(el('div', 'log-'+cls,txt));consoleBox.scrollTop=consoleBox.scrollHeight;}
  function state(txt){$('#state').textContent=txt;}
  function report(e){const msg=String(e?.message||e).replace(/^Error invoking remote method '[^']+': (Error: )?/,'');log('error',msg);state('Ошибка');}
  function guard(fun){return async(...args)=>{try{return await fun(...args);}catch(e){report(e);}};}
  function dirty(d){return d.text!==d.saved;}
  let lastDirty;
  function syncDirty(){const d=docs.some(dirty);dpm.setDirty(d);if(lastDirty!==d){lastDirty=d;api.dirty(d).catch(report);}}
  function position(){const [line,column]=window.editorCoordinate(source.value,source.selectionStart)||[1,1];$('#position').textContent='Стр '+line+' : '+column;}
  function syncScroll(){colour.scrollTop=source.scrollTop;colour.scrollLeft=source.scrollLeft;gutter.scrollTop=source.scrollTop;}
  function paint(){
    const txt=source.value, parts=document.createDocumentFragment();
    const rx=/(\/\/[^\n]*|"(?:(?:\\.)|[^"\\\n])*"|\b(?:int|bool|true|false|if|else|main|return)\b|\b[0-9]+\b)/g;
    let last=0;
    for(const m of txt.matchAll(rx)){parts.append(document.createTextNode(txt.slice(last,m.index)));const token=m[0];parts.append(el('span',token.startsWith('//')?'comment':token.startsWith('"')?'str':/^\d/.test(token)?'num':token==='main'?'fn':'kw',token));last=m.index+token.length;}
    parts.append(document.createTextNode(txt.slice(last)+'\n'));colour.replaceChildren(parts);
    numbers.textContent=Array.from({length:txt.split('\n').length},(_,i)=>String(i+1)).join('\n')+'\n';
    syncScroll();position();
  }
  function draft(name,text='',saved=text,id=null){return {name,text,saved,id,cursor:0,top:0,left:0};}
  function tabs(){
    const list=$('#tabs');list.replaceChildren();
    for(const d of docs){
      const wrap=el('div','tabwrap'+(d===active?' on':'')), tab=el('button'), close=el('button','close',dirty(d)?'●':'×');
      tab.append(el('span','fileicon','◇'),el('span','',d.name));tab.title=d.name;
      tab.onclick=()=>select(d);close.title='Закрыть '+d.name;close.setAttribute('aria-label',close.title);
      close.onclick=guard(async()=>{if(dirty(d) && !await api.confirmDrop())return;if(d.id)await api.forget(d.id);const idx=docs.indexOf(d);docs.splice(idx,1);
        if(!docs.length)docs.push(draft('untitled.dur')); if(d===active)select(docs[Math.min(idx,docs.length-1)]);else {tabs();tree();syncDirty();}
      });
      wrap.append(tab,close);list.append(wrap);
    }
    $('#crumb').textContent=active?.name||'';document.title=(active?active.name+' · ':'')+'DUR Studio';
  }
  function select(d){
    if(active){active.cursor=source.selectionStart;active.top=source.scrollTop;active.left=source.scrollLeft;}
    active=d;trinity.invalidate();shield.invalidate();bracketNav.clear();goto.invalidate();dpm.invalidateComparison();inspector.invalidate();timePanel.invalidate();source.value=d.text;finder.refresh();source.setSelectionRange(d.cursor,d.cursor);paint();
    source.scrollTop=d.top;source.scrollLeft=d.left;syncScroll();tabs();tree();syncDirty();source.focus();refreshMorph();diagnostic.refresh();
  }
  function current(doc){if(!doc)return;let d=docs.find(x=>x.id===doc.id);if(!d){d=draft(doc.name,doc.content,doc.content,doc.id);docs.push(d);} select(d);}
  function fileButton(parent,label,open,isActive){
    const btn=el('button','treefile'+(isActive?' active':''),label);btn.title=label;btn.onclick=guard(open);parent.append(btn);
  }
  function tree(){
    const panel=$('#tree');panel.replaceChildren();$('#projectName').textContent=project?.name||'Рабочая область';
    if(!project){for(const d of docs)fileButton(panel,d.name,()=>select(d),d===active);return;}
    const folders=new Map([['',panel]]);
    for(const f of project.files){const bits=f.relative.split('/'), name=bits.pop();let key='', parent=panel;
      for(const bit of bits){key+='/'+bit;if(!folders.has(key)){const detail=el('details'), label=el('summary','',bit), group=el('div');detail.open=true;detail.append(label,group);parent.append(detail);folders.set(key,group);}parent=folders.get(key);}
      fileButton(parent,name,async()=>{const doc=await api.openEntry(f.key);f.id=doc.id;current(doc);},!!f.id && active?.id===f.id);
    }
    if(!project.files.length) panel.append(el('div','treehint','В этой папке пока нет файлов .dur.'));
    if(project.truncated)panel.append(el('div','treehint','Показана часть проекта. Остальные файлы можно открыть отдельно.'));
  }
  async function save(){const d=active;if(!d)return;const snap=d.text,result=await api.saveFile(d.id,d.name,snap);if(!result)return;d.id=result.id;d.name=result.name;d.saved=snap;trinity.invalidate();shield.invalidate();dpm.invalidateComparison();inspector.invalidate();timePanel.invalidate();if(project)project=await api.refreshProject();tabs();tree();syncDirty();state('Сохранено: '+d.name);diagnostic.refresh();}
  function add(){const d=draft('untitled-'+(counter++)+'.dur');docs.push(d);select(d);}
  const execution=window.createExecutionPanel({api,profile:$('#executionProfile'),check:$('#check'),run:$('#run'),
    task:$('#task'),state,log,report,getActive:()=>active});
  const command=execution.command;
  $('#new').onclick=add;$('#open').onclick=guard(async()=>current(await api.openFile()));
  async function openCheckedExample(button,request,base,label){
    if(button.disabled)return;button.disabled=true;
    try{
      const fixture=await request();
      if(!fixture||fixture.ok!==true||typeof fixture.content!=='string')throw Error('Пример '+label+' не подтверждён локальным компилятором Genesis.');
      let name=base+'.dur';if(docs.some(x=>x.name===name))name=base+'-'+(counter++)+'.dur';
      const d=draft(name,fixture.content);docs.push(d);select(d);
      // The explicit example click chooses Typed IR8; never runs code.
      const profile=$('#executionProfile');profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
      if(morphOpen){morphProfile.value='typed';refreshMorph();}
      state('Пример проверен · '+label+' · запуск только по кнопке');
    }finally{button.disabled=false;}
  }
  $('#genericExample').onclick=guard(()=>openCheckedExample($('#genericExample'),()=>api.openGenericExample(),'generic-two','Generics ×2'));
  $('#markerExample').onclick=guard(()=>openCheckedExample($('#markerExample'),()=>api.openMarkerExample(),'generic-marker','Маркер'));
  $('#traitExample').onclick=guard(()=>openCheckedExample($('#traitExample'),()=>api.openTraitExample(),'static-trait','Static trait'));
  $('#twoTraitExample').onclick=guard(()=>openCheckedExample($('#twoTraitExample'),()=>api.openTwoTraitExample(),'two-static-methods','Trait ×2'));
  $('#optionResultExample').onclick=guard(()=>openCheckedExample($('#optionResultExample'),()=>api.openOptionResultExample(),'option-result','Option / Result'));

  $('#folder').onclick=guard(async()=>{const p=await api.openFolder();if(p){project=p;tree();state('Проект: '+p.name);}});
  $('#save').onclick=guard(save);$('#check').onclick=()=>command('check');$('#run').onclick=()=>command('run');
  $('#clear').onclick=()=>consoleBox.replaceChildren();
  source.addEventListener('input',()=>{active.text=source.value;trinity.invalidate();shield.invalidate();bracketNav.clear();goto.invalidate();finder.refresh();dpm.invalidateComparison();inspector.invalidate();timePanel.invalidate();paint();tabs();syncDirty();state(dirty(active)?'Изменено: '+active.name:'Готово');refreshMorph();diagnostic.refresh();});
  source.addEventListener('scroll',syncScroll);document.addEventListener('selectionchange',position);
  window.bindEditorIndent({source,doc:document});
  document.addEventListener('keydown',guard(async e=>{
    if(e.key==='F5'){e.preventDefault();await command('run');return;} if(!(e.ctrlKey||e.metaKey)||e.altKey)return;
    const k=e.code;if(k==='KeyS'){e.preventDefault();await save();}
    else if(k==='KeyO'){e.preventDefault();if(e.shiftKey)$('#folder').click();else $('#open').click();}
    else if(k==='KeyN'){e.preventDefault();add();}
    else if(k==='Enter'){e.preventDefault();await command('check');}
  }));
  const main=draft('main.dur',sample);docs.push(main);select(main);
  log('meta','DUR Studio готова. Выбери режим проверки и запуска. F5 запускает активный буфер.');
})();
