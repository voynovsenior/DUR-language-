'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const api = {};
for (const name of ['openFile','openFolder','openEntry','saveFile','morphPreview','dirty','confirmDrop','forget','refreshProject'])
  api[name] = (...args) => ipcRenderer.invoke('dur:' + name, ...args);
api.execute = (...args) => {
  if ((args.length!==2 && args.length!==3) || !['check','run'].includes(args[0]) ||
      typeof args[1]!=='string' || (args.length===3 && !['legacy','typed'].includes(args[2])))
    throw Error('Недопустимые аргументы запуска.');
  return ipcRenderer.invoke('dur:execute',...args);
};
// DPM's project path and fixed command are main-process state only.
for (const name of ['pickTestProject','testProject'])
  api[name] = (...args) => {
    if (args.length>1 || (args.length===1 && !['legacy','typed'].includes(args[0])))
      throw Error('Недопустимый профиль проекта.');
    return ipcRenderer.invoke('dur:' + name,...args);
  };
api.invalidateProjectImport=(...args)=>{if(args.length)throw Error('Недопустимый запрос.');return ipcRenderer.invoke('dur:invalidateProjectImport');};
api.importCProject=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[0]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[1])))throw Error('Недопустимый импорт проекта.');return ipcRenderer.invoke('dur:importCProject',...args);};
api.importPythonProject=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[0]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[1])))throw Error('Недопустимый импорт проекта.');return ipcRenderer.invoke('dur:importPythonProject',...args);};
api.importTypeScriptProject=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[0]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[1])))throw Error('Недопустимый импорт проекта.');return ipcRenderer.invoke('dur:importTypeScriptProject',...args);};
api.importJavaScriptProject=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[0]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[1])))throw Error('Недопустимый импорт проекта.');return ipcRenderer.invoke('dur:importJavaScriptProject',...args);};
api.importCppProject=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[0]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[1])))throw Error('Недопустимый импорт проекта.');return ipcRenderer.invoke('dur:importCppProject',...args);};
api.importRustProject=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[0]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[1])))throw Error('Недопустимый импорт проекта.');return ipcRenderer.invoke('dur:importRustProject',...args);};
api.importGoProject=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[0]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[1])))throw Error('Недопустимый импорт проекта.');return ipcRenderer.invoke('dur:importGoProject',...args);};
api.importTypedFiles=(...args)=>{
  if(args.length!==2||!['source','metadata'].includes(args[0])||!(['c','rust','python','go'].includes(args[1])||(args[0]==='source'&&['javascript','java','typescript','kotlin','csharp','swift','zig','cpp','wat'].includes(args[1]))))
    throw Error('Недопустимые аргументы импорта.');
  return ipcRenderer.invoke('dur:importTypedFiles',...args);
};
api.inspectTyped=(...args)=>{
  if(args.length!==2||!['ir','arm64-macos','arm64-linux','x86_64-linux'].includes(args[0])||typeof args[1]!=='string')
    throw Error('Недопустимый запрос инспекции.');
  return ipcRenderer.invoke('dur:inspectTyped',...args);
};
api.invalidateInspection=(...args)=>{
  if(args.length!==0)throw Error('Недопустимый запрос инспекции.');
  return ipcRenderer.invoke('dur:invalidateInspection');
};
api.saveInspection=(...args)=>{
  if(args.length!==1||typeof args[0]!=='string'||!/^[a-f0-9-]{36}$/.test(args[0]))
    throw Error('Недопустимый запрос сохранения.');
  return ipcRenderer.invoke('dur:saveInspection',args[0]);
};
api.createProjectLock=(...args)=>{
  if(args.length!==1||args[0]!=='typed')throw Error('Недопустимый профиль создания lock.');
  return ipcRenderer.invoke('dur:createProjectLock','typed');
};
api.verifyProjectPinned=(...args)=>{
  if(args.length!==3||args[0]!=='typed'||typeof args[1]!=='string'||!/^[a-f0-9]{64}$/.test(args[1])||
     typeof args[2]!=='string'||!/^[1-9][0-9]{0,4}$/.test(args[2])||Number(args[2])>65536)throw Error('Некорректный pin или бюджет.');
  return ipcRenderer.invoke('dur:verifyProjectPinned',...args);
};
for(const name of ['pickPackage','invalidatePackage'])api[name]=(...args)=>{
  if(args.length)throw Error('Недопустимый запрос.');
  return ipcRenderer.invoke('dur:'+name);
};
for(const name of ['pickRegistryRoot','pickRegistryPackage','pickRegistryRestoreParent','invalidateRegistry'])api[name]=(...args)=>{
  if(args.length)throw Error('Недопустимый запрос реестра.');
  return ipcRenderer.invoke('dur:'+name);
};
api.registryRestore=(...args)=>{
  if(args.length!==3||typeof args[0]!=='string'||!/^[a-f0-9]{64}$/.test(args[0])||typeof args[1]!=='string'||
     !/^[1-9][0-9]{0,4}$/.test(args[1])||Number(args[1])>65536||typeof args[2]!=='string'||!/^[a-z][a-z0-9_-]{0,63}$/.test(args[2])||
     /^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(args[2]))throw Error('Недопустимый запрос восстановления.');
  return ipcRenderer.invoke('dur:registryRestore',...args);
};
api.registryInventory=(...args)=>{
  if(args.length!==1||typeof args[0]!=='string'||!/^[1-9][0-9]{0,4}$/.test(args[0])||Number(args[0])>65536)throw Error('Недопустимый бюджет.');
  return ipcRenderer.invoke('dur:registryInventory',args[0]);
};
api.registryAction=(...args)=>{
  if(args.length!==3||!['publish','verify','run-verified'].includes(args[0])||typeof args[1]!=='string'||!/^[a-f0-9]{64}$/.test(args[1])||
     typeof args[2]!=='string'||!/^[1-9][0-9]{0,4}$/.test(args[2])||Number(args[2])>65536)throw Error('Недопустимый запрос реестра.');
  return ipcRenderer.invoke('dur:registryAction',...args);
};
api.runPinnedPackage=(...args)=>{
  if(args.length!==3||typeof args[0]!=='string'||!/^[a-f0-9-]{36}$/.test(args[0])||
    typeof args[1]!=='string'||!/^[a-f0-9]{64}$/.test(args[1])||typeof args[2]!=='string'||!/^[1-9][0-9]{0,4}$/.test(args[2])||Number(args[2])>65536)throw Error('Недопустимые аргументы пакета.');
  return ipcRenderer.invoke('dur:runPinnedPackage',...args);
};
api.invalidateShield=(...args)=>{if(args.length)throw Error('Некорректный запрос Shield.');return ipcRenderer.invoke('dur:invalidateShield');};
api.runShield=(...args)=>{
  if(args.length!==4||!['check','run'].includes(args[0])||typeof args[1]!=='string'||
     !args.slice(2).every(v=>typeof v==='string'&&/^[1-9][0-9]{0,4}$/.test(v)&&Number(v)<=65536))throw Error('Некорректный запрос Shield.');
  return ipcRenderer.invoke('dur:runShield',...args);
};
api.openSentinelReport=(...args)=>{
  if(args.length)throw Error('Недопустимый запрос отчёта.');
  return ipcRenderer.invoke('dur:openSentinelReport');
};
api.projectDependencyGraphLock=(...args)=>{if(args.length!==8||args[0]!=='typed'||!['lock','verify'].includes(args[1])||![args[2],args[4],args[5],args[7]].every(x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x))||typeof args[3]!=='string'||!(/^[1-9][0-9]{0,4}$/.test(args[3]))||Number(args[3])>65536||typeof args[6]!=='string'||args[6].length>4096||(args[1]==='verify'&&args[6]!==''))throw Error('Недопустимый graph lock.');return ipcRenderer.invoke('dur:projectDependencyGraphLock',...args);};
api.projectDependencyGraph=(...args)=>{if(args.length!==6||args[0]!=='typed'||typeof args[1]!=='string'||!(/^[a-f0-9]{64}$/.test(args[1]))||typeof args[2]!=='string'||!(/^[1-9][0-9]{0,4}$/.test(args[2]))||Number(args[2])>65536||typeof args[3]!=='string'||typeof args[4]!=='string'||!(/^[a-f0-9]{64}$/.test(args[3]))||!(/^[a-f0-9]{64}$/.test(args[4]))||typeof args[5]!=='string'||args[5].length>4096)throw Error('Недопустимый граф зависимостей.');return ipcRenderer.invoke('dur:projectDependencyGraph',...args);};
api.projectDependencyResolve=(...args)=>{if(args.length!==6||args[0]!=='typed'||!['catalog','resolve'].includes(args[1])||typeof args[2]!=='string'||!(/^[a-f0-9]{64}$/.test(args[2]))||typeof args[3]!=='string'||!(/^[1-9][0-9]{0,4}$/.test(args[3]))||Number(args[3])>65536||typeof args[4]!=='string'||typeof args[5]!=='string'||args[5].length>4096||(args[1]==='resolve'?!(/^[a-f0-9]{64}$/.test(args[4])):args[4]!==''||args[5]!==''))throw Error('Недопустимое разрешение версий.');return ipcRenderer.invoke('dur:projectDependencyResolve',...args);};
api.projectDependencyActivation=(...args)=>{if(args.length!==7||args[0]!=='typed'||!['review','activate'].includes(args[1])||[args[2],args[4],args[5]].some(x=>typeof x!=='string'||!(/^[a-f0-9]{64}$/.test(x)))||typeof args[3]!=='string'||!(/^[1-9][0-9]{0,4}$/.test(args[3]))||Number(args[3])>65536||(args[1]==='activate'?(typeof args[6]!=='string'||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[6]))):args[6]!==''))throw Error('Недопустимый перенос зависимостей.');return ipcRenderer.invoke('dur:projectDependencyActivation',...args);};
api.projectDependencyIntent=(...args)=>{if(args.length!==8||args[0]!=='typed'||!['plan','stage'].includes(args[1])||typeof args[2]!=='string'||!(/^[a-f0-9]{64}$/.test(args[2]))||typeof args[3]!=='string'||!(/^[1-9][0-9]{0,4}$/.test(args[3]))||Number(args[3])>65536||typeof args[4]!=='string'||!(/^[a-f0-9]{64}$/.test(args[4]))||!['add','remove','update'].includes(args[5])||typeof args[6]!=='string'||args[6].length>256||(args[1]==='stage'?(typeof args[7]!=='string'||!(/^[a-f0-9]{64}$/.test(args[7]))):args[7]!==''))throw Error('Недопустимое намерение зависимости.');return ipcRenderer.invoke('dur:projectDependencyIntent',...args);};
api.projectDependencies=(...args)=>{if(args.length!==5||args[0]!=='typed'||!['plan','audit'].includes(args[1])||!(/^[a-f0-9]{64}$/.test(args[2]))||!(/^[1-9][0-9]{0,4}$/.test(args[3]))||Number(args[3])>65536||typeof args[4]!=='string'||args[4].length>4096)throw Error('Недопустимая проверка зависимостей.');return ipcRenderer.invoke('dur:projectDependencies',...args);};
api.verifyMorphProject=(...args)=>{if(args.length!==3||args[0]!=='typed'||!['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(args[1])||!(/^[a-f0-9]{64}$/.test(args[2])))throw Error('Недопустимая проверка проекта.');return ipcRenderer.invoke('dur:verifyMorphProject',...args);};
api.exportMorphProject=(...args)=>{if(args.length!==4||args[0]!=='typed'||!['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(args[1])||!(/^[a-f0-9]{64}$/.test(args[2]))||!(/^[a-z][a-z0-9_-]{0,63}$/.test(args[3])))throw Error('Недопустимый экспорт проекта.');return ipcRenderer.invoke('dur:exportMorphProject',...args);};
api.formatProject=(...args)=>{if(args.length!==1||args[0]!=='typed')throw Error('Недопустимый профиль формата.');return ipcRenderer.invoke('dur:formatProject','typed');};
api.docProject=(...args)=>{
  if(args.length!==1||args[0]!=='typed')throw Error('Недопустимый профиль документации.');
  return ipcRenderer.invoke('dur:docProject','typed');
};
api.inventoryProject=(...args)=>{
  if(args.length!==1||args[0]!=='typed')throw Error('Недопустимый профиль состава.');
  return ipcRenderer.invoke('dur:inventoryProject','typed');
};
api.invalidateInventory=(...args)=>{
  if(args.length!==0)throw Error('Недопустимый запрос состава.');
  return ipcRenderer.invoke('dur:invalidateInventory');
};
api.previewInventorySource=(...args)=>{
  if(args.length!==2||typeof args[0]!=='string'||!/^[a-f0-9-]{36}$/.test(args[0])||
     !Number.isSafeInteger(args[1])||args[1]<0||args[1]>7)throw Error('Недопустимый запрос просмотра исходника.');
  return ipcRenderer.invoke('dur:previewInventorySource',...args);
};
api.traceTyped=(...args)=>{
  if(args.length!==1||typeof args[0]!=='string')throw Error('Некорректный запрос Time Machine.');
  return ipcRenderer.invoke('dur:traceTyped',args[0]);
};
api.invalidateTrace=(...args)=>{
  if(args.length)throw Error('Некорректный запрос Time Machine.');
  return ipcRenderer.invoke('dur:invalidateTrace');
};
api.diagnoseTyped=(...args)=>{
  if(args.length!==1||typeof args[0]!=='string')throw Error('Некорректный запрос диагностики.');
  return ipcRenderer.invoke('dur:diagnoseTyped',args[0]);
};
api.invalidateDiagnostics=(...args)=>{
  if(args.length)throw Error('Некорректный запрос диагностики.');
  return ipcRenderer.invoke('dur:invalidateDiagnostics');
};
for(const name of ['trinitySupported','invalidateTrinity'])api[name]=(...args)=>{if(args.length)throw Error('Некорректный запрос Trinity.');return ipcRenderer.invoke('dur:'+name);};
api.pickTrinity=(...args)=>{if(args.length!==1||!['vectors','node'].includes(args[0]))throw Error('Некорректный выбор Trinity.');return ipcRenderer.invoke('dur:pickTrinity',args[0]);};
api.runTrinity=(...args)=>{if(args.length!==2||typeof args[0]!=='string'||typeof args[1]!=='string'||!/^[a-f0-9]{64}$/.test(args[1]))throw Error('Некорректный запрос Trinity.');return ipcRenderer.invoke('dur:runTrinity',...args);};
api.openGenericExample=(...args)=>{if(args.length)throw Error('Некорректный запрос примера.');return ipcRenderer.invoke('dur:openGenericExample');};
api.openMarkerExample=(...args)=>{if(args.length)throw Error('Некорректный запрос примера.');return ipcRenderer.invoke('dur:openMarkerExample');};
api.openTraitExample=(...args)=>{if(args.length)throw Error('Некорректный запрос примера.');return ipcRenderer.invoke('dur:openTraitExample');};
api.openOptionResultExample=(...args)=>{if(args.length)throw Error('Некорректный запрос примера.');return ipcRenderer.invoke('dur:openOptionResultExample');};
api.openTwoTraitExample=(...args)=>{if(args.length)throw Error('Некорректный запрос примера.');return ipcRenderer.invoke('dur:openTwoTraitExample');};
api.phase80NativeSupported=(...args)=>{if(args.length)throw Error('request');return ipcRenderer.invoke('dur:phase80NativeSupported');};
api.phase80Reset=(...args)=>{if(args.length)throw Error('request');return ipcRenderer.invoke('dur:phase80Reset');};
api.phase80Pick=(...args)=>{if(args.length!==1||!['project','exported','vectors','interpreter','compiler','package','metadata','registry'].includes(args[0]))throw Error('request');return ipcRenderer.invoke('dur:phase80Pick',args[0]);};
api.phase80Act=(...args)=>{if(args.length!==4||!['python','cpp-trinity','metadata','verify-metadata','registry-metadata','registry-verify-metadata'].includes(args[0])||args.slice(1).some(x=>typeof x!=='string'||x.length>64))throw Error('request');return ipcRenderer.invoke('dur:phase80Act',...args);};
contextBridge.exposeInMainWorld('studio', Object.freeze(api));
