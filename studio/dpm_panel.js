'use strict';
// Selected-project DPM panel; no renderer-controlled filesystem path or command.
(function (root) {
  // Exact line tokens retain terminators (including final EOF). Bounded LCS
  // determines a shortest insertion/deletion script; no whitespace folding.
  function sourceDiff(locked,editor){
    const tokenize=text=>{
      if(typeof text!=='string'||text.length>65536)return null;
      if(new TextEncoder().encode(text).length>65536)return null;
      const lines=text.match(/[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$/g)||[];
      return lines.length<=512?lines:null;
    };
    const a=tokenize(locked),b=tokenize(editor);
    if(!a||!b)return null;
    const stride=b.length+1, table=new Uint16Array((a.length+1)*stride);
    for(let i=a.length-1;i>=0;i--)for(let j=b.length-1;j>=0;j--)
      table[i*stride+j]=a[i]===b[j]?1+table[(i+1)*stride+j+1]:
        Math.max(table[(i+1)*stride+j],table[i*stride+j+1]);
    let i=0,j=0,removed=0,added=0;const rows=[];
    while(i<a.length||j<b.length){
      if(i<a.length&&j<b.length&&a[i]===b[j]){rows.push({kind:'same',old:i+1,next:j+1,text:a[i]});i++;j++;}
      else if(i<a.length&&(j===b.length||table[(i+1)*stride+j]>=table[i*stride+j+1])){
        rows.push({kind:'removed',old:i+1,next:null,text:a[i++]});removed++;
      }else{rows.push({kind:'added',old:null,next:j+1,text:b[j++]});added++;}
    }
    return {equal:locked===editor,removed,added,rows};
  }
  function createDpmPanel({api, panel, toggle, pick, run, inventory, documentation, format, morphControls,morphTarget,morphName,morphExport,morphVerify,depsControls,depsRows,depsPin,depsPlan,depsAudit,intentControls,intentAction,intentTuple,intentHint,intentPlan,intentStage,activationControls,activationPin,activationName,activationReview,activationRun,resolverControls,resolverCatalog,resolverPin,resolverRows,resolverRun,graphControls,graphPin,graphRun,graphLock,graphLockPin,graphVerify, createLock, verifyControls,pinInput,budgetInput,verify, packageControls,packagePick,packageName,packagePin,packageBudget,packageRun, profileSelect, selectedLabel, status, results, document,getEditorSnapshot}) {
    let visible=false, selected=null, busy=null, dirty=false, revision=0, profile="legacy";
    let packageToken=null,packageLabel='';
    let receipt=null,previewButtons=[],previewBox=null,diffBox=null,verifyResult=false,reviewedIntent=null,reviewedActivation=null,reviewedGraph=null;
    const profiles=Object.freeze({legacy:"Legacy · IR1–7",typed:"Typed · IR8"});
    const reportProfiles=Object.freeze({legacy:"genesis-project-test-v1",typed:"genesis-typed-project-test-v1"});
    const clipped=value=>String(value??'').slice(0,4096);
    const setStatus=(message,kind='')=>{
      status.className=kind;
      status.textContent=message;
    };
    const clear=()=>{
      const revoke=receipt!==null||busy==='inventory'||busy==='preview'||busy==='lock'||busy==='verify'||busy==='doc'||busy==='fmt'||busy==='morph'||busy==='deps';
      receipt=null;previewButtons=[];previewBox=null;diffBox=null;verifyResult=false;reviewedIntent=null;reviewedActivation=null;reviewedGraph=null;results.replaceChildren();
      if(revoke)Promise.resolve(api.invalidateInventory?.()).catch(()=>{});
    };
    function idleStatus(){
      if(busy) setStatus(busy==='pick'?'Выбор папки…':'Предыдущая операция завершается…');
      else if(dirty) setStatus('Есть несохранённые файлы. Сохрани их перед запуском.');
      else if(selected) setStatus('Проект выбран · Запусти тесты');
      else setStatus(profile==='typed'?'Выбери папку Typed DPM; формат можно проверить до lock.':'Выбери папку проекта DPM с готовым lock-файлом.');
    }
    const validPin=()=>typeof pinInput?.value==='string'&&/^[a-f0-9]{64}$/.test(pinInput.value)&&
      typeof budgetInput?.value==='string'&&/^[1-9][0-9]{0,4}$/.test(budgetInput.value)&&Number(budgetInput.value)<=65536;
    function resetPin(){if(pinInput)pinInput.value='';if(budgetInput)budgetInput.value='';if(morphName)morphName.value='';if(depsRows)depsRows.value='';if(depsPin)depsPin.value='';if(intentTuple)intentTuple.value='';if(intentAction)intentAction.value='add';if(activationPin)activationPin.value='';if(activationName)activationName.value='';if(resolverPin)resolverPin.value='';if(resolverRows)resolverRows.value='';if(graphPin)graphPin.value='';if(graphLockPin)graphLockPin.value='';}
    function pinChanged(){
      if(verifyResult||busy==='verify'||busy==='morph'||busy==='deps'){revision++;clear();idleStatus();}
      sync();
    }
    function clearPackage(){
      packageToken=null;packageLabel='';
      if(packagePin)packagePin.value='';if(packageBudget)packageBudget.value='';
      if(packageName)packageName.textContent='Пакет не выбран';
      if(packageControls)Promise.resolve(api.invalidatePackage?.()).catch(()=>{});
    }
    const validPackage=()=>packageToken!==null&&/^[a-f0-9]{64}$/.test(packagePin?.value||'')&&/^[1-9][0-9]{0,4}$/.test(packageBudget?.value||'')&&Number(packageBudget.value)<=65536;
    function packageChanged(){
      if(busy==='package-run'||verifyResult){revision++;clear();idleStatus();}sync();
    }
    const validMorph=()=>/^[a-f0-9]{64}$/.test(pinInput?.value||'')&&/^[a-z][a-z0-9_-]{0,63}$/.test(morphName?.value||'')&&!/^(con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(morphName.value)&&['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(morphTarget?.value);
    const intentKey=()=>JSON.stringify([selected,pinInput?.value,budgetInput?.value,depsPin?.value,intentAction?.value,intentTuple?.value]);
    const validIntent=()=>{
      if(!validPin()||!(/^[a-f0-9]{64}$/.test(depsPin?.value||''))||!['add','remove','update'].includes(intentAction?.value))return false;
      const p=(intentTuple?.value||'').split(' '),v=x=>/^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.test(x)&&x.length<=32&&x.split('.').every(n=>Number(n)<=0xffffffff),h=x=>/^[a-f0-9]{64}$/.test(x);
      const n=p[0];return p.length===(intentAction.value==='update'?5:3)&&/^[a-z][a-z0-9_-]{0,63}$/.test(n)&&!/^(con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(n)&&v(p[1])&&h(p[2])&&(p.length===3||(v(p[3])&&h(p[4])&&p[1]!==p[3]&&p[2]!==p[4]));
    };
    const activationKey=()=>JSON.stringify([selected,pinInput?.value,budgetInput?.value,depsPin?.value,activationPin?.value,activationName?.value]);
    const validActivation=()=>validPin()&&/^[a-f0-9]{64}$/.test(depsPin?.value||'')&&/^[a-f0-9]{64}$/.test(activationPin?.value||'')&&/^[a-z][a-z0-9_-]{0,63}$/.test(activationName?.value||'')&&!/^(con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(activationName.value);
    const graphKey=()=>JSON.stringify([selected,pinInput?.value,budgetInput?.value,resolverPin?.value,graphPin?.value,resolverRows?.value]);
    function sync(){
      selectedLabel.textContent=selected||'Проект не выбран';selectedLabel.title=selected||'';
      profileSelect.value=profile;profileSelect.disabled=!visible;
      profileSelect.setAttribute('data-profile',profile);
      pick.disabled=!!busy||!visible;
      run.disabled=!!busy||!visible||!selected||dirty;
      if(verifyControls)verifyControls.hidden=profile!=='typed';
      if(packageControls)packageControls.hidden=profile!=='typed';
      if(morphControls)morphControls.hidden=profile!=='typed';
      if(depsControls){depsControls.hidden=profile!=='typed';const disabled=!!busy||!visible||!selected||dirty||profile!=='typed';depsRows.disabled=depsPin.disabled=disabled;depsPlan.disabled=disabled||!validPin();depsAudit.disabled=disabled||!validPin()||!/^[a-f0-9]{64}$/.test(depsPin.value);}
      if(intentControls){const disabled=!!busy||!visible||!selected||dirty||profile!=='typed';intentAction.disabled=intentTuple.disabled=disabled;intentPlan.disabled=disabled||!validIntent();intentStage.disabled=disabled||!validIntent()||!reviewedIntent||reviewedIntent.key!==intentKey();intentHint.textContent=intentAction.value==='update'?'NAME OLD_VERSION OLD_SHA256 NEW_VERSION NEW_SHA256':'NAME EXACT_VERSION PACKAGE_SHA256';}
      if(activationControls){const disabled=!!busy||!visible||!selected||dirty||profile!=='typed';activationPin.disabled=activationName.disabled=disabled;activationReview.disabled=disabled||!validActivation();activationRun.disabled=disabled||!validActivation()||reviewedActivation!==activationKey();}
      if(resolverControls){const disabled=!!busy||!visible||!selected||dirty||profile!=='typed';resolverPin.disabled=resolverRows.disabled=disabled;resolverCatalog.disabled=disabled||!validPin();resolverRun.disabled=disabled||!validPin()||!/^[a-f0-9]{64}$/.test(resolverPin.value);if(graphControls){graphPin.disabled=disabled;graphRun.disabled=resolverRun.disabled||!/^[a-f0-9]{64}$/.test(graphPin.value);if(graphLock){graphLock.disabled=graphRun.disabled||!reviewedGraph||reviewedGraph.key!==graphKey();graphLockPin.disabled=disabled;graphVerify.disabled=graphRun.disabled||!/^[a-f0-9]{64}$/.test(graphLockPin.value);}}}
      if(morphName){morphName.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';morphTarget.disabled=morphName.disabled;morphExport.disabled=morphName.disabled||!validMorph();if(morphVerify)morphVerify.disabled=morphName.disabled||!/^[a-f0-9]{64}$/.test(pinInput?.value||'')||!['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(morphTarget.value);}
      if(packagePick)packagePick.disabled=!!busy||!visible||dirty||profile!=='typed';
      if(packageName)packageName.textContent=packageLabel||'Пакет не выбран';
      if(packagePin)packagePin.disabled=!!busy||!visible||dirty||profile!=='typed'||!packageToken;
      if(packageBudget)packageBudget.disabled=packagePin.disabled;
      if(packageRun)packageRun.disabled=!!busy||!visible||dirty||profile!=='typed'||!validPackage();
      if(pinInput)pinInput.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';
      if(budgetInput)budgetInput.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';
      if(verify)verify.disabled=!!busy||!visible||!selected||dirty||profile!=='typed'||!validPin();
      if(createLock)createLock.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';
      if(documentation)documentation.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';
      if(format)format.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';
      if(inventory)inventory.disabled=!!busy||!visible||!selected||dirty||profile!=='typed';
      for(const button of previewButtons)button.disabled=!!busy||!visible||dirty||profile!=='typed'||receipt===null;
      panel.setAttribute('aria-busy',String(!!busy));
      toggle.setAttribute('aria-expanded',String(visible));
    }
    function open(){
      visible=true;panel.hidden=false;idleStatus();sync();
    }
    function close(){
      // A child operation may still finish; never present a hidden or stale
      // result on reopening, and don't imply cancellation of the process.
      visible=false;panel.hidden=true;selected=null;revision++;clear();resetPin();clearPackage();idleStatus();sync();
    }
    function setDirty(value){
      value=!!value;
      if(dirty===value)return;
      dirty=value;
      if(dirty){revision++;clear();resetPin();clearPackage();}
      if(visible)idleStatus();
      sync();
    }
    function changeProfile(){
      const next=profileSelect.value;
      if(!visible){sync();return;}
      if(next!=='legacy'&&next!=='typed'){sync();return;}
      if(next===profile)return;
      profile=next;selected=null;revision++;clear();resetPin();clearPackage();idleStatus();sync();
    }
    async function choose(){
      if(!visible||busy)return;
      busy='pick';selected=null;const request=++revision, requestedProfile=profile;clear();resetPin();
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
      receipt=typeof result.receipt==='string'&&/^[a-f0-9-]{36}$/.test(result.receipt)?result.receipt:null;
      report.sources.forEach((entry,index)=>{
        const row=make('div','dpm-inventory-source');row.setAttribute('role','listitem');
        row.append(make('strong','dpm-inventory-file',(index===0?'Entry · ':'Module · ')+entry.file),make('code','dpm-inventory-hash',entry.sha256));
        if(receipt!==null){
          const button=make('button','dpm-preview-button','Просмотр');
          button.setAttribute('aria-label','Просмотр '+entry.file);
          button.onclick=()=>previewSource(index,entry);
          previewButtons.push(button);row.append(button);
        }
        results.append(row);
      });
    }
    function invalidateComparison(){
      if(diffBox){diffBox.hidden=true;diffBox.replaceChildren();}
    }
    function compareSnapshot(verified,entry,token){
      if(!visible||busy||dirty||token!==receipt||!diffBox)return;
      invalidateComparison();
      const snapshot=getEditorSnapshot?.();
      if(!snapshot||typeof snapshot.name!=='string'||typeof snapshot.text!=='string')return;
      diffBox.hidden=false;
      diffBox.append(make('strong','dpm-diff-title','Сравнение снимков · '+entry.file+' ↔ '+clipped(snapshot.name)),
        make('p','dpm-diff-note','Слева: проверенный при просмотре SHA-256 '+entry.sha256+'. Справа: текст редактора. Без повторной проверки диска.'));
      const diff=sourceDiff(verified,snapshot.text);
      if(!diff){diffBox.append(make('p','dpm-diff-summary error','Лимит сравнения: 512 строк и 64 КиБ на снимок.'));return;}
      diffBox.append(make('p','dpm-diff-summary',diff.equal?'Точное совпадение текста':'Удалено: '+diff.removed+' · Добавлено: '+diff.added));
      if(diff.equal)return;
      const lines=make('div','dpm-diff-lines');
      for(const row of diff.rows){
        const ending=row.text.endsWith('\r\n')?'CRLF':row.text.endsWith('\n')?'LF':row.text.endsWith('\r')?'CR':'EOF';
        const content=row.text.replace(/(?:\r\n|\r|\n)$/,'');
        const line=make('div','dpm-diff-row '+row.kind);
        line.append(make('span','dpm-diff-number',String(row.old??'—')+' '+String(row.next??'—')),
          make('span','dpm-diff-sign',row.kind==='added'?'+':row.kind==='removed'?'-':' '),
          make('code','dpm-diff-content',content),make('span','dpm-diff-ending',ending));
        lines.append(line);
      }
      diffBox.append(lines);
      diffBox.scrollIntoView?.({block:'nearest'});
    }
    async function previewSource(index,entry){
      if(!visible||busy||dirty||!selected||profile!=='typed'||receipt===null)return;
      const token=receipt,request=++revision;
      busy='preview';
      if(previewBox){previewBox.hidden=true;previewBox.replaceChildren();diffBox=null;}
      setStatus('Проверяется исходник и lock…');sync();
      try{
        const r=await api.previewInventorySource(token,index);
        if(!visible||request!==revision||token!==receipt)return;
        if(!r||r.ok!==true||r.status!=='previewed'||r.profile!=='typed'||r.receipt!==token||
           r.file!==entry.file||r.sha256!==entry.sha256||typeof r.text!=='string'||
           r.text.length===0||new TextEncoder().encode(r.text).length>65536||r.stderr!==''){
          const message=clipped(r?.stderr||'Некорректный результат просмотра.');
          clear();setStatus('Исходник не подтверждён: '+message,'error');return;
        }
        if(!previewBox){previewBox=make('section','dpm-source-preview');results.append(previewBox);}
        previewBox.hidden=false;
        previewBox.append(make('strong','dpm-source-preview-title',entry.file+' · SHA-256 совпадает · только чтение'),
          make('pre','dpm-source-preview-text',r.text));
        if(typeof getEditorSnapshot==='function'){
          const compare=make('button','dpm-compare-button','Сравнить с редактором');
          diffBox=make('section','dpm-diff');diffBox.hidden=true;
          const ownBox=diffBox;compare.onclick=()=>{if(diffBox===ownBox)compareSnapshot(r.text,entry,token);};
          previewBox.append(compare,diffBox);
        }
        setStatus('Исходник подтверждён · '+entry.file,'ok');
        previewBox.scrollIntoView?.({block:'nearest'});
      }catch{if(visible&&request===revision){clear();setStatus('Не удалось проверить исходник.','error');}}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function verifyPinned(){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validPin())return;
      clear();busy='verify';const request=++revision,sha=pinInput.value,budget=budgetInput.value;
      setStatus('Проверяется ранее доверенный pin и артефакт…');sync();
      try{
        const r=await api.verifyProjectPinned('typed',sha,budget);
        if(!visible||request!==revision||sha!==pinInput.value||budget!==budgetInput.value)return;
        const report=r?.report;
        if(r?.profile!=='typed'||r.ok!==true||r.status!=='verified'||r.stderr!==''||report?.profile!=='genesis-typed-project-verified-v1'||
           report.lock_sha256!==sha||report.budget!==Number(budget)||report.executed!==false||report.artifact_verified!==true){
          setStatus('Pin не подтверждён: '+clipped(r?.stderr||'Некорректный отчёт.'),'error');return;
        }
        verifyResult=true;
        setStatus('Pin и артефакт подтверждены · Код не запускался','ok');
        results.append(make('div','dpm-report-heading','Typed · IR8 · '+clipped(report.project)+' · '+clipped(report.version)+' · DURPROJECT '+report.manifest_format));
        for(const [label,value] of [['Ожидаемый / полученный SHA-256',report.lock_sha256],['IR8 артефакт',report.ir_sha256],
          ['Функция',report.function],['Бюджет fuel',report.budget],['Верхняя граница fuel',report.max_fuel],
          ['Глубина вызовов',report.max_call_depth],['Стек значений / кадр',report.max_frame_stack],['Локальные слоты / кадр',report.max_frame_locals]]){
          const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-verify-value',String(value)));results.append(row);
        }
        results.append(make('p','dpm-verify-scope','Проверка pure typed IR; не удостоверение личности, не подпись, не изоляция ОС и не машинная сертификация.'));
      }catch{if(visible&&request===revision)setStatus('Не удалось проверить pin.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function lockProject(){
      if(!visible||busy||dirty||!selected||profile!=='typed')return;
      clear();busy='lock';const request=++revision;
      setStatus('Подтверждение создания lock…');sync();
      try{
        const result=await api.createProjectLock('typed');
        if(!visible||request!==revision)return;
        if(result?.profile==='typed'&&result.ok===true&&result.status==='created'&&result.report?.lock_verified===true&&
           result.report.profile==='genesis-typed-project-inventory-v1'&&result.stderr===''){
          setStatus('dur.lock создан и проверен · Проверь lock / состав','ok');
        }else if(result?.status==='cancelled'&&result.ok===false&&result.profile==='typed'){
          setStatus('Создание отменено.');
        }else setStatus('Lock не создан или не подтверждён: '+clipped(result?.stderr||'Некорректный результат.'),'error');
      }catch{if(visible&&request===revision)setStatus('Создание не подтверждено. Проверь наличие dur.lock.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function inspectInventory(){
      if(!visible||busy||dirty||!selected||profile!=='typed')return;
      clear();busy='inventory';const request=++revision;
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
    async function checkFormat(){
      if(!visible||busy||dirty||!selected||profile!=='typed')return;
      clear();busy='fmt';const request=++revision;setStatus('Компилятор проверяет оформление сохранённых файлов…');sync();
      try{
        const r=await api.formatProject('typed');if(!visible||request!==revision||dirty)return;
        const p=r?.report;
        if(r?.profile!=='typed'||!['clean','format_needed'].includes(r.status)||r.ok!==(r.status==='clean')||p?.profile!=='genesis-typed-project-fmt-check-v1'||p.scope!=='layout-only'||p.lock_checked!==false||p.type_checked!==false||p.wrote_files!==false||p.clean!==r.ok||!Array.isArray(p.sources)||p.sources.length<1||p.sources.length>8||r.stderr!==''){
          setStatus('Формат не подтверждён: '+clipped(r?.stderr||'Некорректный отчёт.'),'error');return;
        }
        setStatus(r.ok?'Формат чист · Только оформление':'Требуется форматирование · Файлы не изменены',r.ok?'ok':'error');
        results.append(make('p','dpm-verify-scope','Без lock · Без проверки типов · Без запуска · Только чтение'));
        results.append(make('div','dpm-report-heading',clipped(p.project)+' · '+clipped(p.version)+' · DURPROJECT '+p.manifest_format));
        for(const row of p.sources){
          const group=make('div','dpm-inventory-digest');group.append(make('strong','',clipped(row.file)+' · '+(row.status==='clean'?'чист':'нужен формат')),make('code','dpm-verify-value','Исходный SHA-256: '+clipped(row.source_sha256)),make('code','dpm-verify-value','Предложенный SHA-256: '+clipped(row.formatted_sha256)));results.append(group);
        }
      }catch{if(visible&&request===revision)setStatus('Не удалось проверить формат.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function exportMorph(){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validMorph())return;
      clear();busy='morph';const request=++revision,pin=pinInput.value,target=morphTarget.value,name=morphName.value;
      setStatus('Выбери родительскую папку для нового проекта…');sync();
      try{const r=await api.exportMorphProject('typed',target,pin,name);if(!visible||request!==revision||dirty)return;
        const p=r?.report;
        if(r?.ok!==true||r.status!=='exported'||p?.profile!=='genesis-typed-project-morph-v1'||p.lock_sha256!==pin||p.target!==target||p.executed!==false||p.proof!==false||r.destination!==name){setStatus(r?.status==='cancelled'?'Экспорт отменён.':clipped(r?.stderr||'Экспорт не подтверждён.'),r?.status==='cancelled'?'':'error');return;}
        verifyResult=true;setStatus('Экспорт проверен · '+(target==='c'?'C11':target==='rust'?'Rust':target==='python'?'Python 3':target==='javascript'?'JavaScript · Node ESM':target==='typescript'?'TypeScript · Node ESM':target==='cpp'?'C++17':target==='kotlin'?'Kotlin/JVM':'Go')+' · '+name,'ok');
        results.append(make('p','dpm-verify-scope','Новая папка · Без запуска · Не доказательство эквивалентности · Исходный текст не включён'));
        for(const [label,value] of [['Lock SHA-256',p.lock_sha256],['IR8 SHA-256',p.ir_sha256],...p.sources.map(x=>['Источник · '+x.file,x.sha256]),...p.outputs.map(x=>['Выход · '+x.file,x.sha256])]){const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-verify-value',value));results.append(row);}
        status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus('Экспорт не подтверждён. Проверь новую папку.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function verifyMorph(){
      if(!visible||busy||dirty||!selected||profile!=='typed'||morphVerify.disabled)return;
      clear();busy='morph';const request=++revision,pin=pinInput.value,target=morphTarget.value;
      setStatus('Выбери папку неизменённого экспорта…');sync();
      try{const r=await api.verifyMorphProject('typed',target,pin);if(!visible||request!==revision||dirty)return;
        const p=r?.report;
        if(r?.ok!==true||r.status!=='verified'||p?.profile!=='genesis-typed-project-morph-verified-v1'||p.lock_sha256!==pin||p.target!==target||p.verified!==true||p.exact_membership!==true||p.executed!==false||p.proof!==false||p.wrote_files!==false||p.file_count!==p.members?.length){setStatus(r?.status==='cancelled'?'Проверка отменена.':clipped(r?.stderr||'Совпадение не подтверждено.'),r?.status==='cancelled'?'':'error');status.scrollIntoView?.({block:'start'});return;}
        verifyResult=true;setStatus('Точное совпадение · '+(target==='c'?'C11':target==='rust'?'Rust':target==='python'?'Python 3':target==='javascript'?'JavaScript · Node ESM':target==='typescript'?'TypeScript · Node ESM':target==='cpp'?'C++17':target==='kotlin'?'Kotlin/JVM':'Go')+' · '+p.file_count+' файлов','ok');
        results.append(make('p','dpm-verify-scope','Только чтение · Все байты и состав совпали · Без запуска · Не доказательство эквивалентности и не аутентификация'));
        results.append(make('div','dpm-report-heading',clipped(r.destination)+' · '+p.total_bytes+' байт'));
        for(const [label,value] of [['Lock SHA-256',p.lock_sha256],['Morph manifest SHA-256',p.morph_manifest_sha256],...p.members.map(x=>['Проверен · '+x.file+' · '+x.bytes+' Б',x.sha256])]){const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-verify-value',value));results.append(row);}
        status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus('Совпадение не подтверждено.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function checkDependencies(mode){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validPin()||(mode==='plan'?depsPlan.disabled:depsAudit.disabled))return;
      clear();busy='deps';const request=++revision,pin=pinInput.value,budget=budgetInput.value,input=mode==='plan'?depsRows.value:depsPin.value;
      setStatus('Выбери папку локального реестра…');sync();
      try{const r=await api.projectDependencies('typed',mode,pin,budget,input);if(!visible||request!==revision||dirty)return;
        const p=r?.report,planned=mode==='plan';
        if(r?.ok!==true||r.status!==(planned?'planned':'audited')||p?.profile!==(planned?'genesis-typed-dependency-plan-v1-studio':'genesis-typed-local-dependency-audit-v1')||p.executed!==false||p.wrote_files!==false||p.dependency_count!==p.dependencies?.length||(!planned&&(p.project_lock_sha256!==pin||p.deps_sha256!==input||p.linked!==false||p.signature_verified!==false||p.vulnerability_audit!==false))){setStatus(r?.status==='cancelled'?'Проверка отменена.':clipped(r?.stderr||'Проверка не подтверждена.'),r?.status==='cancelled'?'':'error');status.scrollIntoView?.({block:'start'});return;}
        verifyResult=true;setStatus((planned?'План проверен · ':'Список проверен · ')+p.dependency_count+' пакетов','ok');
        results.append(make('p','dpm-verify-scope','Только чтение · Без связывания и исполнения · Не проверка подписи, уязвимостей или транзитивных зависимостей'));
        if(planned){results.append(make('pre','dpm-documentation',p.canonical));results.append(make('p','dpm-verify-scope','SHA-256 предложенного плана (не независимый pin): '+p.plan_sha256));}
        else results.append(make('p','dpm-verify-scope','SHA-256 проверенного dur.deps: '+p.deps_sha256));
        for(const e of p.dependencies){const row=make('div','dpm-inventory-digest');row.append(make('strong','',e.name+' · '+e.version+' · '+e.package_bytes+' Б'),make('code','dpm-verify-value',e.package_sha256));if(!planned)row.append(make('code','dpm-verify-value','IR8: '+e.ir_sha256),make('code','dpm-verify-value','Fuel ≤ '+e.max_fuel+' · slots ≤ '+e.max_live_scalar_slots));results.append(row);}
        status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus('Проверка не подтверждена.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function checkIntent(mode){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validIntent()||(mode==='plan'?intentPlan.disabled:intentStage.disabled))return;
      const key=intentKey(),approval=mode==='stage'?reviewedIntent?.sha:'',pin=pinInput.value,budget=budgetInput.value,deps=depsPin.value,action=intentAction.value,input=intentTuple.value;
      if(mode==='stage'&&(!reviewedIntent||reviewedIntent.key!==key))return;
      clear();busy='deps';const request=++revision;setStatus(mode==='plan'?'Выбери реестр для плана намерения…':'Выбери реестр для отдельного файла-кандидата…');sync();
      try{
        const r=await api.projectDependencyIntent('typed',mode,pin,budget,deps,action,input,approval);if(!visible||request!==revision||dirty)return;
        const p=r?.report,planned=mode==='plan';
        if(r?.ok!==true||r.status!==(planned?'planned':'staged')||p?.profile!==(planned?'genesis-typed-dependency-intent-v1-studio':'genesis-typed-dependency-edit-v1')||p.action!==action||p.project_lock_sha256!==pin||p.previous_deps_sha256!==deps||!(/^[a-f0-9]{64}$/.test(p.proposed_deps_sha256))||typeof p.canonical!=='string'||p.canonical.length>4096||p.dependency_count!==p.dependencies?.length||p.executed!==false||p.active_dependencies_changed!==false||p.linked!==false||p.resolved_transitively!==false||p.signature_verified!==false||p.wrote_files!==!planned||(!planned&&(p.file!=='dur.deps.next'||p.proposed_deps_sha256!==approval))){
          setStatus(r?.status==='cancelled'?'Проверка отменена.':clipped(r?.stderr||'Намерение не подтверждено.'),r?.status==='cancelled'?'':'error');status.scrollIntoView?.({block:'start'});return;
        }
        verifyResult=true;
        if(planned)reviewedIntent={key,sha:p.proposed_deps_sha256};
        setStatus(planned?'Намерение проверено · '+p.dependency_count+' пакетов':'dur.deps.next создан · активный список не изменён','ok');
        results.append(make('p','dpm-verify-scope',planned?'Только чтение · Проверь предложенный список перед отдельной публикацией кандидата.':'Отдельный файл-кандидат · Без замены dur.deps.'));
        results.append(make('p','dpm-verify-scope','Без связывания, запуска, транзитивного разрешения и проверки подписи.'));
        for(const [label,value] of [['Старый независимый SHA-256',p.previous_deps_sha256],['SHA-256 предложенного плана (не независимый pin)',p.proposed_deps_sha256]]){const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-verify-value',value));results.append(row);}
        results.append(make('pre','dpm-documentation',p.canonical));status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus(mode==='stage'?'Не удалось подтвердить публикацию. Проверь dur.deps.next.':'Намерение не подтверждено.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function checkActivation(mode){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validActivation()||(mode==='review'?activationReview.disabled:activationRun.disabled))return;
      const key=activationKey(),pin=pinInput.value,budget=budgetInput.value,deps=depsPin.value,candidate=activationPin.value,name=mode==='activate'?activationName.value:'';
      if(mode==='activate'&&reviewedActivation!==key)return;
      clear();busy='deps';const request=++revision;setStatus(mode==='review'?'Выбери реестр для проверки кандидата…':'Выбери реестр и новую родительскую папку…');sync();
      try{
        const r=await api.projectDependencyActivation('typed',mode,pin,budget,deps,candidate,name);if(!visible||request!==revision||dirty)return;
        const p=r?.report,review=mode==='review';
        if(r?.ok!==true||r.status!==(review?'reviewed':'activated')||p?.profile!==(review?'genesis-typed-dependency-activation-review-v1-studio':'genesis-typed-dependency-activation-v1')||p.project_lock_sha256!==pin||p.previous_deps_sha256!==deps||p.active_deps_sha256!==candidate||!['add','remove','update'].includes(p.action)||typeof p.canonical!=='string'||p.canonical.length>4096||p.dependency_count!==p.dependencies?.length||p.original_project_changed!==false||p.executed!==false||p.linked!==false||p.resolved_transitively!==false||p.signature_verified!==false||p.wrote_files!==!review||(!review&&(p.new_project!==true||p.artifact_regenerated!==true||r.destination!==name))){
          setStatus(r?.status==='cancelled'?'Проверка отменена.':clipped(r?.stderr||'Перенос не подтверждён.'),r?.status==='cancelled'?'':'error');status.scrollIntoView?.({block:'start'});return;
        }
        verifyResult=true;if(review)reviewedActivation=key;
        setStatus(review?'Кандидат проверен · '+p.dependency_count+' пакетов':'Новый проект создан · исходный не изменён','ok');
        results.append(make('p','dpm-verify-scope',review?'Только чтение · Проверь предложенный список перед созданием новой папки.':'Новая папка '+clipped(r.destination)+' · Независимый lock сохранён · IR заново построен · Исходный проект не заменялся.'));
        results.append(make('p','dpm-verify-scope','Без связывания, запуска, транзитивного разрешения и проверки подписи.'));
        for(const [label,value] of [['Старый независимый SHA-256',p.previous_deps_sha256],['Независимый SHA-256 кандидата',p.active_deps_sha256],['IR SHA-256',p.ir_sha256]]){const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-verify-value',value));results.append(row);}
        results.append(make('pre','dpm-documentation',p.canonical));status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus(mode==='activate'?'Не удалось подтвердить создание. Проверь выбранную новую папку.':'Кандидат не подтверждён.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function checkResolution(mode){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validPin()||(mode==='catalog'?resolverCatalog.disabled:resolverRun.disabled))return;
      clear();busy='deps';const request=++revision,pin=pinInput.value,budget=budgetInput.value,catalog=mode==='catalog'?'':resolverPin.value,req=mode==='catalog'?'':resolverRows.value;
      setStatus('Выбери папку локального реестра…');sync();
      try{
        const r=await api.projectDependencyResolve('typed',mode,pin,budget,catalog,req);if(!visible||request!==revision||dirty)return;
        const p=r?.report,observed=mode==='catalog';
        if(r?.ok!==true||r.status!==(observed?'catalog':'resolved')||p?.profile!==(observed?'genesis-typed-dependency-catalog-v1-studio':'genesis-typed-dependency-resolution-v1-studio')||p.project_lock_sha256!==pin||!(/^[a-f0-9]{64}$/.test(p.catalog_sha256))||(!observed&&(p.catalog_sha256!==catalog||!(/^[a-f0-9]{64}$/.test(p.plan_sha256))||p.dependency_count!==p.dependencies?.length))||typeof p.canonical!=='string'||p.canonical.length>16384||p.executed!==false||p.wrote_files!==false||p.linked!==false||p.resolved_transitively!==false||p.signature_verified!==false){
          setStatus(r?.status==='cancelled'?'Проверка отменена.':clipped(r?.stderr||'Разрешение не подтверждено.'),r?.status==='cancelled'?'':'error');status.scrollIntoView?.({block:'start'});return;
        }
        verifyResult=true;
        setStatus(observed?'Локальный каталог · '+p.dependency_count+' пакетов':'План версий проверен · '+p.dependency_count+' пакетов','ok');
        results.append(make('p','dpm-verify-scope',observed?'Только локальная самосогласованность, не независимый pin и не подпись.':'Только чтение · Числовой выбор версий из независимо закреплённого каталога. Не публикует и не активирует зависимости.'));
        const digest=make('div','dpm-inventory-digest');digest.append(make('strong','',observed?'Наблюдаемый SHA-256 каталога (не независимый pin)':'Независимый SHA-256 каталога'),make('code','dpm-verify-value',p.catalog_sha256));results.append(digest);
        if(!observed){const result=make('div','dpm-inventory-digest');result.append(make('strong','','SHA-256 предложенного плана (не независимый pin)'),make('code','dpm-verify-value',p.plan_sha256));results.append(result);}
        results.append(make('pre','dpm-documentation',p.canonical));results.append(make('p','dpm-verify-scope','Без связывания, запуска, сети, транзитивного разрешения и проверки подписи.'));status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus('Разрешение не подтверждено.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function checkGraph(){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validPin()||graphRun.disabled)return;
      clear();busy='deps';const request=++revision,pin=pinInput.value,budget=budgetInput.value,catalog=resolverPin.value,graph=graphPin.value,req=resolverRows.value;
      setStatus('Выбери папку реестра и файл графа…');sync();
      try{
        const r=await api.projectDependencyGraph('typed',pin,budget,catalog,graph,req);if(!visible||request!==revision||dirty)return;const p=r?.report;
        if(r?.ok!==true||r.status!=='graph-resolved'||p?.profile!=='genesis-typed-dependency-graph-resolution-v1-studio'||p.project_lock_sha256!==pin||p.catalog_sha256!==catalog||p.graph_sha256!==graph||!(/^[a-f0-9]{64}$/.test(p.plan_sha256))||!Number.isInteger(p.dependency_count)||p.dependency_count<0||p.dependency_count>8||typeof p.canonical!=='string'||p.canonical.length>16384||!p.canonical.startsWith('DURGRAPHLOCK 1\n')||['executed','wrote_files','linked','signature_verified'].some(k=>p[k]!==false)){
          setStatus(r?.status==='cancelled'?'Проверка отменена.':clipped(r?.stderr||'Граф не подтверждён.'),r?.status==='cancelled'?'':'error');status.scrollIntoView?.({block:'start'});return;
        }
        reviewedGraph={key:graphKey(),sha:p.plan_sha256};verifyResult=true;setStatus('План внешнего графа проверен · '+p.dependency_count+' пакетов','ok');
        results.append(make('p','dpm-verify-scope','Ограниченный транзитивный поиск по внешнему закреплённому графу, зависимости раньше владельцев. Только план, не DURDEPS lock.'));
        for(const [label,value] of [['Независимый SHA-256 каталога',p.catalog_sha256],['Независимый SHA-256 графа',p.graph_sha256],['SHA-256 плана (не независимый pin)',p.plan_sha256]]){const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-verify-value',value));results.append(row);}
        results.append(make('pre','dpm-documentation',p.canonical));results.append(make('p','dpm-verify-scope','Без установки, публикации, связывания, запуска, сети, изменения файлов и проверки подписи.'));status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus('Граф не подтверждён.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function checkGraphLock(mode){
      if(!visible||busy||dirty||!selected||profile!=='typed'||!validPin()||(mode==='lock'?graphLock.disabled:graphVerify.disabled))return;
      const expected=mode==='lock'?reviewedGraph.sha:graphLockPin.value,pin=pinInput.value,budget=budgetInput.value,catalog=resolverPin.value,graph=graphPin.value,req=mode==='lock'?resolverRows.value:'';
      clear();busy='deps';const request=++revision;setStatus('Выбери папку реестра и файл графа для '+(mode==='lock'?'создания lock…':'проверки lock…'));sync();
      try{
        const r=await api.projectDependencyGraphLock('typed',mode,pin,budget,catalog,graph,req,expected);if(!visible||request!==revision||dirty)return;const p=r?.report,action=mode==='lock'?'locked':'verified';
        if(r?.ok!==true||r.status!==action||p?.profile!=='genesis-typed-external-graph-lock-v1'||p.action!==action||p.file!=='dur.graphlock'||p.project_lock_sha256!==pin||p.catalog_sha256!==catalog||p.graph_sha256!==graph||p.graph_lock_sha256!==expected||p.canonical_plan_verified!==true||p.wrote_files!==(mode==='lock')||['active_dependencies_changed','package_native_dependencies','linked','signature_verified','executed'].some(k=>p[k]!==false)||typeof p.canonical!=='string'||p.canonical.length>32768||!p.canonical.startsWith('DURGRAPHLOCK 1\n')){
          setStatus(r?.status==='cancelled'?'Проверка отменена.':clipped(r?.stderr||'Graph lock не подтверждён.'),r?.status==='cancelled'?'':'error');status.scrollIntoView?.({block:'start'});return;
        }
        verifyResult=true;setStatus(mode==='lock'?'Отдельный dur.graphlock создан':'Точное совпадение dur.graphlock · Только чтение','ok');
        results.append(make('p','dpm-verify-scope',mode==='lock'?'Создан только новый dur.graphlock. Активный dur.deps и исходники не заменены.':'Независимый pin и полный канонический план совпадают. Без записи файлов.'));
        for(const [label,value] of [['Независимый SHA-256 каталога',p.catalog_sha256],['Независимый SHA-256 графа',p.graph_sha256],[mode==='lock'?'SHA-256 нового graph lock (не независимый pin)':'Независимый SHA-256 graph lock',p.graph_lock_sha256]]){const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-verify-value',value));results.append(row);}
        results.append(make('pre','dpm-documentation',p.canonical));results.append(make('p','dpm-verify-scope','Без установки, активации, связывания, запуска, сети и проверки подписи.'));status.scrollIntoView?.({block:'start'});
      }catch{if(visible&&request===revision)setStatus(mode==='lock'?'Запись не подтверждена. Проверь dur.graphlock.':'Graph lock не подтверждён.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function showDocumentation(){
      if(!visible||busy||dirty||!selected||profile!=='typed')return;
      clear();busy='doc';const request=++revision;setStatus('Компилятор проверяет lock и формирует справочник…');sync();
      try{
        const result=await api.docProject('typed');
        if(!visible||request!==revision||dirty)return;
        if(!result?.ok||result.profile!=='typed'||result.status!=='locked'||typeof result.report!=='string'||new TextEncoder().encode(result.report).length>65536){
          setStatus('Документация недоступна. Проверь dur.lock.','error');return;
        }
        results.append(make('pre','dpm-documentation',result.report));
        setStatus('Справочник проверенного снимка · Только чтение · Код не запускался','ok');
      }catch{if(visible&&request===revision)setStatus('Документация недоступна.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function choosePackage(){
      if(!visible||busy||dirty||profile!=='typed')return;
      clear();clearPackage();busy='package-pick';const request=++revision;setStatus('Выбор пакета…');sync();
      try{
        const r=await api.pickPackage();
        if(!visible||request!==revision||dirty)return;
        if(r?.selected&&typeof r.name==='string'&&typeof r.token==='string'&&/^[a-f0-9-]{36}$/.test(r.token)){
          packageToken=r.token;packageLabel=clipped(r.name);setStatus('Введи независимый SHA-256 пакета и бюджет. Код не запускался.','ok');
        }else setStatus('Пакет не выбран.');
      }catch{if(visible&&request===revision)setStatus('Не удалось выбрать пакет.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    async function executePackage(){
      if(!visible||busy||dirty||profile!=='typed'||!validPackage())return;
      clear();busy='package-run';const request=++revision,pin=packagePin.value,budget=packageBudget.value,token=packageToken;
      setStatus('Проверка pin и запуск ограниченной VM…');sync();
      try{
        const r=await api.runPinnedPackage(token,pin,budget);
        if(!visible||request!==revision||dirty||token!==packageToken||pin!==packagePin.value||budget!==packageBudget.value)return;
        const report=r?.report;
        if(r?.ok!==true||!['returned','trapped'].includes(r.status)||report?.profile!=='genesis-typed-package-run-v1'||
          report.package_sha256!==pin||report.budget!==Number(budget)||report.executed!==true||report.signature_verified!==false||report.outcome!==r.status){
          setStatus('Запуск не подтверждён: проверь pin, бюджет и пакет.','error');return;
        }
        verifyResult=true;
        const value=r.status==='returned'?report.value?.int:report.trap?.kind;
        setStatus((r.status==='returned'?'VM вернула результат: ':'VM остановлена (trap): ')+clipped(value),r.status==='returned'?'ok':'error');
        results.append(make('div','dpm-report-heading','Пакет · '+clipped(report.project)+' · '+clipped(report.version)));
        for(const [label,v] of [['SHA-256 пакета',report.package_sha256],['Результат / trap',value],['Fuel использовано',report.fuel_used],['Верхняя граница fuel',report.max_fuel],['Бюджет',report.budget]]){
          const row=make('div','dpm-inventory-digest');row.append(make('strong','',label),make('code','dpm-package-value',clipped(v)));results.append(row);
        }
        results.append(make('p','dpm-verify-scope','Ограниченная typed VM; подпись не проверена. Не изоляция ОС и не машинная сертификация.'));
      }catch{if(visible&&request===revision)setStatus('Запуск не подтверждён.','error');}
      finally{busy=null;if(visible&&request!==revision)idleStatus();sync();}
    }
    if(depsPlan){depsPlan.onclick=()=>checkDependencies('plan');depsAudit.onclick=()=>checkDependencies('audit');depsRows.oninput=pinChanged;depsPin.oninput=pinChanged;}
    if(intentControls){intentAction.onchange=pinChanged;intentTuple.oninput=pinChanged;intentPlan.onclick=()=>checkIntent('plan');intentStage.onclick=()=>checkIntent('stage');}
    if(activationControls){activationPin.oninput=pinChanged;activationName.oninput=pinChanged;activationReview.onclick=()=>checkActivation('review');activationRun.onclick=()=>checkActivation('activate');}
    if(resolverControls){resolverPin.oninput=pinChanged;resolverRows.oninput=pinChanged;resolverCatalog.onclick=()=>checkResolution('catalog');resolverRun.onclick=()=>checkResolution('resolve');if(graphControls){graphPin.oninput=pinChanged;graphRun.onclick=checkGraph;if(graphLock){graphLock.onclick=()=>checkGraphLock('lock');graphLockPin.oninput=pinChanged;graphVerify.onclick=()=>checkGraphLock('verify');}}}
    if(morphVerify)morphVerify.onclick=verifyMorph;
    if(morphExport){morphExport.onclick=exportMorph;morphName.oninput=pinChanged;morphTarget.onchange=pinChanged;}
    if(packagePick)packagePick.onclick=choosePackage;
    if(packageRun)packageRun.onclick=executePackage;
    if(packagePin)packagePin.oninput=packageChanged;
    if(packageBudget)packageBudget.oninput=packageChanged;
    if(documentation)documentation.onclick=showDocumentation;if(format)format.onclick=checkFormat;pick.onclick=choose;run.onclick=execute;if(createLock)createLock.onclick=lockProject;if(verify)verify.onclick=verifyPinned;if(pinInput)pinInput.oninput=pinChanged;if(budgetInput)budgetInput.oninput=pinChanged;if(inventory)inventory.onclick=inspectInventory;profileSelect.onchange=changeProfile;sync();
    return Object.freeze({open,close,setDirty,invalidateComparison});
  }
  if(typeof module==='object'&&module.exports)module.exports={createDpmPanel,sourceDiff};
  else root.createDpmPanel=createDpmPanel;
})(typeof globalThis==='object'?globalThis:this);
