'use strict';
const { app, BrowserWindow, dialog, ipcMain, session, Menu } = require('electron');
const fs = require('node:fs/promises');
const path = require('node:path');
const { fileURLToPath, pathToFileURL } = require('node:url');
const os = require('node:os');
const { randomUUID, createHash } = require('node:crypto');
const { SAMPLE, validateText, execute, executeTyped, morphPreview, indexProject, load, runProjectTests, importChoice, readImportSnapshot, importTyped, IMPORT_IR_LIMIT, inspectTyped, validateInspectionOutput, inspectionExtension, saveInspectionOutput, inspectionSourceSpans, runProjectInventory, runProjectDoc, runProjectFormat, previewProjectSource, createProjectLock, validProjectPin, verifyProjectPinned, runPinnedPackage, PACKAGE_LIMIT, recordTypedTimeline, diagnoseTyped, validShieldBudget, runTypedShield } = require('./core.cjs');
const { pickerFixtureDir } = require('./smoke_temp.cjs');
const indexPath = path.join(__dirname, 'index.html');
const smoke = process.argv.includes('--dur-studio-smoke');
let page, canonicalIndex;
const distributed = app.isPackaged || path.resolve(__dirname) === path.resolve(process.resourcesPath,'app');
const bin = (!distributed && process.env.DUR_COMPILER_PATH) ||
  path.join(process.resourcesPath, 'compiler', process.platform === 'win32' ? 'dur.exe' : 'dur');
// Never accept a compiler path from the renderer. Development override is
// ignored by packaged builds, just like DUR_COMPILER_PATH above.
const genesisBin = (!distributed && process.env.DUR_GENESIS_PATH) ||
  path.join(process.resourcesPath, 'compiler', process.platform === 'win32' ? 'dur-genesis.exe' : 'dur-genesis');
const docs = new Map(), projectFiles = new Map();
let win, root = null, busy = false, morphBusy = false, importBusy = false, inspectBusy = false, inspectSaveBusy=false, dirty = false;
let dirtyVersion = 0, testSelection = null, testPicking = false, testBusy = false;
let inventoryEpoch=0, inventorySnapshot=null;
function invalidateProjectInventory(){inventoryEpoch++;inventorySnapshot=null;}
// Never populated in normal operation; smoke creates only its own pinned
// temporary fixtures internally. No environment or renderer path override.
let smokeSelections = null, smokeImportSelections = null, smokeSaveSelections=null, smokeLockConfirmations=null;
let inspectionEpoch=0, inspectionExport=null;
function remember(file, content) {
  for (const [id, value] of docs) if (value.file === file) { return {id,name:path.basename(file),content}; }
  const id = randomUUID();
  docs.set(id, { file, original: content });
  return { id, name:path.basename(file), content };
}
const filters = [{name:'Исходный код DUR',extensions:['dur']}];
function discarded() {
  return dialog.showMessageBoxSync(win, { type:'warning', title:'DUR Studio',
    message:'Закрыть без сохранения изменений?', buttons:['Остаться','Не сохранять'],
    defaultId:0, cancelId:0 }) === 1;
}
function handle(name, handler) {
  ipcMain.handle('dur:' + name, async (event,...args) => {
    const frame = event.senderFrame;
    if (!win || event.sender !== win.webContents || !frame || frame !== win.webContents.mainFrame)
      throw Error('Недопустимый источник.');
    const sentUrl = frame.url;
    if (sentUrl !== page) {
      // Windows can expose the same local file using DOS short/long paths or
      // different URL escaping. Resolve the file identity, not a string alias.
      if (process.platform !== 'win32') throw Error('Недопустимый источник.');
      const url = new URL(sentUrl);
      if (url.protocol !== 'file:' || url.host || url.search || url.hash ||
          await fs.realpath(fileURLToPath(url)).catch(() => null) !== canonicalIndex ||
          frame !== win.webContents.mainFrame || frame.url !== sentUrl)
        throw Error('Недопустимый источник.');
    }
    return handler(...args);
  });
}
handle('dirty', value => {
  const next = value === true;
  if (next !== dirty) {dirtyVersion++;invalidateProjectInventory();}
  dirty = next;
});
handle('confirmDrop', discarded);
const {validateSentinelReport,MAX_REPORT}=require('./sentinel_report.cjs');
let sentinelPicking=false,smokeSentinelSelections=null;
handle('openSentinelReport',async (...args)=>{
  if(args.length)throw Error('Недопустимый запрос отчёта.');
  if(sentinelPicking)return {ok:false};
  sentinelPicking=true;
  try{
    const picked=smokeSentinelSelections!==null?(smokeSentinelSelections.shift()||{canceled:true}):
      await dialog.showOpenDialog(win,{properties:['openFile'],filters:[{name:'Sentinel JSON',extensions:['json']}]});
    if(picked.canceled)return {ok:false,canceled:true};
    if(picked.filePaths?.length!==1)return {ok:false};
    const file=picked.filePaths[0],bytes=await readImportSnapshot(file,'json',MAX_REPORT);
    return {ok:true,name:path.basename(file).slice(0,128),report:validateSentinelReport(bytes)};
  }catch{return {ok:false};}finally{sentinelPicking=false;}
});
handle('forget', id => { if(typeof id==='string') docs.delete(id); });
async function checkedExample(filename,args){
  if(args.length)throw Error('Некорректный запрос примера.');
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return {ok:false};
  inspectBusy=true;
  try{
    const content=await load(path.join(__dirname,'fixtures',filename));
    const checked=await executeTyped(genesisBin,'check',content);
    if(!checked.ok||checked.profile!=='typed'||checked.outcome!=='checked')return {ok:false};
    return {ok:true,content};
  }catch{return {ok:false};}finally{inspectBusy=false;}
}
handle('openGenericExample',(...args)=>checkedExample('generic-two.dur',args));
handle('openMarkerExample',(...args)=>checkedExample('generic-marker.dur',args));
handle('openTraitExample',(...args)=>checkedExample('static-trait.dur',args));
handle('openTwoTraitExample',(...args)=>checkedExample('two-static-methods.dur',args));
handle('openOptionResultExample',(...args)=>checkedExample('option-result.dur',args));

handle('openFile', async () => {
  const {canceled,filePaths} = await dialog.showOpenDialog(win,{properties:['openFile'], filters});
  if (canceled) return null;
  const file=await fs.realpath(filePaths[0]); return remember(file, await load(file));
});
handle('openFolder', async () => {
  const {canceled,filePaths} = await dialog.showOpenDialog(win,{properties:['openDirectory']});
  if (canceled) return null;
  const folder=await fs.realpath(filePaths[0]);
  root=folder;return refresh();
});
async function refresh(){
  if(!root) return null;
  const {entries,truncated}=await indexProject(root);
  projectFiles.clear();
  const files=entries.map(relative=>{const key=randomUUID();projectFiles.set(key,relative);return {key,relative:relative.split(path.sep).join('/')};});
  return {name:path.basename(root) || root, files, truncated};
}
handle('refreshProject',refresh);
handle('openEntry', async key => {
  const rel=projectFiles.get(key); if(!rel || !root) throw Error('Открой папку проекта заново.');
  const file=await fs.realpath(path.join(root,rel));
  if (file !== path.join(root,rel)) throw Error('Путь изменился. Открой файл через диалог.');
  return remember(file, await load(file));
});
handle('saveFile', async (id,name,content) => {
  validateText(content);
  const old=docs.get(id);
  let file=old?.file;
  if(file) {
    const now=await load(file);
    if(now!==old.original && now!==content && dialog.showMessageBoxSync(win,{type:'warning',
      message:'Файл изменился на диске. Перезаписать?',buttons:['Отмена','Перезаписать'],defaultId:0,cancelId:0})!==1) return null;
  } else {
    const res=await dialog.showSaveDialog(win,{defaultPath:path.join(root || app.getPath('documents'),path.basename(String(name||'untitled.dur'))),filters});
    if(res.canceled) return null;
    file=res.filePath;
    if(!path.extname(file)){
      file+='.dur';
      try{
        await fs.lstat(file);
        if(dialog.showMessageBoxSync(win,{type:'warning',message:'Файл '+path.basename(file)+' уже существует. Перезаписать?',buttons:['Отмена','Перезаписать'],defaultId:0,cancelId:0})!==1) return null;
      }catch(e){if(e.code!=='ENOENT')throw e;}
    }
    if(path.extname(file).toLowerCase()!=='.dur') throw Error('Сохраняй исходный код с расширением .dur.');
    for(const [key,d] of docs) if(key!==id && d.file===file) throw Error('Этот файл уже открыт в редакторе.');
  }
  // Write and rename beside the destination so an interruption does not truncate an existing document.
  const part=path.join(path.dirname(file),'.dur-'+randomUUID()+'.tmp');
  let priorMode=0o600;try{priorMode=(await fs.lstat(file)).mode & 0o777;}catch(e){if(e.code!=='ENOENT')throw e;}
  try { await fs.writeFile(part,content,{flag:'wx',mode:priorMode}); await fs.rename(part,file); }
  finally { await fs.rm(part,{force:true}).catch(()=>{}); }
  const doc=remember(file, content);docs.get(doc.id).original=content;return doc;
});
// A distinct read-only DPM directory selection, not the editor tree root.
// Retain the canonical path and directory identity exclusively in main.
async function directoryIdentity(folder) {
  const canonical = await fs.realpath(folder);
  const stat = await fs.lstat(canonical, {bigint:true});
  if (!stat.isDirectory() || stat.isSymbolicLink())
    throw Error('Нужна обычная папка проекта.');
  return {root:canonical, dev:stat.dev, ino:stat.ino};
}
async function selectionStillCurrent(selected) {
  try {
    const current = await directoryIdentity(selected.root);
    return selected === testSelection && current.root === selected.root &&
      current.dev === selected.dev && current.ino === selected.ino;
  } catch { return false; }
}
function testError(message) {
  return {ok:false,status:'error',report:null,stderr:message,elapsed:0};
}
// The original zero-argument legacy bridge remains compatible; explicit
// callers get their selected profile echoed. No source/manifest inference.
function projectProfile(args) {
  if (args.length===0) return 'legacy';
  if (args.length!==1 || !['legacy','typed'].includes(args[0]))
    throw Error('Недопустимый профиль проекта.');
  return args[0];
}
function projectDiagnostic(stderr) {
  // Compiler diagnostics can contain absolute file paths. Do not send raw
  // stderr (including paths) to the renderer. Report only known categories.
  const text = typeof stderr === 'string' ? stderr : '';
  if (text.includes('expected version 2 typed project manifest') || text.includes('expected version 1') || text.includes('noncanonical manifest')) return 'Формат проекта не соответствует выбранному профилю; проверь dur.project.';
  if (text.includes('lock mismatch')) return 'Данные проекта не совпадают с dur.lock. Проверь файлы и обнови lock отдельно.';
  if (text.includes('test_ function') || text.includes('test_ functions')) return 'Проверь функции test_ в проекте.';
  if (text.includes('admission failed')) return 'Исходный код проекта не прошёл проверку Genesis.';
  return 'Не удалось протестировать проект. Проверь dur.project, dur.lock и исходный файл.';
}
handle('pickTestProject', async (...args) => {
  const profile=projectProfile(args);
  const tagged=result=>args.length?{...result,profile}:result;
  if (testBusy || testPicking || importBusy || inspectBusy || inspectSaveBusy) throw Error('Дождись завершения текущего действия.');
  testPicking = true;
  invalidateProjectInventory();
  testSelection = null; // cancellation, error and prior selection cannot leak stale state
  try {
    const picked = smokeSelections !== null
      ? (smokeSelections.shift() || {canceled:true,filePaths:[]})
      : await dialog.showOpenDialog(win,{properties:['openDirectory']});
    if (picked.canceled) return tagged({selected:false});
    if (!Array.isArray(picked.filePaths) || picked.filePaths.length!==1 ||
        typeof picked.filePaths[0]!=='string' || !path.isAbsolute(picked.filePaths[0]))
      throw Error('Некорректный выбор папки.');
    const selected = await directoryIdentity(picked.filePaths[0]);
    testSelection = {...selected,profile};
    return tagged({selected:true,name:(path.basename(selected.root)||'Проект').slice(0,128)});
  } catch {
    testSelection=null;
    throw Error('Не удалось выбрать папку проекта.');
  } finally { testPicking=false; }
});
handle('testProject', async (...args) => {
  const profile=projectProfile(args);
  const tagged=result=>args.length?{...result,profile}:result;
  const failed=msg=>tagged(testError(msg));
  if (testPicking || testBusy || busy || morphBusy || importBusy || inspectBusy || inspectSaveBusy)
    return failed('Компилятор или выбор папки уже работает.');
  if (dirty) return failed('Сначала сохрани или закрой изменённый буфер; тесты читают файлы с диска.');
  const selected = testSelection;
  if (!selected) return failed('Сначала выбери папку проекта.');
  if (selected.profile!==profile) { testSelection=null; return failed('Профиль проекта изменился. Выбери папку заново.'); }
  const version = dirtyVersion;
  invalidateProjectInventory();
  testBusy = true;
  try {
    if (!await selectionStillCurrent(selected)) {
      if (testSelection===selected) testSelection=null;
      return failed('Выбранная папка изменилась. Выбери проект заново.');
    }
    if (dirty || dirtyVersion!==version)
      return failed('Буфер изменился. Сохрани изменения и запусти тесты снова.');
    if (!(await fs.stat(genesisBin).catch(() => null))?.isFile())
      return failed('DUR Genesis не установлен в этой сборке Studio.');
    if (!await selectionStillCurrent(selected)) {
      if (testSelection===selected) testSelection=null;
      return failed('Выбранная папка изменилась. Выбери проект заново.');
    }
    if (dirty || dirtyVersion!==version)
      return failed('Буфер изменился. Сохрани изменения и запусти тесты снова.');
    const r = profile==='typed' ? await runProjectTests(genesisBin,selected.root,'typed') : await runProjectTests(genesisBin,selected.root);
    if (!await selectionStillCurrent(selected)) {
      if (testSelection===selected) testSelection=null;
      return failed('Выбранная папка изменилась. Выбери проект заново.');
    }
    if (dirty || dirtyVersion!==version)
      return failed('Буфер изменился во время теста. Запусти тесты для сохранённых файлов снова.');
    if (r.status==='error') return tagged({...testError(projectDiagnostic(r.stderr)),elapsed:r.elapsed});
    // Core verifies the full bounded report schema. Successful or failing
    // test reports contain only data, not paths; raw child stderr never leaves main.
    return tagged({ok:r.ok,status:r.status,report:r.report,stderr:'',elapsed:r.elapsed});
  } catch { return failed('Не удалось выполнить тесты проекта.'); }
  finally { testBusy=false; }
});
// Explicit read-only typed inventory. The same canonical directory identity,
// profile and dirty-version gates used for DPM tests apply. No path, command
// or report can be supplied by the renderer.
handle('inventoryProject',async (...args)=>{
  if(args.length!==1||args[0]!=='typed')throw Error('Состав доступен только для выбранного Typed DPM.');
  const failed=msg=>({...testError(msg),profile:'typed'});
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)
    return failed('Компилятор или выбор папки уже работает.');
  if(dirty)return failed('Сначала сохрани или закрой изменённый буфер; состав читается с диска.');
  const selected=testSelection;
  if(!selected)return failed('Сначала выбери папку проекта.');
  if(selected.profile!=='typed'){testSelection=null;return failed('Выбери папку в профиле Typed DPM заново.');}
  const version=dirtyVersion;
  invalidateProjectInventory();const epoch=inventoryEpoch;
  testBusy=true;
  const stillCurrent=async()=>{
    if(dirty||version!==dirtyVersion||epoch!==inventoryEpoch)return false;
    const same=await selectionStillCurrent(selected);
    return same&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  };
  try{
    if(!await stillCurrent()){if(testSelection===selected)testSelection=null;return failed('Проект или буфер изменился.');}
    if(!(await fs.stat(genesisBin).catch(()=>null))?.isFile())return failed('DUR Genesis не установлен в этой сборке Studio.');
    if(!await stillCurrent()){if(testSelection===selected)testSelection=null;return failed('Проект или буфер изменился.');}
    const r=await runProjectInventory(genesisBin,selected.root);
    if(!await stillCurrent()){if(testSelection===selected)testSelection=null;return failed('Проект или буфер изменился.');}
    if(r.ok&&r.status==='locked'){
      const receipt=randomUUID();
      inventorySnapshot={receipt,selected,version,report:r.report};
      return {ok:true,status:'locked',report:r.report,stderr:'',elapsed:r.elapsed,profile:'typed',receipt};
    }
    return {ok:r.ok,status:r.status,report:r.report,stderr:r.stderr,elapsed:r.elapsed,profile:'typed'};
  }catch{return failed('Не удалось проверить состав проекта.');}
  finally{testBusy=false;}
});
handle('docProject',async (...args)=>{
  if(args.length!==1||args[0]!=='typed')throw Error('Состав доступен только для выбранного Typed DPM.');
  const failed=msg=>({...testError(msg),profile:'typed'});
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)
    return failed('Компилятор или выбор папки уже работает.');
  if(dirty)return failed('Сначала сохрани или закрой изменённый буфер; состав читается с диска.');
  const selected=testSelection;
  if(!selected)return failed('Сначала выбери папку проекта.');
  if(selected.profile!=='typed'){testSelection=null;return failed('Выбери папку в профиле Typed DPM заново.');}
  const version=dirtyVersion;
  invalidateProjectInventory();const epoch=inventoryEpoch;
  testBusy=true;
  const stillCurrent=async()=>{
    if(dirty||version!==dirtyVersion||epoch!==inventoryEpoch)return false;
    const same=await selectionStillCurrent(selected);
    return same&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  };
  try{
    if(!await stillCurrent()){if(testSelection===selected)testSelection=null;return failed('Проект или буфер изменился.');}
    if(!(await fs.stat(genesisBin).catch(()=>null))?.isFile())return failed('DUR Genesis не установлен в этой сборке Studio.');
    if(!await stillCurrent()){if(testSelection===selected)testSelection=null;return failed('Проект или буфер изменился.');}
    const r=await runProjectDoc(genesisBin,selected.root);
    if(!await stillCurrent()){if(testSelection===selected)testSelection=null;return failed('Проект или буфер изменился.');}
    return {ok:r.ok,status:r.status,report:r.report,stderr:r.stderr,elapsed:r.elapsed,profile:'typed'};
  }catch{return failed('Не удалось проверить состав проекта.');}
  finally{testBusy=false;}
});
// Explicit pre-lock layout-only check; same selected canonical project and
// dirty-version gates, no lock/artifact reads, no code execution or writes.
handle('formatProject',async (...args)=>{
  if(args.length!==1||args[0]!=='typed')throw Error('Формат доступен только для выбранного Typed DPM.');
  const failed=msg=>({...testError(msg),profile:'typed'});
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return failed('Компилятор или выбор папки уже работает.');
  if(dirty)return failed('Сначала сохрани или закрой изменённый буфер; формат читается с диска.');
  const selected=testSelection;
  if(!selected||selected.profile!=='typed')return failed('Выбери папку Typed DPM.');
  const version=dirtyVersion;invalidateProjectInventory();const epoch=inventoryEpoch;testBusy=true;
  const stillCurrent=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{
    if(!await stillCurrent())return failed('Проект или буфер изменился.');
    if(!(await fs.stat(genesisBin).catch(()=>null))?.isFile())return failed('DUR Genesis не установлен в этой сборке Studio.');
    const r=await runProjectFormat(genesisBin,selected.root,stillCurrent);
    if(!await stillCurrent())return failed('Проект или буфер изменился.');
    return {ok:r.ok,status:r.status,report:r.report,stderr:r.stderr,elapsed:r.elapsed,profile:'typed'};
  }catch{return failed('Не удалось проверить формат проекта.');}
  finally{testBusy=false;}
});
// Only first-lock creation, with a native confirmation tied to the
// selected canonical folder. No renderer path, arbitrary args or overwrite.
handle('createProjectLock',async (...args)=>{
  if(args.length!==1||args[0]!=='typed')throw Error('Создание lock доступно только в Typed DPM.');
  const reply=(status,stderr)=>({ok:false,status,report:null,stderr,elapsed:0,profile:'typed'});
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return reply('error','Компилятор уже работает.');
  if(dirty)return reply('error','Сначала сохрани изменённые файлы.');
  const selected=testSelection;
  if(!selected||selected.profile!=='typed')return reply('error','Выбери папку Typed DPM заново.');
  invalidateProjectInventory();
  const version=dirtyVersion,epoch=inventoryEpoch;
  testBusy=true;
  const current=async()=>{
    if(dirty||version!==dirtyVersion||epoch!==inventoryEpoch)return false;
    return await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  };
  try{
    if(!await current())return reply('error','Проект изменился.');
    // Refuse existing destination before bothering the owner with a dialog.
    try{await fs.lstat(path.join(selected.root,'dur.lock'));return reply('exists','dur.lock уже существует. Перезапись запрещена.');}
    catch(e){if(e.code!=='ENOENT')return reply('error','Не удалось проверить наличие dur.lock.');}
    const answer=smokeLockConfirmations!==null
      ? {response:smokeLockConfirmations.shift()??0}
      : await dialog.showMessageBox(win,{type:'question',title:'DUR Studio · Typed DPM',
          message:'Создать первый dur.lock?',detail:'Папка: '+selected.root+'\nБудут проверены сохранённые исходники. Существующий lock не будет заменён.',
          buttons:['Отмена','Создать dur.lock'],defaultId:0,cancelId:0,noLink:true});
    if(answer.response!==1)return reply('cancelled','Создание отменено.');
    if(!await current())return reply('error','Проект или буфер изменился. Создание отменено.');
    const r=await createProjectLock(genesisBin,selected.root,current);
    // If writing already happened, a stale response is never presented as
    // an ordinary cancellation or used to delete/retry the output.
    if(!await current())return reply('unconfirmed','Проект изменился. Lock мог быть создан; проверь его отдельно.');
    return {...r,profile:'typed'};
  }catch{return reply('error','Не удалось создать dur.lock. Проверь проект.');}
  finally{testBusy=false;}
});
// Renderer supplies only a typed enum, independently entered digest and
// decimal budget. No path, execution mode, CLI options or auto-build.
handle('verifyProjectPinned',async (...args)=>{
  if(args.length!==3||args[0]!=='typed'||!validProjectPin(args[1],args[2]))throw Error('Некорректный pin или бюджет.');
  const failed=msg=>({...testError(msg),profile:'typed'});
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return failed('Компилятор уже работает.');
  if(dirty)return failed('Сначала сохрани изменённые файлы.');
  const selected=testSelection;
  if(!selected||selected.profile!=='typed')return failed('Выбери папку Typed DPM заново.');
  invalidateProjectInventory();
  const version=dirtyVersion,epoch=inventoryEpoch;
  testBusy=true;
  const current=async()=>{
    if(dirty||version!==dirtyVersion||epoch!==inventoryEpoch)return false;
    return await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  };
  try{
    if(!await current())return failed('Проект изменился.');
    const r=await verifyProjectPinned(genesisBin,selected.root,args[1],args[2],current);
    if(!await current())return failed('Проект или буфер изменился.');
    return {...r,profile:'typed'};
  }catch{return failed('Не удалось проверить сборку.');}
  finally{testBusy=false;}
});
const registry=require('./registry_core.cjs');
const {convertProject,verifyProjectMorph}=require('./project_morph_core.cjs');
const {dependencyAction,parseRows,intentAction,parseIntent,activationAction,resolutionAction,parseRequirements,graphResolutionAction,graphLockAction}=require('./dependency_core.cjs');
let smokeDependencyRegistries=null;
handle('projectDependencies',async(...args)=>{
  if(args.length!==5||args[0]!=='typed'||!['plan','audit'].includes(args[1])||!validProjectPin(args[2],args[3])||typeof args[4]!=='string'||args[4].length>4096)throw Error('Недопустимая проверка зависимостей.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Проверка не подтверждена.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  try{if(args[1]==='plan')parseRows(args[4]);else if(!/^[a-f0-9]{64}$/.test(args[4]))return fail();}catch{return fail();}
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{if(!await current())return fail();const picked=smokeDependencyRegistries!==null?(smokeDependencyRegistries.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Локальный реестр закреплённых пакетов',properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();const reg=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');return await dependencyAction(genesisBin,selected.root,reg,args[1],args[2],args[3],args[4],current);
  }catch{return fail();}finally{testBusy=false;}
});
handle('projectDependencyIntent',async(...args)=>{
  if(args.length!==8||args[0]!=='typed'||!['plan','stage'].includes(args[1])||!validProjectPin(args[2],args[3])||typeof args[4]!=='string'||!(/^[a-f0-9]{64}$/.test(args[4]))||typeof args[6]!=='string'||args[6].length>256||(args[1]==='stage'?(typeof args[7]!=='string'||!(/^[a-f0-9]{64}$/.test(args[7]))):args[7]!==''))throw Error('Недопустимое намерение зависимости.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Намерение не подтверждено.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  try{parseIntent(args[5],args[6]);}catch{return fail();}
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{
    if(!await current())return fail();const picked=smokeDependencyRegistries!==null?(smokeDependencyRegistries.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Локальный реестр для намерения зависимости',properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();const reg=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');
    return await intentAction(genesisBin,selected.root,reg,...args.slice(1),current);
  }catch{return fail();}finally{testBusy=false;}
});
let smokeActivationParents=null;
handle('projectDependencyActivation',async(...args)=>{
  if(args.length!==7||args[0]!=='typed'||!['review','activate'].includes(args[1])||!validProjectPin(args[2],args[3])||typeof args[4]!=='string'||!(/^[a-f0-9]{64}$/.test(args[4]))||typeof args[5]!=='string'||!(/^[a-f0-9]{64}$/.test(args[5]))||(args[1]==='activate'?!registry.validRestoreName(args[6]):args[6]!==''))throw Error('Недопустимый перенос зависимостей.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Перенос не подтверждён.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{
    if(!await current())return fail();const picked=smokeDependencyRegistries!==null?(smokeDependencyRegistries.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Локальный реестр для проверки кандидата',properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();const reg=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');
    let parent=null;
    if(args[1]==='activate'){
      const dest=smokeActivationParents!==null?(smokeActivationParents.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Родительская папка нового проекта '+args[6],properties:['openDirectory']});
      if(dest.canceled)return fail('cancelled');if(dest.filePaths?.length!==1||!await current())return fail();parent=await registry.identity(await fs.realpath(dest.filePaths[0]),'root');
    }
    return await activationAction(genesisBin,selected.root,reg,...args.slice(1,6),parent,args[6],current);
  }catch{return fail();}finally{testBusy=false;}
});
handle('projectDependencyResolve',async(...args)=>{
  if(args.length!==6||args[0]!=='typed'||!['catalog','resolve'].includes(args[1])||!validProjectPin(args[2],args[3])||typeof args[4]!=='string'||typeof args[5]!=='string'||args[5].length>4096||(args[1]==='resolve'?!(/^[a-f0-9]{64}$/.test(args[4])):args[4]!==''||args[5]!==''))throw Error('Недопустимое разрешение версий.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Разрешение не подтверждено.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  try{parseRequirements(args[5]);}catch{return fail();}
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{
    if(!await current())return fail();const picked=smokeDependencyRegistries!==null?(smokeDependencyRegistries.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Локальный реестр для разрешения версий',properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();const reg=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');
    return await resolutionAction(genesisBin,selected.root,reg,...args.slice(1),current);
  }catch{return fail();}finally{testBusy=false;}
});
let smokeDependencyGraphs=null;
handle('projectDependencyGraph',async(...args)=>{
  if(args.length!==6||args[0]!=='typed'||!validProjectPin(args[1],args[2])||typeof args[3]!=='string'||typeof args[4]!=='string'||!(/^[a-f0-9]{64}$/.test(args[3]))||!(/^[a-f0-9]{64}$/.test(args[4]))||typeof args[5]!=='string'||args[5].length>4096)throw Error('Недопустимый граф зависимостей.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Разрешение не подтверждено.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  try{parseRequirements(args[5]);}catch{return fail();}
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{
    if(!await current())return fail();const picked=smokeDependencyRegistries!==null?(smokeDependencyRegistries.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Локальный реестр для разрешения версий',properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();const reg=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');
    const graph=smokeDependencyGraphs!==null?(smokeDependencyGraphs.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Независимо закреплённый файл DURGRAPH',properties:['openFile']});
    if(graph.canceled)return fail('cancelled');if(graph.filePaths?.length!==1||!await current())return fail();const file=await fs.realpath(graph.filePaths[0]);
    return await graphResolutionAction(genesisBin,selected.root,reg,file,...args.slice(1),current);
  }catch{return fail();}finally{testBusy=false;}
});
handle('projectDependencyGraphLock',async(...args)=>{
  if(args.length!==8||args[0]!=='typed'||!['lock','verify'].includes(args[1])||!validProjectPin(args[2],args[3])||![args[4],args[5],args[7]].every(x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x))||typeof args[6]!=='string'||args[6].length>4096||(args[1]==='verify'&&args[6]!==''))throw Error('Недопустимый graph lock.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Разрешение не подтверждено.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  try{parseRequirements(args[6]);}catch{return fail();}
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{
    if(!await current())return fail();const picked=smokeDependencyRegistries!==null?(smokeDependencyRegistries.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Локальный реестр для разрешения версий',properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();const reg=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');
    const graph=smokeDependencyGraphs!==null?(smokeDependencyGraphs.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Независимо закреплённый файл DURGRAPH',properties:['openFile']});
    if(graph.canceled)return fail('cancelled');if(graph.filePaths?.length!==1||!await current())return fail();const file=await fs.realpath(graph.filePaths[0]);
    return await graphLockAction(genesisBin,selected.root,reg,file,...args.slice(1),current);
  }catch{return fail();}finally{testBusy=false;}
});
let smokeMorphParents=null,smokeMorphVerifySelections=null;
handle('verifyMorphProject',async(...args)=>{
  if(args.length!==3||args[0]!=='typed'||!['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(args[1])||!validProjectPin(args[2],'1'))throw Error('Недопустимая проверка проекта.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Совпадение не подтверждено.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{if(!await current())return fail();const picked=smokeMorphVerifySelections!==null?(smokeMorphVerifySelections.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Неизменённая папка экспорта',properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();
    const exported=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');return await verifyProjectMorph(genesisBin,selected.root,exported,args[1],args[2],current);
  }catch{return fail();}finally{testBusy=false;}
});
handle('exportMorphProject',async(...args)=>{
  if(args.length!==4||args[0]!=='typed'||!['c','rust','go','python','javascript','typescript','cpp','kotlin'].includes(args[1])||!validProjectPin(args[2],'1')||!registry.validRestoreName(args[3]))throw Error('Недопустимый экспорт проекта.');
  const fail=(status='error')=>({ok:false,status,report:null,profile:'typed',stderr:'Экспорт не подтверждён.'});
  const selected=testSelection;if(!selected||selected.profile!=='typed'||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return fail();
  invalidateProjectInventory();const epoch=inventoryEpoch,version=dirtyVersion;testBusy=true;
  const current=async()=>!dirty&&version===dirtyVersion&&epoch===inventoryEpoch&&await selectionStillCurrent(selected)&&!dirty&&version===dirtyVersion&&epoch===inventoryEpoch;
  try{if(!await current())return fail();
    const picked=smokeMorphParents!==null?(smokeMorphParents.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title:'Новая папка для экспорта '+args[3],properties:['openDirectory']});
    if(picked.canceled)return fail('cancelled');if(picked.filePaths?.length!==1||!await current())return fail();
    const parent=await registry.identity(await fs.realpath(picked.filePaths[0]),'root');
    return await convertProject(genesisBin,selected.root,parent,args[3],args[1],args[2],current);
  }catch{return fail();}finally{testBusy=false;}
});
let registryRoot=null,registryPackage=null,registryParent=null,registryEpoch=0,smokeRegistrySelections=null;
handle('invalidateRegistry',(...args)=>{
  if(args.length)throw Error('Недопустимый запрос.');
  registryRoot=registryPackage=registryParent=null;registryEpoch++;
});
for(const kind of ['root','package'])handle(kind==='root'?'pickRegistryRoot':'pickRegistryPackage',async(...args)=>{
  if(args.length)throw Error('Недопустимый запрос.');
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return {selected:false};
  const epoch=++registryEpoch;testPicking=true;
  if(kind==='root')registryRoot=registryPackage=registryParent=null;else registryPackage=null;
  try{
    const selected=smokeRegistrySelections!==null?(smokeRegistrySelections.shift()||{canceled:true}):
      await dialog.showOpenDialog(win,kind==='root'?{properties:['openDirectory']}:{properties:['openFile'],filters:[{name:'DUR package',extensions:['durpkg']}]});
    if(selected.canceled||epoch!==registryEpoch||selected.filePaths?.length!==1)return {selected:false};
    const record=await registry.identity(selected.filePaths[0],kind);
    if(epoch!==registryEpoch)return {selected:false};
    if(kind==='root')registryRoot=record;else registryPackage=record;
    return {selected:true,name:path.basename(record.file).slice(0,128)};
  }catch{return {selected:false};}finally{testPicking=false;}
});
handle('pickRegistryRestoreParent',async(...args)=>{
  if(args.length)throw Error('Недопустимый запрос.');
  if(!registryRoot||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return {selected:false};
  const epoch=++registryEpoch;registryParent=null;testPicking=true;
  try{
    const selected=smokeRegistrySelections!==null?(smokeRegistrySelections.shift()||{canceled:true}):
      await dialog.showOpenDialog(win,{properties:['openDirectory']});
    if(selected.canceled||epoch!==registryEpoch||selected.filePaths?.length!==1)return {selected:false};
    const record=await registry.identity(selected.filePaths[0],'root');
    if(epoch!==registryEpoch)return {selected:false};
    registryParent=record;return {selected:true,name:path.basename(record.file).slice(0,128)};
  }catch{return {selected:false};}finally{testPicking=false;}
});
handle('registryRestore',async(...args)=>{
  if(args.length!==3||!validProjectPin(args[0],args[1])||!registry.validRestoreName(args[2]))throw Error('Недопустимый запрос.');
  if(!registryRoot||!registryParent||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return {ok:false,report:null,status:'error'};
  const root=registryRoot,parent=registryParent,epoch=registryEpoch;
  testBusy=true;
  try{return await registry.runRegistry(genesisBin,'restore',root,null,args[0],args[1],()=>epoch===registryEpoch,{parent,name:args[2]});}
  finally{testBusy=false;}
});
handle('registryInventory',async(...args)=>{
  if(args.length!==1||!registry.validBudget(args[0]))throw Error('Недопустимый бюджет.');
  if(!registryRoot||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return {ok:false,report:null,status:'error'};
  const root=registryRoot,epoch=registryEpoch;
  testBusy=true;
  try{return await registry.registryInventory(genesisBin,root,args[0],()=>epoch===registryEpoch);}
  finally{testBusy=false;}
});
handle('registryAction',async(...args)=>{
  if(args.length!==3||!['publish','verify','run-verified'].includes(args[0])||!validProjectPin(args[1],args[2]))throw Error('Недопустимый запрос.');
  if(!registryRoot||(args[0]==='publish'&&!registryPackage)||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return {ok:false,report:null,status:'error'};
  const root=registryRoot,file=registryPackage,epoch=registryEpoch;
  testBusy=true;
  try{return await registry.runRegistry(genesisBin,args[0],root,file,args[1],args[2],()=>epoch===registryEpoch);}
  finally{testBusy=false;}
});
let packageSelection=null,packageEpoch=0,smokePackageSelections=null;
async function packageIdentity(file){
  if(typeof file!=='string'||!path.isAbsolute(file)||!file.endsWith('.durpkg'))throw Error('package');
  const st=await fs.lstat(file,{bigint:true});
  if(!st.isFile()||st.size>BigInt(PACKAGE_LIMIT)||await fs.realpath(file)!==file)throw Error('package');
  return {file,dev:st.dev,ino:st.ino,size:st.size,mtime:st.mtimeNs,ctime:st.ctimeNs};
}
handle('invalidatePackage',(...args)=>{
  if(args.length)throw Error('Недопустимый запрос.');
  packageSelection=null;packageEpoch++;
});
handle('pickPackage',async (...args)=>{
  if(args.length)throw Error('Недопустимый запрос.');
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)throw Error('Дождись завершения текущего действия.');
  packageSelection=null;const epoch=++packageEpoch;testPicking=true;
  try{
    const picked=smokePackageSelections!==null?(smokePackageSelections.shift()||{canceled:true}):
      await dialog.showOpenDialog(win,{properties:['openFile'],filters:[{name:'DUR package',extensions:['durpkg']}]});
    if(picked.canceled||epoch!==packageEpoch)return {selected:false};
    if(picked.filePaths?.length!==1)throw Error('package');
    const record=await packageIdentity(picked.filePaths[0]);if(epoch!==packageEpoch)return {selected:false};
    packageSelection={...record,token:randomUUID()};
    return {selected:true,name:path.basename(record.file).slice(0,128),token:packageSelection.token};
  }catch{throw Error('Не удалось выбрать обычный пакет .durpkg.');}
  finally{testPicking=false;}
});
handle('runPinnedPackage',async (...args)=>{
  if(args.length!==3||typeof args[0]!=='string'||!/^[a-f0-9-]{36}$/.test(args[0])||!validProjectPin(args[1],args[2]))throw Error('Недопустимый pin или бюджет.');
  const failed=()=>({ok:false,status:'error',report:null,stderr:'Запуск не подтверждён.',elapsed:0});
  const selected=packageSelection,epoch=packageEpoch,version=dirtyVersion;
  if(!selected||selected.token!==args[0]||dirty||testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)return failed();
  testBusy=true;
  const current=async()=>{
    if(packageSelection!==selected||epoch!==packageEpoch||dirty||version!==dirtyVersion)return false;
    try{const actual=await packageIdentity(selected.file);
      return packageSelection===selected&&epoch===packageEpoch&&!dirty&&version===dirtyVersion&&
        ['file','dev','ino','size','mtime','ctime'].every(k=>actual[k]===selected[k]);}catch{return false;}
  };
  try{if(!await current())return failed();const result=await runPinnedPackage(genesisBin,selected.file,args[1],args[2],current);
    return await current()?result:failed();}
  catch{return failed();}finally{testBusy=false;}
});
handle('invalidateInventory',(...args)=>{
  if(args.length!==0)throw Error('Недопустимый запрос состава.');
  invalidateProjectInventory();
});
// Receipt and ordinal only. The reported basename and digest are retained
// in main. Revalidate actual inventory before/after bounded source read.
handle('previewInventorySource',async (...args)=>{
  if(args.length!==2||typeof args[0]!=='string'||!/^[a-f0-9-]{36}$/.test(args[0])||
     !Number.isSafeInteger(args[1])||args[1]<0||args[1]>7)
    throw Error('Недопустимый запрос просмотра исходника.');
  const [receipt,index]=args,record=inventorySnapshot;
  const fail=stderr=>({ok:false,status:'error',file:null,sha256:null,text:'',stderr,elapsed:0,profile:'typed',receipt});
  if(!record||record.receipt!==receipt||!Array.isArray(record.report?.sources)||
     index>=record.report.sources.length)return fail('Снимок состава устарел.');
  if(testPicking||testBusy||busy||morphBusy||importBusy||inspectBusy||inspectSaveBusy)
    return fail('Компилятор или выбор папки уже работает.');
  const current=async()=>{
    if(inventorySnapshot!==record||dirty||record.version!==dirtyVersion||record.selected.profile!=='typed')return false;
    const same=await selectionStillCurrent(record.selected);
    return same&&inventorySnapshot===record&&!dirty&&record.version===dirtyVersion;
  };
  testBusy=true;
  try{
    if(!await current()){if(inventorySnapshot===record)invalidateProjectInventory();return fail('Снимок состава устарел.');}
    const r=await previewProjectSource(genesisBin,record.selected.root,record.report,index,current);
    if(!await current()){if(inventorySnapshot===record)invalidateProjectInventory();return fail('Снимок состава устарел.');}
    if(!r.ok){invalidateProjectInventory();return fail(r.stderr||'Не удалось проверить исходник.');}
    return {...r,profile:'typed',receipt};
  }catch{if(inventorySnapshot===record)invalidateProjectInventory();return fail('Не удалось проверить исходник.');}
  finally{testBusy=false;}
});
// Explicit pure typed VM recording, not an arbitrary command. Reuse
// compiler-inspection single-flight gate; stale reports never escape IPC.
let traceEpoch=0;
handle('invalidateTrace',(...args)=>{if(args.length)throw Error('Некорректный запрос Time Machine.');traceEpoch++;});
handle('traceTyped',async (...args)=>{
  if(args.length!==1||typeof args[0]!=='string')throw Error('Некорректный запрос Time Machine.');
  validateText(args[0]);
  const fail=stderr=>({ok:false,profile:'typed',report:null,stderr,elapsed:0});
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return fail('Компилятор уже работает.');
  const epoch=++traceEpoch;inspectBusy=true;
  try{
    const r=await recordTypedTimeline(genesisBin,args[0]);
    if(epoch!==traceEpoch)return fail('Снимок источника устарел.');
    return r;
  }catch{return fail('Не удалось записать VM.');}
  finally{inspectBusy=false;}
});
// Opt-in live diagnostics: typed check of only the bounded editor text,
// never a project path, build, execution, or user-supplied command.
let diagnosticEpoch=0;
handle('invalidateDiagnostics',(...args)=>{if(args.length)throw Error('Некорректный запрос диагностики.');diagnosticEpoch++;});
handle('diagnoseTyped',async (...args)=>{
  if(args.length!==1||typeof args[0]!=='string')throw Error('Некорректный запрос диагностики.');
  validateText(args[0]);
  const fail=message=>({profile:'typed',status:'unavailable',message,byte:null,functions:null,elapsed:0});
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return fail('Компилятор занят. Повтори проверку.');
  const epoch=++diagnosticEpoch;inspectBusy=true;
  try{
    const r=await diagnoseTyped(genesisBin,args[0]);
    if(epoch!==diagnosticEpoch)return fail('Снимок источника устарел.');
    return r;
  }catch{return fail('Не удалось проверить IR8.');}
  finally{inspectBusy=false;}
});
const trinity=require('./trinity_core.cjs');
let trinityEpoch=0,trinityVectors=null,trinityNode=null,smokeTrinitySelections=null;
handle('trinitySupported',(...args)=>{if(args.length)throw Error('Некорректный запрос Trinity.');return process.platform!=='win32';});
handle('invalidateTrinity',(...args)=>{if(args.length)throw Error('Некорректный запрос Trinity.');trinityEpoch++;});
handle('pickTrinity',async(...args)=>{
  if(args.length!==1||!['vectors','node'].includes(args[0]))throw Error('Некорректный выбор Trinity.');
  if(process.platform==='win32'||busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return {selected:false};
  const kind=args[0],epoch=++trinityEpoch;inspectBusy=true;
  try{
    const choice=smokeTrinitySelections!==null?(smokeTrinitySelections.shift()||{canceled:true}):await dialog.showOpenDialog(win,{properties:['openFile'],...(kind==='vectors'?{filters:[{name:'DURVECTORS',extensions:['txt']}]}:{})});
    if(choice.canceled)return {selected:false,canceled:true};
    if(choice.filePaths?.length!==1||epoch!==trinityEpoch)return {selected:false};
    const file=choice.filePaths[0];
    if(kind==='vectors'){const bytes=await readImportSnapshot(file,'txt',65536);trinity.validateVectors(bytes);if(epoch!==trinityEpoch)return {selected:false};trinityVectors=bytes;}
    else{const canonical=await fs.realpath(file),m=await fs.lstat(canonical);if(!m.isFile()||m.size<1||m.size>256*1024*1024||epoch!==trinityEpoch)return {selected:false};trinityNode=canonical;}
    return {selected:true,name:path.basename(file).slice(0,128)};
  }catch{return {selected:false};}finally{inspectBusy=false;}
});
handle('runTrinity',async(...args)=>{
  if(args.length!==2||typeof args[0]!=='string'||!trinity.isPin(args[1]))throw Error('Некорректный запрос Trinity.');
  const fail=message=>({ok:false,report:null,message});
  if(process.platform==='win32'||!trinityVectors||!trinityNode||busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return fail('Native Trinity недоступна или компилятор занят.');
  validateText(args[0]);const epoch=++trinityEpoch;inspectBusy=true;const current=()=>epoch===trinityEpoch;
  try{return await trinity.runTrinity(genesisBin,args[0],trinityVectors,trinityNode,args[1],current);}
  catch{return fail('Не удалось подтвердить отчёт Trinity.');}finally{inspectBusy=false;}
});
const phase80=require('./phase80_core.cjs');
let phase80Epoch=0,phase80Picks={},smoke80Selections=null;
handle('phase80NativeSupported',(...args)=>{if(args.length)throw Error('request');return process.platform==='linux'&&['x64','arm64'].includes(process.arch);});
handle('phase80Reset',(...args)=>{if(args.length)throw Error('request');phase80Epoch++;phase80Picks={};});
handle('phase80Pick',async(...args)=>{
 if(args.length!==1||!Object.hasOwn(phase80.kinds,args[0]))throw Error('request');
 if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return {selected:false};
 const k=args[0],ticket=++phase80Epoch;delete phase80Picks[k];inspectBusy=true;
 try{
  const c=smoke80Selections!==null?smoke80Selections.shift():await dialog.showOpenDialog(win,{properties:[phase80.kinds[k]==='directory'?'openDirectory':'openFile']});
  if(c?.canceled||c?.filePaths?.length!==1)return {selected:false};
  const record=await phase80.select(k,c.filePaths[0]);if(ticket!==phase80Epoch)return {selected:false};
  phase80Picks[k]=record;return {selected:true,name:path.basename(record.file).slice(0,128)};
 }catch{return {selected:false};}finally{inspectBusy=false;}
});
handle('phase80Act',async(...args)=>{
 if(args.length!==4||!['python','cpp-trinity','metadata','verify-metadata','registry-metadata','registry-verify-metadata'].includes(args[0])||args.slice(1).some(x=>typeof x!=='string'||x.length>64))throw Error('request');
 if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return {ok:false};
 const ticket=++phase80Epoch;inspectBusy=true;
 try{return await phase80.act(genesisBin,args[0],{...phase80Picks},...args.slice(1),()=>ticket===phase80Epoch);}
 finally{inspectBusy=false;}
});
let shieldEpoch=0;
handle('invalidateShield',(...args)=>{if(args.length)throw Error('Некорректный запрос Shield.');shieldEpoch++;});
handle('runShield',async (...args)=>{
  if(args.length!==4||!['check','run'].includes(args[0])||typeof args[1]!=='string'||!validShieldBudget(args[2])||!validShieldBudget(args[3]))throw Error('Некорректный запрос Shield.');
  validateText(args[1]);
  const fail=message=>({ok:false,status:'error',plan:null,run:null,message,elapsed:0});
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return fail('Компилятор занят.');
  const epoch=++shieldEpoch;inspectBusy=true;
  const current=()=>epoch===shieldEpoch;
  try{const r=await runTypedShield(genesisBin,...args,current);return current()?r:fail('Снимок устарел.');}
  catch{return fail('Не удалось получить результат Shield.');}finally{inspectBusy=false;}
});
handle('execute', async (...args) => {
  if (args.length!==2 && args.length!==3) throw Error('Недопустимые аргументы запуска.');
  const [mode,content]=args;
  const profile=args.length===2?'legacy':args[2];
  if (!['check','run'].includes(mode)||!['legacy','typed'].includes(profile))
    throw Error('Неизвестная команда или профиль.');
  validateText(content);
  if(busy || testBusy || importBusy || inspectBusy || inspectSaveBusy)throw Error('Компилятор уже запущен.');
  busy=true;
  try {
    if(profile==='typed') {
      if (!(await fs.stat(genesisBin).catch(()=>null))?.isFile())
        return {ok:false,profile:'typed',outcome:'error',stdout:'',stderr:'DUR Genesis не установлен в этой сборке Studio.',elapsed:0};
      return await executeTyped(genesisBin,mode,content);
    }
    return {...await execute(bin,mode,content),profile:'legacy'};
  } finally {busy=false;}
});
handle('morphPreview', async (target, content) => {
  if (morphBusy || testBusy || importBusy || inspectBusy || inspectSaveBusy) throw Error('Компилятор уже работает.');
  morphBusy = true;
  try {
    // Older Studio packages contain only the historical bytecode CLI.
    if (!(await fs.stat(genesisBin).catch(() => null))?.isFile())
      return {ok:false, stdout:'', stderr:'DUR Genesis не установлен в этой сборке Studio.', elapsed:0};
    return await morphPreview(genesisBin,target,content);
  } finally { morphBusy=false; }
});
const {importGoProject,importRustProject,importCProject,importPythonProject,importTypeScriptProject,importJavaScriptProject,importCppProject}=require('./project_import_core.cjs');let projectImportEpoch=0,smokeProjectImportSelections=null;
handle('invalidateProjectImport',(...args)=>{if(args.length)throw Error('Недопустимый запрос.');projectImportEpoch++;});
async function importForeignProject(language,args){
  if(args.length!==2||!validProjectPin(args[0],'1')||!registry.validRestoreName(args[1]))throw Error('Недопустимый импорт проекта.');
  const fail=(status='error')=>({ok:false,status,report:null,stderr:'Импорт проекта не подтверждён.',destination:null});
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return fail();
  const epoch=++projectImportEpoch,current=()=>epoch===projectImportEpoch;importBusy=true;
  try{const choose=async title=>{const picked=smokeProjectImportSelections!==null?(smokeProjectImportSelections.shift()||{canceled:true}):await dialog.showOpenDialog(win,{title,properties:['openDirectory']});if(picked.canceled||!current())return null;if(picked.filePaths?.length!==1)throw Error('folder');return registry.identity(await fs.realpath(picked.filePaths[0]),'root');};
    const source=await choose(language==='cpp'?'Исходная папка C++17 (cpp.import)':language==='javascript'?'Исходная папка JavaScript (javascript.import)':language==='typescript'?'Исходная папка TypeScript (typescript.import)':language==='python'?'Исходная папка Python (python.import)':language==='c'?'Исходная папка C11 (c.import)':language==='rust'?'Исходная папка Rust (rust.import)':'Исходная папка Go (go.import)');if(!source||!current())return fail('cancelled');
    const parent=await choose('Родительская папка нового проекта '+args[1]);if(!parent||!current())return fail('cancelled');
    return await (language==='cpp'?importCppProject:language==='javascript'?importJavaScriptProject:language==='typescript'?importTypeScriptProject:language==='python'?importPythonProject:language==='c'?importCProject:language==='rust'?importRustProject:importGoProject)(genesisBin,source,parent,args[1],args[0],current);
  }catch{return fail();}finally{importBusy=false;}
}
handle('importGoProject',(...args)=>importForeignProject('go',args));
handle('importRustProject',(...args)=>importForeignProject('rust',args));
handle('importCProject',(...args)=>importForeignProject('c',args));
handle('importPythonProject',(...args)=>importForeignProject('python',args));
handle('importTypeScriptProject',(...args)=>importForeignProject('typescript',args));
handle('importJavaScriptProject',(...args)=>importForeignProject('javascript',args));
handle('importCppProject',(...args)=>importForeignProject('cpp',args));
// No renderer-chosen path or args: the only inputs are two exact enums.
// Each file must be picked through a native dialog, and then is read as a
// bounded immutable snapshot. The user explicitly initiated this one import;
// canceling either dialog prevents the subprocess entirely.
handle('importTypedFiles',async (...args)=>{
  if(args.length!==2)throw Error('Недопустимые аргументы импорта.');
  const [mode,language]=args, choice=importChoice(mode,language);
  const started=Date.now();
  const result=(status,stderr='')=>({ok:false,status,mode,language,stdout:'',stderr,elapsed:Date.now()-started});
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)return result('error','Компилятор или выбор файла уже работает.');
  importBusy=true;
  try {
    if(!(await fs.stat(genesisBin).catch(()=>null))?.isFile())
      return result('error','DUR Genesis не установлен в этой сборке Studio.');
    async function choose(extension,name,limit,withName=false) {
      const extensions=Array.isArray(extension)?extension:[extension];
      const picked=smokeImportSelections!==null
        ? (smokeImportSelections.shift()||{canceled:true,filePaths:[]})
        : await dialog.showOpenDialog(win,{properties:['openFile'],filters:[{name,extensions}]});
      if(picked.canceled)return null;
      if(!Array.isArray(picked.filePaths)||picked.filePaths.length!==1)
        throw Error('Некорректный выбор файла.');
      const actual=path.extname(picked.filePaths[0]).slice(1).toLowerCase();
      if(!extensions.includes(actual))throw Error('Неподходящий файл импорта.');
      const bytes=await readImportSnapshot(picked.filePaths[0],actual,limit);
      return withName?{bytes,name:path.basename(picked.filePaths[0])}:bytes;
    }
    const selected=await choose(choice.extensions||choice.extension,language==='javascript'?'Аннотированный JavaScript (.js/.mjs)':language==='java'?'Примитивный Java (.java)':language==='typescript'?'Типизированный TypeScript (.ts/.mts)':language==='kotlin'?'Скалярный Kotlin (.kt)':language==='csharp'?'Скалярный C# (.cs)':language==='swift'?'Скалярный Swift (.swift)':language==='zig'?'Скалярный Zig (.zig)':language==='cpp'?'Скалярный C++17 (.cpp)':language==='wat'?'Скалярный WAT (.wat)':'Исходный файл '+language,choice.sourceLimit,language==='java');
    if(selected===null)return result('cancelled');
    if(language==='java')return await importTyped(genesisBin,mode,language,selected.bytes,null,selected.name);
    const source=selected;
    let ir=null;
    if(mode==='metadata'){
      ir=await choose('durir','Канонический IR8',IMPORT_IR_LIMIT);
      if(ir===null)return result('cancelled');
    }
    return await importTyped(genesisBin,mode,language,source,ir);
  }catch{return result('error','Не удалось прочитать или импортировать выбранный текстовый файл.');}
  finally{importBusy=false;}
});
function invalidateInspection(){
  inspectionEpoch++;
  inspectionExport=null;
}
handle('invalidateInspection',(...args)=>{
  if(args.length!==0)throw Error('Недопустимый запрос инспекции.');
  invalidateInspection();
});
handle('inspectTyped',async (...args)=>{
  if(args.length!==2||!['ir','arm64-macos','arm64-linux','x86_64-linux'].includes(args[0]))
    throw Error('Недопустимый вид инспекции.');
  const [mode,content]=args;
  validateText(content);
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)
    return {ok:false,mode,stdout:'',stderr:'Компилятор уже работает.',elapsed:0};
  invalidateInspection();
  const epoch=inspectionEpoch;
  inspectBusy=true;
  try{
    if(!(await fs.stat(genesisBin).catch(()=>null))?.isFile())
      return {ok:false,mode,stdout:'',stderr:'DUR Genesis не установлен в этой сборке Studio.',elapsed:0};
    const r=await inspectTyped(genesisBin,mode,content);
    if(epoch!==inspectionEpoch)return {ok:false,mode,stdout:'',stderr:'Снимок устарел.',elapsed:r.elapsed};
    if(r.ok){
      validateInspectionOutput(mode,r.stdout);
      const token=randomUUID();
      inspectionExport={token,mode,output:r.stdout};
      // Failure to map a span never downgrades valid compiler output or
      // fabricates an offset. Only source navigation becomes unavailable.
      let sourceSpans=[];
      if(mode==='ir')try{sourceSpans=inspectionSourceSpans(r.stdout,content);}catch{}
      return {...r,receipt:token,sourceSpans};
    }
    return r;
  }catch{return {ok:false,mode,stdout:'',stderr:'Не удалось получить IR8/LLVM.',elapsed:0};}
  finally{inspectBusy=false;}
});
handle('saveInspection',async (...args)=>{
  if(args.length!==1||typeof args[0]!=='string'||!/^[a-f0-9-]{36}$/.test(args[0]))
    throw Error('Недопустимый запрос сохранения.');
  const refuse=message=>({ok:false,status:'error',message});
  const selected=inspectionExport;
  if(!selected||selected.token!==args[0])return refuse('Снимок устарел. Получи IR заново.');
  if(busy||morphBusy||testBusy||testPicking||importBusy||inspectBusy||inspectSaveBusy)
    return refuse('Компилятор или выбор файла уже работает.');
  inspectSaveBusy=true;
  try{
    const extension=inspectionExtension(selected.mode);
    const picked=smokeSaveSelections!==null
      ? (smokeSaveSelections.shift()||{canceled:true})
      : await dialog.showSaveDialog(win,{defaultPath:'module'+extension,filters:[{name:'Промежуточный текст',extensions:[extension.slice(1)]}]});
    if(picked.canceled)return {ok:false,status:'cancelled',message:''};
    if(inspectionExport!==selected)return refuse('Снимок устарел.');
    if(typeof picked.filePath!=='string'||!path.isAbsolute(picked.filePath))return refuse('Некорректный выбор файла.');
    return await saveInspectionOutput(picked.filePath,selected.mode,selected.output,()=>inspectionExport===selected);
  }catch{return refuse('Не удалось сохранить новый файл IR8/LLVM.');}
  finally{inspectSaveBusy=false;}
});
async function writeSmokeResult(value) {
  const marker = process.env.DUR_STUDIO_SMOKE_RESULT;
  if (!marker) return;
  const root = await fs.realpath(os.tmpdir()), parent = await fs.realpath(path.dirname(marker));
  const rel = path.relative(root, parent), filename = path.basename(marker);
  if (!path.isAbsolute(marker) || rel === '..' || rel.startsWith('..' + path.sep) ||
      path.isAbsolute(rel) || !/^[a-zA-Z0-9._-]+$/.test(filename) || filename === '.' || filename === '..')
    throw Error('Smoke result must be inside system temp.');
  await fs.writeFile(path.join(parent, filename), value, { flag: 'wx' });
}
// Smoke only: construct known locked fixtures inside a new system temp
// directory. No renderer-supplied path, on-disk fixture override, or user
// project writes. These exact canonical IR bytes are deliberately pinned.
async function smokeDpm() {
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-dpm-smoke-'));
  const sha=text=>createHash('sha256').update(text,'utf8').digest('hex');
  const passSource='int main() { return 42; }\nint test_alpha() { return 0; }\nint test_beta() { return 0; }\n';
  const passIr='DURIR 1 i64-checked\nfn main 20 22\nconst 42\nend\nfn test_alpha 52 53\nconst 0\nend\nfn test_beta 82 83\nconst 0\nend\n';
  const failSource='int main() { return 42; }\nint test_alpha() { return 0; }\nint test_failure() { return 7; }\nint test_trap() { return 1/0; }\n';
  const failIr='DURIR 5 i64-checked\nfn main 20 22\nconst 42\nend\nfn test_alpha 52 53\nconst 0\nend\nfn test_failure 85 86\nconst 7\nend\nfn test_trap 115 118\nconst 1\nconst 0\ndiv\nend\n';
  const typedPassSource="bool gate(bool b) { return !b; }\nint main() { return 42; }\nint test_alpha() { if (gate(false)) { return 0; } else { return 7; } }\nint test_beta() { return 0; }\n";
  const typedPassIr="DURIR 8 i64-bool-checked\nfn gate 27 29 bool b:bool\narg 0\nnot\nret\nend\nfn main 53 55 i64\nconst 42\nret\nend\nfn test_alpha 82 124 i64\nbool false\ncall 0\nbrfalse 5\nconst 0\nret\nconst 7\nret\nend\nfn test_beta 155 156 i64\nconst 0\nret\nend\n";
  const typedFailSource="bool gate(bool b) { return !b; }\nint main() { return 42; }\nint test_alpha() { if (gate(false)) { return 0; } else { return 7; } }\nint test_failure() { return 7; }\nint test_trap() { return 1/0; }\n";
  const typedFailIr="DURIR 8 i64-bool-checked\nfn gate 27 29 bool b:bool\narg 0\nnot\nret\nend\nfn main 53 55 i64\nconst 42\nret\nend\nfn test_alpha 82 124 i64\nbool false\ncall 0\nbrfalse 5\nconst 0\nret\nconst 7\nret\nend\nfn test_failure 158 159 i64\nconst 7\nret\nend\nfn test_trap 188 191 i64\nconst 1\nconst 0\ndiv\nret\nend\n";
  const original=[];
  async function makeFixture(name,source,ir,typed=false) {
    const folder=path.join(temp,name);
    await fs.mkdir(folder,{mode:0o700});
    const manifest=(typed?'DURPROJECT 2':'DURPROJECT 1')+'\nname '+name+'\nversion 0.1.0\n'+(typed?'profile typed\n':'')+'entry main.dur\n';
    const lock=(typed?'DURLOCK 2\nprofile typed\n':'DURLOCK 1\n')+'manifest '+sha(manifest)+'\nsource '+sha(source)+'\nir '+sha(ir)+'\n';
    for (const [file,text] of [['dur.project',manifest],['main.dur',source],['dur.lock',lock]]) {
      const target=path.join(folder,file);
      await fs.writeFile(target,text,{flag:'wx',mode:0o600});
      original.push([target,text]);
    }
    return folder;
  }
  try {
    const pass=await makeFixture('smoke-pass',passSource,passIr);
    const fail=await makeFixture('smoke-fail',failSource,failIr);
    const typedPass=await makeFixture('smoke-typed-pass',typedPassSource,typedPassIr,true);
    const typedFail=await makeFixture('smoke-typed-fail',typedFailSource,typedFailIr,true);
    smokeSelections=[
      {canceled:false,filePaths:[pass]},
      {canceled:false,filePaths:[fail]},
      {canceled:true,filePaths:[]},
      {canceled:false,filePaths:[typedPass]},
      {canceled:false,filePaths:[typedFail]},
      {canceled:false,filePaths:[pass]},
      {canceled:false,filePaths:[typedPass]},
      {canceled:true,filePaths:[]}
    ];
    await win.webContents.executeJavaScript(`(async()=>{
      const editor=document.querySelector('#source');
      editor.value=${JSON.stringify(SAMPLE)};
      editor.dispatchEvent(new Event('input',{bubbles:true}));
      await window.studio.dirty(false);
      const toggle=document.querySelector('#dpmToggle'), panel=document.querySelector('#dpmPanel');
      const pick=document.querySelector('#dpmPick'), run=document.querySelector('#dpmRun');
      const selected=document.querySelector('#dpmSelected'), status=document.querySelector('#dpmStatus');
      const results=document.querySelector('#dpmResults'),profile=document.querySelector('#dpmProfile');
      if(!toggle||!panel||!pick||!run||!selected||!status||!results||!profile||profile.value!=='legacy')throw Error('DPM panel unavailable');
      const wait=async(test,label)=>{
        for(let i=0;i<200;i++){
          if(test())return;
          await new Promise(resolve=>setTimeout(resolve,100));
        }
        throw Error(label+': '+status.textContent+' '+results.textContent);
      };
      const rows=()=>Array.from(results.querySelectorAll('.dpm-test'));
      toggle.click();
      if(panel.hidden||!run.disabled)throw Error('DPM panel did not begin with no selection');
      pick.click();
      await wait(()=>!pick.disabled&&!run.disabled&&selected.textContent==='smoke-pass','DPM picker pass');
      if(rows().length!==0)throw Error('DPM picker ran tests unintentionally');
      run.click();
      await wait(()=>!run.disabled&&rows().length===2&&status.className==='ok','DPM passing test suite');
      if(!status.textContent.includes('2/2')||!rows().every(row=>row.querySelector('.dpm-test-status').className.includes('ok')))
        throw Error('DPM passing result mismatch');
      pick.click();
      await wait(()=>!pick.disabled&&!run.disabled&&selected.textContent==='smoke-fail','DPM picker fail');
      if(rows().length!==0)throw Error('DPM new selection retained prior results');
      run.click();
      await wait(()=>!run.disabled&&rows().length===3&&status.className==='error','DPM failing test suite');
      if(!status.textContent.includes('1/3')||!results.textContent.includes('test_failure')||
         !results.textContent.includes('test_trap')||!results.textContent.includes('division_by_zero'))
        throw Error('DPM failing result mismatch');
      pick.click();
      await wait(()=>!pick.disabled&&run.disabled&&selected.textContent==='Проект не выбран','DPM cancel selection');
      if(rows().length!==0)throw Error('DPM cancelled selection retained results');
      const choose=value=>{profile.value=value;profile.dispatchEvent(new Event('change',{bubbles:true}));};
      choose('typed');
      pick.click();
      await wait(()=>!pick.disabled&&!run.disabled&&selected.textContent==='smoke-typed-pass','typed DPM picker pass');
      if(rows().length!==0)throw Error('typed picker ran tests unintentionally');
      run.click();
      await wait(()=>!run.disabled&&rows().length===2&&status.className==='ok','typed DPM passing suite');
      if(!status.textContent.includes('2/2'))throw Error('typed DPM pass mismatch');
      pick.click();
      await wait(()=>!pick.disabled&&!run.disabled&&selected.textContent==='smoke-typed-fail','typed DPM picker fail');
      run.click();
      await wait(()=>!run.disabled&&rows().length===3&&status.className==='error','typed DPM failing suite');
      if(!status.textContent.includes('1/3')||!results.textContent.includes('division_by_zero'))throw Error('typed DPM failure mismatch');
      // Cross-profile run attempts must refuse without displaying a report.
      pick.click();
      await wait(()=>!pick.disabled&&!run.disabled&&selected.textContent==='smoke-pass','legacy fixture in typed mode');
      run.click();
      await wait(()=>!pick.disabled&&status.className==='error','typed profile rejects legacy manifest');
      if(rows().length!==0)throw Error('typed silently fell back to legacy');
      choose('legacy');
      if(!run.disabled||rows().length!==0)throw Error('profile switch retained selection/results');
      pick.click();
      await wait(()=>!pick.disabled&&!run.disabled&&selected.textContent==='smoke-typed-pass','typed fixture in legacy mode');
      run.click();
      await wait(()=>!pick.disabled&&status.className==='error','legacy rejects typed manifest');
      if(rows().length!==0)throw Error('legacy silently fell back to typed');
      pick.click();
      await wait(()=>!pick.disabled&&run.disabled&&selected.textContent==='Проект не выбран','cross-profile cancel');
      toggle.click();
      if(!panel.hidden)throw Error('DPM panel did not close');
    })()`);
    if (smokeSelections.length!==0) throw Error('DPM smoke picker sequence incomplete');
    for(const [file,text] of original)
      if(await fs.readFile(file,'utf8')!==text)throw Error('DPM smoke modified a project input');
    for(const folder of [pass,fail,typedPass,typedFail])
      if((await fs.readdir(folder)).sort().join(',')!=='dur.lock,dur.project,main.dur')
        throw Error('DPM smoke unexpectedly created project files');
  } finally {
    smokeSelections=null;
    testSelection=null;
    await fs.rm(temp,{recursive:true,force:true});
  }
}
// Trusted smoke fixture queue is populated only in this test launch; real
// import never accepts a renderer path or synthetic file selector. Target
// export comes from the actual bundled compiler; the matching IR is pinned.
async function smokeTypedImport() {
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-import-smoke-'));
  const original=[];
  const source='bool flip(bool b){return !b;} int main(){if(flip(false)){return 42;}else{return 0;}}\n';
  const ir='DURIR 8 i64-bool-checked\nfn flip 25 27 bool b:bool\narg 0\nnot\nret\nend\nfn main 44 81 i64\nbool false\ncall 0\nbrfalse 5\nconst 42\nret\nconst 0\nret\nend\n';
  const inputs=[
    ['c','c','int main(void){return 42;}\n'],
    ['rust','rs','fn main()->i64 { 42i64 }\n'],
    ['python','py','def main() -> int:\n    return 42\n'],
    ['go','go','package main\nfunc main() int64 { return 42; }\n'],
  ];
  async function put(name,text){
    const target=path.join(temp,name);
    await fs.writeFile(target,text,{flag:'wx',mode:0o600});
    original.push([target,text]);return target;
  }
  const picked=filename=>({canceled:false,filePaths:[filename]});
  const cancelled={canceled:true,filePaths:[]};
  try{
    const sidecar=await put('exact.durir',ir),queue=[],metadata=[];
    for(const [language,extension,text] of inputs)queue.push(picked(await put('native.'+extension,text)));
    for(const [language,extension] of inputs){
      const exported=await morphPreview(genesisBin,'typed:'+language,source);
      if(!exported.ok)throw Error('Typed export fixture failed');
      const target=await put('exact.'+extension,exported.stdout);
      metadata.push([target,exported.stdout]);queue.push(picked(target),picked(sidecar));
    }
    const altered=await put('altered.c',metadata[0][1]+'\n');
    queue.push(picked(altered),picked(sidecar),picked(metadata[0][0]),cancelled,cancelled);
    smokeImportSelections=queue;
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const toggle=document.querySelector('#importToggle'),panel=document.querySelector('#importPanel');
      const mode=document.querySelector('#importMode'),lang=document.querySelector('#importLanguage'),start=document.querySelector('#importStart');
      const status=document.querySelector('#importStatus'),code=document.querySelector('#importCode'),editor=document.querySelector('#source');
      const snapshot=editor.value,tabs=document.querySelector('#tabs').textContent,values=[];
      if(!toggle||!panel||!mode||!lang||!start||!status||!code)throw Error('Import panel missing');
      const choose=(control,value)=>{control.value=value;control.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){
        start.click();
        for(let i=0;i<200&&start.disabled;i++)await new Promise(resolve=>setTimeout(resolve,100));
        if(start.disabled||status.className!==expected)throw Error('Import result mismatch: '+status.textContent);
        if(expected==='ok'){
          if(!code.textContent.includes('main')||!code.textContent.includes('42'))throw Error('Recovered source missing');
          values.push(code.textContent);
        }else if(code.textContent)throw Error('Import refusal/cancel retained source');
        if(editor.value!==snapshot||document.querySelector('#tabs').textContent!==tabs)
          throw Error('Import modified editor or tabs');
      }
      toggle.click();if(panel.hidden)throw Error('Import did not open');
      choose(mode,'source');
      for(const value of ['c','rust','python','go']){choose(lang,value);await run('ok');}
      choose(mode,'metadata');
      for(const value of ['c','rust','python','go']){choose(lang,value);await run('ok');}
      choose(lang,'c');await run('error');
      if(!status.textContent.includes('не совпадает'))throw Error('Metadata mismatch not reported');
      await run('');if(!status.textContent.includes('отменён'))throw Error('Metadata cancel not reported');
      await run('');if(!status.textContent.includes('отменён'))throw Error('Source cancel not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Import close did not clear output');
      return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==8||smokeImportSelections.length!==0)
      throw Error('Import smoke picker sequence incomplete');
    // Independently validate the read-only rendered output, not an automatic
    // feature: normal import never invokes a run or check command on input.
    for(const text of recovered){
      const run=await executeTyped(genesisBin,'run',text);
      if(!run.ok||run.value?.int!=='42')throw Error('Recovered DUR smoke VM mismatch');
    }
    for(const [file,text] of original)
      if(await fs.readFile(file,'utf8')!==text)throw Error('Import modified input');
    if((await fs.readdir(temp)).length!==original.length)throw Error('Import added files');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real source-only JS import through native picker, never execute selected JS.
async function smokeAnnotatedJsImport(){
  const temp=await pickerFixtureDir('dur-js-import-smoke-');
  const source='/** @param {bigint} a @returns {bigint} */\nfunction bits(a){ return a ^ 1n; }\n/** @returns {bigint} */\nfunction main(){ return bits(43n); }\n';
  const original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx'});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:javascript','int main(){return 42;}');
    if(!generated.ok)throw Error('JS generated fixture failed');
    smokeImportSelections=[await put('annotated.js',source),await put('annotated.mjs',source),await put('generated.mjs',generated.stdout),await put('wrong.txt',source),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importJsOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Annotated JS result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('main')||!code.textContent.includes('43'))throw Error('Recovered JS source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('JS failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('JS import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'javascript');
      if(option.disabled||start.disabled||!by('importHint').textContent.includes('JSDoc'))throw Error('Annotated JS source profile unavailable');
      await run('ok');await run('ok');
      choose(mode,'metadata');
      if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('JS metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'javascript');
      await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('JS picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('JS import panel not cleared');
      return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==2||smokeImportSelections.length)throw Error('Annotated JS picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered annotated JS VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Annotated JS import modified source');
    if((await fs.readdir(temp)).length!==original.length)throw Error('Annotated JS import added files');
    console.log('Annotated JS import .js/.mjs: read-only actual source recovery VM42; metadata/generated/extension refusal, cancel');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted Java source-only native picker, never execute selected Java.
async function smokeScalarJavaImport(){
  const temp=await pickerFixtureDir('dur-java-import-smoke-');
  const source='public final class JavaScalar { public static long bits(long a){ return a ^ 1L; } public static long main(){ return bits(43L); } }\n';
  const original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx'});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:java','int main(){return 42;}');
    if(!generated.ok)throw Error('Java generated fixture failed');
    smokeImportSelections=[await put('JavaScalar.java',source),await put('DurProgram.java',generated.stdout),await put('WrongName.java',source),await put('wrong.txt',source),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importJavaOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar Java result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('main')||!code.textContent.includes('43'))throw Error('Recovered Java source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('Java failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Java import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'java');
      if(option.disabled||start.disabled||!by('importHint').textContent.includes('long/boolean'))throw Error('Scalar Java source profile unavailable');
      await run('ok');
      choose(mode,'metadata');
      if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('Java metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'java');
      await run('error');await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('Java picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Java import panel not cleared');
      return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==1||smokeImportSelections.length)throw Error('Scalar Java picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered scalar Java VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Scalar Java import modified source');
    if((await fs.readdir(temp)).length!==original.length)throw Error('Scalar Java import added files');
    console.log('Scalar Java .java import: read-only actual source recovery VM42; metadata/generated/extension refusal, cancel');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted TypeScript source-only import via native picker; no execution.
async function smokeGoProjectImport(){
  const temp=await pickerFixtureDir('dur-go-project-import-smoke-'),src=path.join(temp,'source'),out=path.join(temp,'output');
  try{await fs.mkdir(src);await fs.mkdir(out);const hash=b=>createHash('sha256').update(b).digest('hex');
    const main='package durproject\nfunc main() int64 { return value() }\n',lib='package durproject\nfunc value() int64 { return 42 }\n',manifest='GOSOURCEPROJECT 1\nname demo\nversion 0.1.0\npackage durproject\nentry main.go '+hash(main)+'\nmodule lib.go '+hash(lib)+'\n',pin=hash(manifest);
    for(const [f,b] of [['go.import',manifest],['main.go',main],['lib.go',lib]])await fs.writeFile(path.join(src,f),b);
    smokeProjectImportSelections=[{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),control=by('goProjectImportControls'),pin=by('goProjectImportPin'),name=by('goProjectImportName'),start=by('goProjectImportStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent;const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();control.open=true;if(!start.disabled||code.textContent)throw Error('Project import offered before pin');
      change(pin,'0'.repeat(64));change(name,'wrong');start.click();await wait(()=>!start.disabled&&status.className==='error','Go project wrong pin');if(code.textContent)throw Error('Rejected project retained report');
      change(pin,${JSON.stringify(pin)});change(name,'recovered');start.click();await wait(()=>!start.disabled&&status.className==='ok','Go project imported');
      if(!code.textContent.includes('DURPROJECT 3')||!code.textContent.includes('main.go → main.dur')||!code.textContent.includes('lib.go → lib.dur')||!code.textContent.includes('Без выполнения'))throw Error('Go source project receipt missing');
      if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Project import edited or opened editor');
      start.click();await wait(()=>!start.disabled&&status.className==='error','Go project no clobber');if(code.textContent)throw Error('No-clobber stale receipt');
      change(name,'cancel');start.click();await wait(()=>!start.disabled&&status.textContent.includes('отменён'),'Go project cancelled destination');
      toggle.click();
    })()`);
    if(smokeProjectImportSelections.length||(await fs.readdir(out)).join(',')!=='recovered')throw Error('Project import chooser or output mismatch');
    const imported=path.join(out,'recovered');if((await fs.readdir(imported)).sort().join(',')!=='dur.lock,dur.project,lib.dur,main.dur,project.durir')throw Error('Imported membership');
    const {execFileSync}=require('node:child_process'),result=JSON.parse(execFileSync(genesisBin,['typed','project','run',imported],{encoding:'utf8',timeout:10000,windowsHide:true}));if(result.value?.int!=='42')throw Error('Imported project VM mismatch');
    for(const [file,text] of [['go.import',manifest],['main.go',main],['lib.go',lib]])if(await fs.readFile(path.join(src,file),'utf8')!==text)throw Error('Source project modified');
    console.log('Go source project import: exact independent manifest and two units, locked DURPROJECT3, explicit test-only VM42, wrong pin/no-clobber/cancel, no editor changes or implicit execution');
  }finally{smokeProjectImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeRustProjectImport(){
  const temp=await pickerFixtureDir('dur-rust-project-import-smoke-'),src=path.join(temp,'source'),out=path.join(temp,'output');
  try{await fs.mkdir(src);await fs.mkdir(out);const hash=b=>createHash('sha256').update(b).digest('hex');
    const main='include!("unit.rs");\npub fn main() -> i64 { return value(); }\n',lib='pub fn value() -> i64 { return 42i64; }\n',manifest='RUSTSOURCEPROJECT 1\nname demo\nversion 0.1.0\ncrate durproject\nentry lib.rs '+hash(main)+'\nmodule unit.rs '+hash(lib)+'\n',pin=hash(manifest);
    for(const [f,b] of [['rust.import',manifest],['lib.rs',main],['unit.rs',lib]])await fs.writeFile(path.join(src,f),b);
    smokeProjectImportSelections=[{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),control=by('goProjectImportControls'),pin=by('goProjectImportPin'),name=by('goProjectImportName'),start=by('goProjectImportStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent;const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();control.open=true;by('morphProjectLanguage').value='rust';by('morphProjectLanguage').dispatchEvent(new Event('change',{bubbles:true}));if(!start.disabled||code.textContent)throw Error('Project import offered before pin');
      change(pin,'0'.repeat(64));change(name,'wrong');start.click();await wait(()=>!start.disabled&&status.className==='error','Rust project wrong pin');if(code.textContent)throw Error('Rejected project retained report');
      change(pin,${JSON.stringify(pin)});change(name,'recovered');start.click();await wait(()=>!start.disabled&&status.className==='ok','Rust project imported');
      if(!code.textContent.includes('DURPROJECT 3')||!code.textContent.includes('lib.rs → lib.dur')||!code.textContent.includes('unit.rs → unit.dur')||!code.textContent.includes('Без выполнения'))throw Error('Rust source project receipt missing');
      if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Project import edited or opened editor');
      start.click();await wait(()=>!start.disabled&&status.className==='error','Rust project no clobber');if(code.textContent)throw Error('No-clobber stale receipt');
      change(name,'cancel');start.click();await wait(()=>!start.disabled&&status.textContent.includes('отменён'),'Rust project cancelled destination');
      toggle.click();
    })()`);
    if(smokeProjectImportSelections.length||(await fs.readdir(out)).join(',')!=='recovered')throw Error('Project import chooser or output mismatch');
    const imported=path.join(out,'recovered');if((await fs.readdir(imported)).sort().join(',')!=='dur.lock,dur.project,lib.dur,project.durir,unit.dur')throw Error('Imported membership');
    const {execFileSync}=require('node:child_process'),result=JSON.parse(execFileSync(genesisBin,['typed','project','run',imported],{encoding:'utf8',timeout:10000,windowsHide:true}));if(result.value?.int!=='42')throw Error('Imported project VM mismatch');
    for(const [file,text] of [['rust.import',manifest],['lib.rs',main],['unit.rs',lib]])if(await fs.readFile(path.join(src,file),'utf8')!==text)throw Error('Source project modified');
    console.log('Rust source project import: exact independent manifest and two units, locked DURPROJECT3, explicit test-only VM42, wrong pin/no-clobber/cancel, no editor changes or implicit execution');
  }finally{smokeProjectImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeCProjectImport(){
  const temp=await pickerFixtureDir('dur-c-project-import-smoke-'),src=path.join(temp,'source'),out=path.join(temp,'output');
  try{await fs.mkdir(src);await fs.mkdir(out);const hash=b=>createHash('sha256').update(b).digest('hex');
    const header='#include <stdbool.h>\n#include <stdint.h>\nint64_t dp_entry(void);\nint64_t dp_value(void);\n',main='#include "durproject.h"\nint64_t dp_entry(void) { return dp_value(); }\n',lib='#include "durproject.h"\nint64_t dp_value(void) { return INT64_C(42); }\n',manifest='CSOURCEPROJECT 1\nname demo\nversion 0.1.0\nlibrary durproject\nheader durproject.h '+hash(header)+'\nentry lib.c '+hash(main)+'\nmodule unit.c '+hash(lib)+'\n',pin=hash(manifest);
    for(const [f,b] of [['c.import',manifest],['durproject.h',header],['lib.c',main],['unit.c',lib]])await fs.writeFile(path.join(src,f),b);
    smokeProjectImportSelections=[{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),control=by('goProjectImportControls'),pin=by('goProjectImportPin'),name=by('goProjectImportName'),start=by('goProjectImportStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent;const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();control.open=true;by('morphProjectLanguage').value='c';by('morphProjectLanguage').dispatchEvent(new Event('change',{bubbles:true}));if(!start.disabled||code.textContent)throw Error('Project import offered before pin');
      change(pin,'0'.repeat(64));change(name,'wrong');start.click();await wait(()=>!start.disabled&&status.className==='error','C11 project wrong pin');if(code.textContent)throw Error('Rejected project retained report');
      change(pin,${JSON.stringify(pin)});change(name,'recovered');start.click();await wait(()=>!start.disabled&&status.className==='ok','C11 project imported');
      if(!code.textContent.includes('DURPROJECT 3')||!code.textContent.includes('lib.c → lib.dur')||!code.textContent.includes('unit.c → unit.dur')||!code.textContent.includes('durproject.h SHA-256')||!code.textContent.includes('Без выполнения'))throw Error('C11 source project receipt missing');
      if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Project import edited or opened editor');
      start.click();await wait(()=>!start.disabled&&status.className==='error','C11 project no clobber');if(code.textContent)throw Error('No-clobber stale receipt');
      change(name,'cancel');start.click();await wait(()=>!start.disabled&&status.textContent.includes('отменён'),'C11 project cancelled destination');
      toggle.click();
    })()`);
    if(smokeProjectImportSelections.length||(await fs.readdir(out)).join(',')!=='recovered')throw Error('Project import chooser or output mismatch');
    const imported=path.join(out,'recovered');if((await fs.readdir(imported)).sort().join(',')!=='dur.lock,dur.project,lib.dur,project.durir,unit.dur')throw Error('Imported membership');
    const {execFileSync}=require('node:child_process'),result=JSON.parse(execFileSync(genesisBin,['typed','project','run',imported],{encoding:'utf8',timeout:10000,windowsHide:true}));if(result.value?.int!=='42')throw Error('Imported project VM mismatch');
    for(const [file,text] of [['c.import',manifest],['durproject.h',header],['lib.c',main],['unit.c',lib]])if(await fs.readFile(path.join(src,file),'utf8')!==text)throw Error('Source project modified');
    console.log('C11 source project import: exact independent manifest and two units, locked DURPROJECT3, explicit test-only VM42, wrong pin/no-clobber/cancel, no editor changes or implicit execution');
  }finally{smokeProjectImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeCppProjectImport(){
  const temp=await pickerFixtureDir('dur-cpp-project-import-smoke-'),src=path.join(temp,'source'),out=path.join(temp,'output');
  try{await fs.mkdir(src);await fs.mkdir(out);const hash=b=>createHash('sha256').update(b).digest('hex');
    const header='#ifndef DURPROJECT_HPP\n#define DURPROJECT_HPP\n#include <cstdint>\nnamespace dur_source {\nstd::int64_t answer();\nstd::int64_t main();\n}\n#endif\n',main='#include "durproject.hpp"\nnamespace dur_source {\nstd::int64_t main() { return answer(); }\n}\n',lib='#include "durproject.hpp"\nnamespace dur_source {\nstd::int64_t answer() { return std::int64_t{42}; }\n}\n',manifest='CPPSOURCEPROJECT 1\nname demo\nversion 0.1.0\nnamespace dur_source\nheader durproject.hpp '+hash(header)+'\nentry lib.cpp '+hash(main)+'\nmodule unit.cpp '+hash(lib)+'\n',pin=hash(manifest);
    for(const [f,b] of [['cpp.import',manifest],['durproject.hpp',header],['lib.cpp',main],['unit.cpp',lib]])await fs.writeFile(path.join(src,f),b);
    smokeProjectImportSelections=[{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),control=by('goProjectImportControls'),pin=by('goProjectImportPin'),name=by('goProjectImportName'),start=by('goProjectImportStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent;const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();control.open=true;by('morphProjectLanguage').value='cpp';by('morphProjectLanguage').dispatchEvent(new Event('change',{bubbles:true}));if(!start.disabled||code.textContent)throw Error('Project import offered before pin');
      change(pin,'0'.repeat(64));change(name,'wrong');start.click();await wait(()=>!start.disabled&&status.className==='error','C++17 project wrong pin');if(code.textContent)throw Error('Rejected project retained report');
      change(pin,${JSON.stringify(pin)});change(name,'recovered');start.click();await wait(()=>!start.disabled&&status.className==='ok','C++17 project imported');
      if(!code.textContent.includes('DURPROJECT 3')||!code.textContent.includes('lib.cpp → lib.dur')||!code.textContent.includes('unit.cpp → unit.dur')||!code.textContent.includes('durproject.hpp SHA-256')||!code.textContent.includes('Без выполнения'))throw Error('C++17 source project receipt missing');
      if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Project import edited or opened editor');
      start.click();await wait(()=>!start.disabled&&status.className==='error','C++17 project no clobber');if(code.textContent)throw Error('No-clobber stale receipt');
      change(name,'cancel');start.click();await wait(()=>!start.disabled&&status.textContent.includes('отменён'),'C++17 project cancelled destination');
      toggle.click();
    })()`);
    if(smokeProjectImportSelections.length||(await fs.readdir(out)).join(',')!=='recovered')throw Error('Project import chooser or output mismatch');
    const imported=path.join(out,'recovered');if((await fs.readdir(imported)).sort().join(',')!=='dur.lock,dur.project,lib.dur,project.durir,unit.dur')throw Error('Imported membership');
    const {execFileSync}=require('node:child_process'),result=JSON.parse(execFileSync(genesisBin,['typed','project','run',imported],{encoding:'utf8',timeout:10000,windowsHide:true}));if(result.value?.int!=='42')throw Error('Imported project VM mismatch');
    for(const [file,text] of [['cpp.import',manifest],['durproject.hpp',header],['lib.cpp',main],['unit.cpp',lib]])if(await fs.readFile(path.join(src,file),'utf8')!==text)throw Error('Source project modified');
    console.log('C++17 source project import: exact independent manifest and two units, locked DURPROJECT3, explicit test-only VM42, wrong pin/no-clobber/cancel, no editor changes or implicit execution');
  }finally{smokeProjectImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokePythonProjectImport(){
  const temp=await pickerFixtureDir('dur-python-project-import-smoke-'),src=path.join(temp,'source'),out=path.join(temp,'output');
  try{await fs.mkdir(src);await fs.mkdir(out);const hash=b=>createHash('sha256').update(b).digest('hex');
    const main='from durunitmath import answer\n\ndef main() -> int:\n    return answer()\n',lib='def answer() -> int:\n    return 40 + 2\n',manifest='PYTHONSOURCEPROJECT 1\nname demo\nversion 0.1.0\nmodules independent\nentry durmain.py '+hash(main)+'\nmodule durunitmath.py '+hash(lib)+'\n',pin=hash(manifest);
    for(const [f,b] of [['python.import',manifest],['durmain.py',main],['durunitmath.py',lib]])await fs.writeFile(path.join(src,f),b);
    smokeProjectImportSelections=[{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),control=by('goProjectImportControls'),pin=by('goProjectImportPin'),name=by('goProjectImportName'),start=by('goProjectImportStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent;const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();control.open=true;by('morphProjectLanguage').value='python';by('morphProjectLanguage').dispatchEvent(new Event('change',{bubbles:true}));if(!start.disabled||code.textContent)throw Error('Project import offered before pin');
      change(pin,'0'.repeat(64));change(name,'wrong');start.click();await wait(()=>!start.disabled&&status.className==='error','Python project wrong pin');if(code.textContent)throw Error('Rejected project retained report');
      change(pin,${JSON.stringify(pin)});change(name,'recovered');start.click();await wait(()=>!start.disabled&&status.className==='ok','Python project imported');
      if(!code.textContent.includes('DURPROJECT 3')||!code.textContent.includes('durmain.py → durmain.dur')||!code.textContent.includes('durunitmath.py → durunitmath.dur')||!code.textContent.includes('Без выполнения'))throw Error('Python source project receipt missing');
      if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Project import edited or opened editor');
      start.click();await wait(()=>!start.disabled&&status.className==='error','Python project no clobber');if(code.textContent)throw Error('No-clobber stale receipt');
      change(name,'cancel');start.click();await wait(()=>!start.disabled&&status.textContent.includes('отменён'),'Python project cancelled destination');
      toggle.click();
    })()`);
    if(smokeProjectImportSelections.length||(await fs.readdir(out)).join(',')!=='recovered')throw Error('Project import chooser or output mismatch');
    const imported=path.join(out,'recovered');if((await fs.readdir(imported)).sort().join(',')!=='dur.lock,dur.project,durmain.dur,durunitmath.dur,project.durir')throw Error('Imported membership');
    const {execFileSync}=require('node:child_process'),result=JSON.parse(execFileSync(genesisBin,['typed','project','run',imported],{encoding:'utf8',timeout:10000,windowsHide:true}));if(result.value?.int!=='42')throw Error('Imported project VM mismatch');
    for(const [file,text] of [['python.import',manifest],['durmain.py',main],['durunitmath.py',lib]])if(await fs.readFile(path.join(src,file),'utf8')!==text)throw Error('Source project modified');
    console.log('Python source project import: exact independent manifest and two units, locked DURPROJECT3, explicit test-only VM42, wrong pin/no-clobber/cancel, no editor changes or implicit execution');
  }finally{smokeProjectImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeTypeScriptProjectImport(){
  const temp=await pickerFixtureDir('dur-typescript-project-import-smoke-'),src=path.join(temp,'source'),out=path.join(temp,'output');
  try{await fs.mkdir(src);await fs.mkdir(out);const hash=b=>createHash('sha256').update(b).digest('hex');
    const main="import { answer } from './durunitmath.mjs';\nexport function main(): bigint { return answer(); }\n",lib="export function answer(): bigint { return 40n + 2n; }\n",manifest='TYPESCRIPTSOURCEPROJECT 1\nname demo\nversion 0.1.0\nmodules independent\nentry durmain.mts '+hash(main)+'\nmodule durunitmath.mts '+hash(lib)+'\n',pin=hash(manifest);
    for(const [f,b] of [['typescript.import',manifest],['durmain.mts',main],['durunitmath.mts',lib]])await fs.writeFile(path.join(src,f),b);
    smokeProjectImportSelections=[{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),control=by('goProjectImportControls'),pin=by('goProjectImportPin'),name=by('goProjectImportName'),start=by('goProjectImportStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent;const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();control.open=true;by('morphProjectLanguage').value='typescript';by('morphProjectLanguage').dispatchEvent(new Event('change',{bubbles:true}));if(!start.disabled||code.textContent)throw Error('Project import offered before pin');
      change(pin,'0'.repeat(64));change(name,'wrong');start.click();await wait(()=>!start.disabled&&status.className==='error','TypeScript project wrong pin');if(code.textContent)throw Error('Rejected project retained report');
      change(pin,${JSON.stringify(pin)});change(name,'recovered');start.click();await wait(()=>!start.disabled&&status.className==='ok','TypeScript project imported');
      if(!code.textContent.includes('DURPROJECT 3')||!code.textContent.includes('durmain.mts → durmain.dur')||!code.textContent.includes('durunitmath.mts → durunitmath.dur')||!code.textContent.includes('Без выполнения'))throw Error('TypeScript source project receipt missing');
      if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Project import edited or opened editor');
      start.click();await wait(()=>!start.disabled&&status.className==='error','TypeScript project no clobber');if(code.textContent)throw Error('No-clobber stale receipt');
      change(name,'cancel');start.click();await wait(()=>!start.disabled&&status.textContent.includes('отменён'),'TypeScript project cancelled destination');
      toggle.click();
    })()`);
    if(smokeProjectImportSelections.length||(await fs.readdir(out)).join(',')!=='recovered')throw Error('Project import chooser or output mismatch');
    const imported=path.join(out,'recovered');if((await fs.readdir(imported)).sort().join(',')!=='dur.lock,dur.project,durmain.dur,durunitmath.dur,project.durir')throw Error('Imported membership');
    const {execFileSync}=require('node:child_process'),result=JSON.parse(execFileSync(genesisBin,['typed','project','run',imported],{encoding:'utf8',timeout:10000,windowsHide:true}));if(result.value?.int!=='42')throw Error('Imported project VM mismatch');
    for(const [file,text] of [['typescript.import',manifest],['durmain.mts',main],['durunitmath.mts',lib]])if(await fs.readFile(path.join(src,file),'utf8')!==text)throw Error('Source project modified');
    console.log('TypeScript source project import: exact independent manifest and two units, locked DURPROJECT3, explicit test-only VM42, wrong pin/no-clobber/cancel, no editor changes or implicit execution');
  }finally{smokeProjectImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeJavaScriptProjectImport(){
  const temp=await pickerFixtureDir('dur-javascript-project-import-smoke-'),src=path.join(temp,'source'),out=path.join(temp,'output');
  try{await fs.mkdir(src);await fs.mkdir(out);const hash=b=>createHash('sha256').update(b).digest('hex');
    const main="import { answer } from './durunitmath.mjs';\n/** @returns {bigint} */ export function main() { return answer(); }\n",lib="/** @returns {bigint} */ export function answer() { return 40n + 2n; }\n",manifest='JAVASCRIPTSOURCEPROJECT 1\nname demo\nversion 0.1.0\nmodules independent\nentry durmain.mjs '+hash(main)+'\nmodule durunitmath.mjs '+hash(lib)+'\n',pin=hash(manifest);
    for(const [f,b] of [['javascript.import',manifest],['durmain.mjs',main],['durunitmath.mjs',lib]])await fs.writeFile(path.join(src,f),b);
    smokeProjectImportSelections=[{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:false,filePaths:[out]},{canceled:false,filePaths:[src]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),control=by('goProjectImportControls'),pin=by('goProjectImportPin'),name=by('goProjectImportName'),start=by('goProjectImportStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent;const change=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();control.open=true;by('morphProjectLanguage').value='javascript';by('morphProjectLanguage').dispatchEvent(new Event('change',{bubbles:true}));if(!start.disabled||code.textContent)throw Error('Project import offered before pin');
      change(pin,'0'.repeat(64));change(name,'wrong');start.click();await wait(()=>!start.disabled&&status.className==='error','JavaScript project wrong pin');if(code.textContent)throw Error('Rejected project retained report');
      change(pin,${JSON.stringify(pin)});change(name,'recovered');start.click();await wait(()=>!start.disabled&&status.className==='ok','JavaScript project imported');
      if(!code.textContent.includes('DURPROJECT 3')||!code.textContent.includes('durmain.mjs → durmain.dur')||!code.textContent.includes('durunitmath.mjs → durunitmath.dur')||!code.textContent.includes('Без выполнения'))throw Error('JavaScript source project receipt missing');
      if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Project import edited or opened editor');
      start.click();await wait(()=>!start.disabled&&status.className==='error','JavaScript project no clobber');if(code.textContent)throw Error('No-clobber stale receipt');
      change(name,'cancel');start.click();await wait(()=>!start.disabled&&status.textContent.includes('отменён'),'JavaScript project cancelled destination');
      toggle.click();
    })()`);
    if(smokeProjectImportSelections.length||(await fs.readdir(out)).join(',')!=='recovered')throw Error('Project import chooser or output mismatch');
    const imported=path.join(out,'recovered');if((await fs.readdir(imported)).sort().join(',')!=='dur.lock,dur.project,durmain.dur,durunitmath.dur,project.durir')throw Error('Imported membership');
    const {execFileSync}=require('node:child_process'),result=JSON.parse(execFileSync(genesisBin,['typed','project','run',imported],{encoding:'utf8',timeout:10000,windowsHide:true}));if(result.value?.int!=='42')throw Error('Imported project VM mismatch');
    for(const [file,text] of [['javascript.import',manifest],['durmain.mjs',main],['durunitmath.mjs',lib]])if(await fs.readFile(path.join(src,file),'utf8')!==text)throw Error('Source project modified');
    console.log('JavaScript source project import: exact independent manifest and two units, locked DURPROJECT3, explicit test-only VM42, wrong pin/no-clobber/cancel, no editor changes or implicit execution');
  }finally{smokeProjectImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeScalarTsImport(){
  const temp=await pickerFixtureDir('dur-ts-import-smoke-');
  const source='export function bits(a:bigint):bigint { return a ^ 1n; }\nexport function main():bigint { return bits(43n); }\n';
  const original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx'});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:typescript','int main(){return 42;}');
    if(!generated.ok)throw Error('TS generated fixture failed');
    smokeImportSelections=[await put('scalar.ts',source),await put('scalar.mts',source),await put('generated.mts',generated.stdout),await put('wrong.txt',source),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importTsOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar TS result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('main')||!code.textContent.includes('43'))throw Error('Recovered TS source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('TS failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('TS import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'typescript');
      if(option.disabled||start.disabled||!by('importHint').textContent.includes('bigint/boolean'))throw Error('Scalar TS source profile unavailable');
      await run('ok');await run('ok');
      choose(mode,'metadata');
      if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('TS metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'typescript');
      await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('TS picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('TS import panel not cleared');
      return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==2||smokeImportSelections.length)throw Error('Scalar TS picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered scalar TS VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Scalar TS import modified source');
    if((await fs.readdir(temp)).length!==original.length)throw Error('Scalar TS import added files');
    console.log('Scalar TypeScript .ts/.mts import: read-only actual source recovery VM42; metadata/generated/extension refusal, cancel');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted Kotlin source-only import; selected .kt is never executed.
async function smokeScalarKotlinImport(){
  const temp=await pickerFixtureDir('dur-kotlin-import-smoke-');
  const source=await load(path.join(__dirname,'fixtures','scalar-kotlin.kt')),original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx',mode:0o600});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:kotlin','int main(){return 42;}');if(!generated.ok)throw Error('Kotlin generated fixture failed');
    smokeImportSelections=[await put('Scalar.kt',source),await put('DurProgram.kt',generated.stdout),await put('wrong.kts',source),await put('Coercion.kt','fun main():Long { return 42; }'),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importKotlinOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar Kotlin result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('int bits')||!code.textContent.includes('43'))throw Error('Recovered Kotlin source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('Kotlin failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Kotlin import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'kotlin');if(option.disabled||start.disabled||!by('importHint').textContent.includes('Long/Boolean'))throw Error('Scalar Kotlin source unavailable');
      await run('ok');choose(mode,'metadata');if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('Kotlin metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'kotlin');await run('error');await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('Kotlin picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Kotlin import panel not cleared');return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==1||smokeImportSelections.length)throw Error('Kotlin picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered Kotlin VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Kotlin import modified source');if((await fs.readdir(temp)).length!==original.length)throw Error('Kotlin import added files');
    console.log('Scalar Kotlin .kt import: read-only actual source recovery VM42; metadata/generated/.kts/coercion refusal and cancellation');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted Csharp source-only import; selected .cs is never executed.
async function smokeScalarCsharpImport(){
  const temp=await pickerFixtureDir('dur-csharp-import-smoke-');
  const source=await load(path.join(__dirname,'fixtures','scalar-csharp.cs')),original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx',mode:0o600});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:csharp','int main(){return 42;}');if(!generated.ok)throw Error('Csharp generated fixture failed');
    smokeImportSelections=[await put('Scalar.cs',source),await put('DurProgram.cs',generated.stdout),await put('wrong.csx',source),await put('Coercion.cs','public static class ScalarProgram { public static long main() { return 42; } }'),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importCsharpOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar Csharp result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('int bits')||!code.textContent.includes('43'))throw Error('Recovered Csharp source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('Csharp failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Csharp import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'csharp');if(option.disabled||start.disabled||!by('importHint').textContent.includes('long/bool'))throw Error('Scalar Csharp source unavailable');
      await run('ok');choose(mode,'metadata');if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('Csharp metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'csharp');await run('error');await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('Csharp picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Csharp import panel not cleared');return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==1||smokeImportSelections.length)throw Error('Csharp picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered Csharp VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Csharp import modified source');if((await fs.readdir(temp)).length!==original.length)throw Error('Csharp import added files');
    console.log('Scalar Csharp .cs import: read-only actual source recovery VM42; metadata/generated/.csx/coercion refusal and cancellation');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted Swift source-only import; selected .swift is never executed.
async function smokeScalarSwiftImport(){
  const temp=await pickerFixtureDir('dur-swift-import-smoke-');
  const source=await load(path.join(__dirname,'fixtures','scalar-swift.swift')),original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx',mode:0o600});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:swift','int main(){return 42;}');if(!generated.ok)throw Error('Swift generated fixture failed');
    smokeImportSelections=[await put('Scalar.swift',source),await put('DurProgram.swift',generated.stdout),await put('wrong.swiftinterface',source),await put('Coercion.swift','func main() -> Int64 { return 42; }'),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importSwiftOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar Swift result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('int bits')||!code.textContent.includes('43'))throw Error('Recovered Swift source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('Swift failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Swift import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'swift');if(option.disabled||start.disabled||!by('importHint').textContent.includes('Int64/Bool'))throw Error('Scalar Swift source unavailable');
      await run('ok');choose(mode,'metadata');if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('Swift metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'swift');await run('error');await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('Swift picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Swift import panel not cleared');return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==1||smokeImportSelections.length)throw Error('Swift picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered Swift VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Swift import modified source');if((await fs.readdir(temp)).length!==original.length)throw Error('Swift import added files');
    console.log('Scalar Swift .swift import: read-only actual source recovery VM42; metadata/generated/.swiftinterface/coercion refusal and cancellation');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted Zig source-only import; selected .zig is never executed.
async function smokeScalarZigImport(){
  const temp=await pickerFixtureDir('dur-zig-import-smoke-');
  const source=await load(path.join(__dirname,'fixtures','scalar-zig.zig')),original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx',mode:0o600});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:zig','int main(){return 42;}');if(!generated.ok)throw Error('Zig generated fixture failed');
    smokeImportSelections=[await put('Scalar.zig',source),await put('DurProgram.zig',generated.stdout),await put('wrong.zon',source),await put('Coercion.zig','pub fn main() i64 { return 42; }'),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importZigOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar Zig result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('int bits')||!code.textContent.includes('43'))throw Error('Recovered Zig source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('Zig failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Zig import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'zig');if(option.disabled||start.disabled||!by('importHint').textContent.includes('i64/bool'))throw Error('Scalar Zig source unavailable');
      await run('ok');choose(mode,'metadata');if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('Zig metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'zig');await run('error');await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('Zig picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Zig import panel not cleared');return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==1||smokeImportSelections.length)throw Error('Zig picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered Zig VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Zig import modified source');if((await fs.readdir(temp)).length!==original.length)throw Error('Zig import added files');
    console.log('Scalar Zig .zig import: read-only actual source recovery VM42; metadata/generated/.zon/coercion refusal and cancellation');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted Cpp source-only import; selected .cpp is never executed.
async function smokeScalarCppImport(){
  const temp=await pickerFixtureDir('dur-cpp-import-smoke-');
  const source=await load(path.join(__dirname,'fixtures','scalar-cpp.cpp')),original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx',mode:0o600});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:cpp','int main(){return 42;}');if(!generated.ok)throw Error('Cpp generated fixture failed');
    smokeImportSelections=[await put('Scalar.cpp',source),await put('DurProgram.cpp',generated.stdout),await put('wrong.hpp',source),await put('Coercion.cpp','#include <cstdint>\nnamespace dur_source { std::int64_t main() { return 42; } }'),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importCppOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar Cpp result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('int bits')||!code.textContent.includes('43'))throw Error('Recovered Cpp source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('Cpp failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Cpp import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'cpp');if(option.disabled||start.disabled||!by('importHint').textContent.includes('std::int64_t/bool'))throw Error('Scalar Cpp source unavailable');
      await run('ok');choose(mode,'metadata');if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('Cpp metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'cpp');await run('error');await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('Cpp picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Cpp import panel not cleared');return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==1||smokeImportSelections.length)throw Error('Cpp picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered Cpp VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Cpp import modified source');if((await fs.readdir(temp)).length!==original.length)throw Error('Cpp import added files');
    console.log('Scalar Cpp .cpp import: read-only actual source recovery VM42; metadata/generated/.hpp/coercion refusal and cancellation');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Real restricted Wat source-only import; selected .wat is never executed.
async function smokeScalarWatImport(){
  const temp=await pickerFixtureDir('dur-wat-import-smoke-');
  const source=await load(path.join(__dirname,'fixtures','scalar-wat.wat')),original=[];
  async function put(name,text){const file=path.join(temp,name);await fs.writeFile(file,text,{flag:'wx',mode:0o600});original.push([file,text]);return {canceled:false,filePaths:[file]};}
  try{
    const generated=await morphPreview(genesisBin,'typed:wat','int main(){return 42;}');if(!generated.ok)throw Error('Wat generated fixture failed');
    smokeImportSelections=[await put('Scalar.wat',source),await put('DurProgram.wat',generated.stdout),await put('wrong.wasm',source),await put('Coercion.wat','(module (func $main (export "main") (param $x i64) (result i64) local.get $x i64.const 1 i64.add))'),{canceled:true,filePaths:[]}];
    const recovered=await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('importToggle'),panel=by('importPanel'),mode=by('importMode'),lang=by('importLanguage'),option=by('importWatOption'),start=by('importStart'),status=by('importStatus'),code=by('importCode'),editor=by('source');
      const original=editor.value,tabs=by('tabs').textContent,values=[];
      const choose=(e,v)=>{e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));};
      async function run(expected){start.click();for(let i=0;i<200&&start.disabled;i++)await new Promise(r=>setTimeout(r,50));
        if(start.disabled||status.className!==expected)throw Error('Scalar Wat result mismatch: '+status.textContent);
        if(expected==='ok'){if(!code.textContent.includes('int bits')||!code.textContent.includes('43'))throw Error('Recovered Wat source missing');values.push(code.textContent);}
        else if(code.textContent)throw Error('Wat failure retained stale source');
        if(editor.value!==original||by('tabs').textContent!==tabs)throw Error('Wat import modified editor');
      }
      toggle.click();choose(mode,'source');choose(lang,'wat');if(option.disabled||start.disabled||!by('importHint').textContent.includes('функции i64'))throw Error('Scalar Wat source unavailable');
      await run('ok');choose(mode,'metadata');if(!option.disabled||!start.disabled||code.textContent||status.className!=='error')throw Error('Wat metadata must be explicitly unavailable');
      choose(mode,'source');choose(lang,'wat');await run('error');await run('error');await run('error');await run('');if(!status.textContent.includes('отменён'))throw Error('Wat picker cancellation not reported');
      toggle.click();if(!panel.hidden||code.textContent)throw Error('Wat import panel not cleared');return values;
    })()`);
    if(!Array.isArray(recovered)||recovered.length!==1||smokeImportSelections.length)throw Error('Wat picker sequence incomplete');
    for(const text of recovered){const r=await executeTyped(genesisBin,'run',text);if(!r.ok||r.value?.int!=='42')throw Error('Recovered Wat VM mismatch');}
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Wat import modified source');if((await fs.readdir(temp)).length!==original.length)throw Error('Wat import added files');
    console.log('Scalar Wat .wat import: read-only actual source recovery VM42; metadata/generated/.wasm/coercion refusal and cancellation');
  }finally{smokeImportSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
// Smoke only: save actual inspection output through the real renderer and
// authenticated main IPC into a fresh private directory. No real user file
// is selected by this synthetic Save As queue.
async function smokeInspectionSave(){
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-inspect-save-'));
  const irPath=path.join(temp,'module.durir'),llvmPath=path.join(temp,'module.ll');
  try{
    smokeSaveSelections=[{canceled:false,filePath:irPath},{canceled:false,filePath:irPath},
      {canceled:true},{canceled:false,filePath:llvmPath}];
    const expected=await win.webContents.executeJavaScript(`(async()=>{
      const toggle=document.querySelector('#inspectToggle'),panel=document.querySelector('#inspectPanel');
      const mode=document.querySelector('#inspectMode'),start=document.querySelector('#inspectStart'),save=document.querySelector('#inspectSave');
      const status=document.querySelector('#inspectStatus'),code=document.querySelector('#inspectCode'),editor=document.querySelector('#source');
      if(!toggle||!panel||!mode||!start||!save||!status||!code)throw Error('Inspection save panel missing');
      const text='bool gate(bool b){return !b;} int main(){if(gate(false)){return 42;}else{return 0;}}';
      editor.value=text;editor.dispatchEvent(new Event('input',{bubbles:true}));
      const tabs=document.querySelector('#tabs').textContent;
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
      const choose=value=>{mode.value=value;mode.dispatchEvent(new Event('change',{bubbles:true}));};
      async function generate(value){choose(value);if(!save.disabled)throw Error('Stale save enabled');start.click();await wait(()=>!save.disabled&&status.className==='ok','Generate for save');return code.textContent;}
      async function saveAs(cls,fragment){save.click();await wait(()=>!save.disabled&&status.className===cls&&status.textContent.includes(fragment),'Save As');}
      toggle.click();if(panel.hidden||!save.disabled)throw Error('Save panel initial state');
      const ir=await generate('ir');
      await saveAs('ok','Сохранено: module.durir');
      await saveAs('error','Файл уже существует');
      await saveAs('','отменено');
      const llvm=await generate('arm64-linux');
      await saveAs('ok','Сохранено: module.ll');
      if(editor.value!==text||document.querySelector('#tabs').textContent!==tabs)throw Error('Save changed editor or tabs');
      editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
      if(!save.disabled||code.textContent)throw Error('Stale inspection save enabled');
      start.click();await wait(()=>!start.disabled&&status.className==='error','Invalid inspection');
      if(!save.disabled||code.textContent)throw Error('Invalid inspection save enabled');
      toggle.click();if(!panel.hidden||!save.disabled)throw Error('Save after close enabled');
      return {ir,llvm};
    })()`);
    if(smokeSaveSelections.length!==0)throw Error('Save As fixture sequence incomplete');
    if(await fs.readFile(irPath,'utf8')!==expected.ir||await fs.readFile(llvmPath,'utf8')!==expected.llvm)
      throw Error('Saved bytes do not equal displayed compiler output');
    if((await fs.readdir(temp)).sort().join(',')!=='module.durir,module.ll')
      throw Error('Save As left unexpected files');
  }finally{smokeSaveSelections=null;invalidateInspection();await fs.rm(temp,{recursive:true,force:true});}
}
// Trusted smoke-only fixtures with pinned canonical IR. Inventory must
// report exact lock/digests and ordered sources, without changing files.
async function smokeLiveDiagnostics(){
  const parser="// Привет 🌌\nint main(){int x=1 return x;}";
  const semantic='int main(){return true;}';
  const valid='int main(){return 1/0;}'; // valid check, would trap if run
  const actualParser=await diagnoseTyped(genesisBin,parser),actualSemantic=await diagnoseTyped(genesisBin,semantic);
  if(actualParser.status!=='invalid'||actualParser.byte!==40||actualSemantic.status!=='invalid'||actualSemantic.byte!==null)
    throw Error('Compiler diagnostic fixtures changed');
  await win.webContents.executeJavaScript(`(async()=>{
    const editor=document.querySelector('#source'),toggle=document.querySelector('#diagnosticToggle'),panel=document.querySelector('#diagnosticPanel');
    const status=document.querySelector('#diagnosticStatus'),detail=document.querySelector('#diagnosticDetail'),location=document.querySelector('#diagnosticLocation');
    const jump=document.querySelector('#diagnosticJump');
    const set=text=>{editor.value=text;editor.dispatchEvent(new Event('input',{bubbles:true}));};
    const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,50));}throw Error(label+': '+status.textContent);};
    set(${JSON.stringify(parser)});toggle.click();
    if(panel.hidden||detail.textContent||!jump.disabled)throw Error('Stale diagnostics on open');
    await wait(()=>status.className==='error'&&!jump.disabled,'Parser diagnostic');
    if(detail.textContent!==${JSON.stringify(actualParser.message)}||!location.textContent.includes('Байт 40 · Строка 2, столбец 20'))throw Error('Actual parser diagnostic mismatch');
    jump.click();if(editor.selectionStart!==32||editor.selectionEnd!==32)throw Error('Actual Unicode point mapping mismatch');
    set(${JSON.stringify(semantic)});if(detail.textContent||!jump.disabled)throw Error('Old parser point retained');
    await wait(()=>status.className==='error'&&detail.textContent===${JSON.stringify(actualSemantic.message)},'Semantic diagnostic');
    if(!jump.disabled||!location.textContent.includes('не предоставил'))throw Error('Invented semantic position');
    set(${JSON.stringify(parser)});set(${JSON.stringify(valid)});
    await wait(()=>status.className==='ok'&&detail.textContent.includes('OK DURIR 8'),'Latest valid check');
    if(!jump.disabled||!status.textContent.includes('код не запускался')||location.textContent)throw Error('Check executed or stale point exposed');
    set(${JSON.stringify(semantic)});toggle.click();
    await new Promise(r=>setTimeout(r,500));
    if(!panel.hidden||detail.textContent||!jump.disabled)throw Error('Closed panel retained diagnostic');
    set(${JSON.stringify(SAMPLE)});await window.studio.dirty(false);
  })()`);
}
// Local editor search, exercised using the same installed UI and real textarea.
async function smokePinnedPackage(){
  const temp=await pickerFixtureDir('studio-package-smoke-');
  const child=require('node:child_process'),hash=x=>createHash('sha256').update(x).digest('hex');
  const cli=args=>child.execFileSync(genesisBin,args,{encoding:'utf8',timeout:10000,maxBuffer:16384,windowsHide:true});
  const fixtures=[];
  const snap=async dir=>JSON.stringify(Object.fromEntries(await Promise.all((await fs.readdir(dir)).sort().map(async name=>[name,hash(await fs.readFile(path.join(dir,name)))]))));
  try{
    for(const [name,source] of [['returned','int main(){return 42;}'],['trapped','int main(){return 1/0;}']]){
      const root=path.join(temp,name);cli(['typed','new',root]);await fs.writeFile(path.join(root,'main.dur'),source);
      await fs.unlink(path.join(root,'dur.lock')).catch(()=>{});cli(['typed','project','lock',root]);cli(['typed','project','build',root]);
      const lock=hash(await fs.readFile(path.join(root,'dur.lock')));cli(['typed','project','pack',root,'--lock-sha256',lock,'--budget','100']);
      const file=path.join(root,'project.durpkg'),pin=hash(await fs.readFile(file));fixtures.push({root,file,pin,before:await snap(root)});
    }
    smokePackageSelections=fixtures.map(x=>({canceled:false,filePaths:[x.file]}));
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPackagePick'),
        pin=by('dpmPackagePin'),budget=by('dpmPackageBudget'),run=by('dpmPackageRun'),status=by('dpmStatus'),results=by('dpmResults');
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,50));}throw Error(label+': '+status.textContent);};
      const pins=${JSON.stringify(fixtures.map(x=>x.pin))};
      const set=(el,value)=>{el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));};
      toggle.click();profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
      if(!run.disabled||results.textContent)throw Error('Package ran on open');
      for(const [i,expected] of ['42','division_by_zero'].entries()){
        pick.click();await wait(()=>!pin.disabled,'Package picker');if(!run.disabled||results.textContent)throw Error('Package ran on pick');
        set(pin,pins[i]);set(budget,'100');if(run.disabled||results.textContent)throw Error('Package ran on input');
        run.click();await wait(()=>!run.disabled&&results.querySelector('.dpm-package-value'),'Pinned package VM');
        const values=Array.from(results.querySelectorAll('.dpm-package-value')).map(x=>x.textContent);
        if(values[0]!==pins[i]||values[1]!==expected||status.className!==(i===0?'ok':'error'))throw Error('Package report mismatch');
        set(pin,'0'.repeat(64));if(results.textContent)throw Error('Stale package report');
        run.click();await wait(()=>!run.disabled&&status.className==='error','Bad package pin');
        if(results.textContent)throw Error('Refused package exposed report');
      }
      toggle.click();if(!run.disabled||results.textContent)throw Error('Package close retained result');
    })()`);
    for(const f of fixtures)if(await snap(f.root)!==f.before)throw Error('Package run modified fixture');
  }finally{smokePackageSelections=null;packageSelection=null;packageEpoch++;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeRegistry(){
  const temp=await pickerFixtureDir('studio-registry-smoke-');
  const root=path.join(temp,'registry'),project=path.join(temp,'project'),hash=x=>createHash('sha256').update(x).digest('hex');
  const cli=args=>require('node:child_process').execFileSync(genesisBin,args,{encoding:'utf8',timeout:10000,maxBuffer:16384,windowsHide:true});
  try{
    await fs.mkdir(root);cli(['typed','new',project]);
    await fs.writeFile(path.join(project,'main.dur'),'int main(){return 42;}');
    await fs.unlink(path.join(project,'dur.lock')).catch(()=>{});cli(['typed','project','lock',project]);cli(['typed','project','build',project]);
    cli(['typed','project','pack',project,'--lock-sha256',hash(await fs.readFile(path.join(project,'dur.lock'))),'--budget','100']);
    const file=path.join(project,'project.durpkg'),bytes=await fs.readFile(file),pin=hash(bytes);
    smokeRegistrySelections=[{canceled:false,filePaths:[root]},{canceled:false,filePaths:[file]},{canceled:false,filePaths:[temp]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('registryToggle'),rootPick=by('registryRootPick'),packagePick=by('registryPackagePick'),
        pin=by('registryPin'),budget=by('registryBudget'),pub=by('registryPublish'),verify=by('registryVerify'),run=by('registryRun'),
        status=by('registryStatus'),results=by('registryResults');
      const set=(el,value)=>{el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,50));}throw Error(label+': '+status.textContent);};
      const action=async(button,ok,label)=>{button.click();await wait(()=>!button.disabled&&status.className===(ok?'ok':'error'),label);};
      toggle.click();if(!pub.disabled||!run.disabled||results.textContent)throw Error('Registry ran on open');
      rootPick.click();await wait(()=>!packagePick.disabled,'Registry root picker');
      const inventory=by('registryInventory');set(budget,'100');
      if(inventory.disabled||!pub.disabled||pin.value)throw Error('Inventory incorrectly requires trust');
      await action(inventory,true,'Actual empty inventory');if(!status.textContent.includes('НЕ независимые pin')||pin.value||!pub.disabled)throw Error('Inventory inferred trust');
      packagePick.click();await wait(()=>by('registryPackageName').textContent==='project.durpkg','Registry package picker');
      if(pin.value||!pub.disabled||!run.disabled||results.textContent)throw Error('Registry inferred pin or auto ran');
      set(pin,'0'.repeat(64));set(budget,'100');await action(pub,false,'Wrong pin refuses');if(results.textContent)throw Error('Wrong pin exposed report');
      set(pin,${JSON.stringify(pin)});await action(verify,false,'Absent object refuses');if(results.textContent)throw Error('Missing object exposed report');
      await action(pub,true,'Actual publish');if(!status.textContent.includes('Код не запускался')||!results.textContent.includes(pin.value+'.durpkg'))throw Error('Publish report mismatch');
      const knownPin=pin.value;set(pin,'');
      await action(inventory,true,'Actual populated inventory');
      if(pin.value||!run.disabled||!verify.disabled||!status.textContent.includes('НЕ независимые pin')||!results.textContent.includes(knownPin))throw Error('Registry discovery populated trusted pin');
      set(pin,knownPin);
      await action(pub,false,'Duplicate publish refuses');if(results.textContent)throw Error('Duplicate report');
      await action(verify,true,'Actual read-only verification');if(!status.textContent.includes('Код не запускался'))throw Error('Verify executed');
      await action(run,true,'Actual registry VM');if(status.textContent!=='VM вернула: 42'||!results.textContent.includes('42'))throw Error('Wrong VM value');
      by('registryRestoreControls').open=true;const restore=by('registryRestore'),name=by('registryRestoreName');
      if(!restore.disabled)throw Error('Restore enabled without parent/name');
      by('registryParentPick').click();await wait(()=>by('registryParentName').textContent!=='Не выбран','Restore parent picker');
      set(name,'../escape');if(!restore.disabled)throw Error('Unsafe restore basename enabled');
      set(name,'restored');if(restore.disabled)throw Error('Restore unavailable');
      await action(restore,true,'Actual restore');if(!status.textContent.includes('Код не запускался')||!results.textContent.includes('main.dur'))throw Error('Restore report mismatch');
      await action(restore,false,'Duplicate restore refuses');if(results.textContent)throw Error('Duplicate restore report retained');
      set(budget,'1');if(results.textContent)throw Error('Old report retained');await action(run,false,'Budget refuses');
      toggle.click();if(!by('registryPanel').hidden||results.textContent)throw Error('Registry not cleared');
    })()`);
    const restored=path.join(temp,'restored'),names=['dur.lock','dur.project','main.dur','project.durir'];
    if(JSON.stringify((await fs.readdir(restored)).sort())!==JSON.stringify(names))throw Error('Restore inventory mismatch');
    for(const name of names)if(!(await fs.readFile(path.join(restored,name))).equals(await fs.readFile(path.join(project,name))))throw Error('Restore bytes mismatch');
    if((await fs.readdir(root)).join(',')!==pin+'.durpkg'||!(await fs.readFile(path.join(root,pin+'.durpkg'))).equals(bytes)||!(await fs.readFile(file)).equals(bytes))throw Error('Registry mutated package or unexpected file');
  }finally{smokeRegistrySelections=null;registryRoot=registryPackage=registryParent=null;registryEpoch++;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokePhase80(){
 const temp=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio80-smoke-'));
 const cli=(...a)=>require('node:child_process').execFileSync(genesisBin,a,{encoding:'utf8'}),hash=x=>createHash('sha256').update(x).digest('hex');
 try{
  const root=path.join(temp,'src'),exported=path.join(temp,'python'),v=path.join(temp,'vectors.txt'),meta=path.join(temp,'metadata.txt');
  await fs.mkdir(root);
  await fs.writeFile(path.join(root,'dur.project'),'DURPROJECT 3\nname studio80\nversion 1.0.0\nprofile typed\nentry main.dur\nmodule util.dur\n');
  await fs.writeFile(path.join(root,'main.dur'),'int main(){return square(6)+6;}\n');
  await fs.writeFile(path.join(root,'util.dur'),'int square(int x){return x*x;}\n');
  cli('typed','project','lock',root);cli('typed','project','build',root);
  const pin=hash(await fs.readFile(path.join(root,'dur.lock')));
  cli('typed','project','pack',root,'--lock-sha256',pin,'--budget','65536');
  const pkg=path.join(root,'project.durpkg'),pkgPin=hash(await fs.readFile(pkg));
  const canonical=cli('typed','package','metadata',pkg,'--sha256',pkgPin,'--budget','65536');await fs.writeFile(meta,canonical);
  const metadataPin=hash(canonical);
  const reg=path.join(temp,'registry');await fs.mkdir(reg);await fs.copyFile(pkg,path.join(reg,pkgPin+'.durpkg'));
  const python=process.platform==='linux'&&process.env.DUR_STUDIO_PHASE80_SMOKE_PYTHON?await fs.realpath(process.env.DUR_STUDIO_PHASE80_SMOKE_PYTHON):null;
  let ip='';
  if(python){cli('typed','project','convert',root,'--to','python','--lock-sha256',pin,'--into',exported);await fs.writeFile(v,'DURVECTORS 1\nmain\nsquare 6\n');ip=hash(await fs.readFile(python));}
  smoke80Selections=(python?[root,exported,v,python,pkg,meta,reg]:[pkg,meta,reg]).map(file=>({canceled:false,filePaths:[file]}));
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),toggle=by('phase80Toggle'),mode=by('phase80Mode'),pin=by('phase80Pin'),second=by('phase80Second'),run=by('phase80Run'),status=by('phase80Status'),out=by('phase80Output');
    const set=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};
    const wait=async(f,l)=>{for(let i=0;i<400;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
    const pick=async k=>{by('phase80-'+k).click();await wait(()=>!by('phase80-'+k).disabled&&by('phase80-'+k+'Name').textContent!=='Не выбран','pick '+k);};
    toggle.click();if(!run.disabled||out.textContent)throw Error('automatic run');
    if(${JSON.stringify(Boolean(python))}){
      for(const k of ['project','exported','vectors','interpreter'])await pick(k);
      if(!run.disabled)throw Error('missing independent pins');set(pin,${JSON.stringify(pin)});set(second,${JSON.stringify(ip)});run.click();await wait(()=>!run.disabled&&status.className==='ok','Python');
      const report=JSON.parse(out.textContent);if(report.matched!==2||report.proof!==false||report.observations[0].vm[1]!=='42')throw Error('Python result');
      set(second,'0'.repeat(64));if(out.textContent)throw Error('stale result');run.click();await wait(()=>!run.disabled&&status.className==='error','wrong Python pin');
    }
    set(mode,'metadata','change');await pick('package');set(pin,${JSON.stringify(pkgPin)});run.click();await wait(()=>!run.disabled&&status.className==='ok','metadata');
    if(out.textContent!==${JSON.stringify(canonical)})throw Error('canonical metadata');
    set(mode,'verify-metadata','change');await pick('metadata');set(second,${JSON.stringify(metadataPin)});run.click();await wait(()=>!run.disabled&&status.className==='ok','metadata recheck');
    const receipt=JSON.parse(out.textContent);if(!receipt.canonical_metadata_verified||receipt.executed||receipt.wrote_files)throw Error('metadata scope');
    set(second,'0'.repeat(64));run.click();await wait(()=>!run.disabled&&status.className==='error','wrong metadata pin');if(out.textContent)throw Error('retained receipt');
    set(mode,'registry-metadata','change');await pick('registry');set(pin,${JSON.stringify(pkgPin)});run.click();await wait(()=>!run.disabled&&status.className==='ok','registry metadata');
    if(out.textContent!==${JSON.stringify(canonical)})throw Error('registry metadata parity');
    set(mode,'registry-verify-metadata','change');set(second,${JSON.stringify(metadataPin)});run.click();await wait(()=>!run.disabled&&status.className==='ok','registry metadata verification');
    if(JSON.parse(out.textContent).wrote_files!==false||JSON.parse(out.textContent).executed!==false)throw Error('registry scope');
    set(second,'0'.repeat(64));run.click();await wait(()=>!run.disabled&&status.className==='error','wrong registry metadata pin');if(out.textContent)throw Error('stale registry metadata');
    toggle.click();
  })()`);
  if(smoke80Selections.length)throw Error('Phase80 selection sequence');
  if((await fs.readdir(reg)).join(',')!==pkgPin+'.durpkg'||hash(await fs.readFile(path.join(reg,pkgPin+'.durpkg')))!==pkgPin)throw Error('registry was modified');
  console.log('Phase81 actual Studio registry metadata and independent read-only recheck');
  console.log('Phase80 actual Studio metadata and independently pinned recheck'+(python?'; Python project interpreter 2/2':' (Python smoke not provisioned)'));
 }finally{smoke80Selections=null;phase80Epoch++;phase80Picks={};await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeCppTrinity(){
 const local=process.platform==='linux'&&['x64','arm64'].includes(process.arch);
 if(!local||!process.env.DUR_STUDIO_PHASE87_SMOKE_CXX){
  if(!local)await win.webContents.executeJavaScript(`(async()=>{const t=document.getElementById('phase80Toggle'),m=document.getElementById('phase80Mode'),r=document.getElementById('phase80Run'),s=document.getElementById('phase80Status');t.click();m.value='cpp-trinity';m.dispatchEvent(new Event('change',{bubbles:true}));if(!r.disabled||!s.textContent.includes('Недоступно'))throw Error('Unsupported C++ host');t.click();})()`);
  console.log('Phase87 C++17 native project compare not provisioned on this host');return;
 }
 const temp=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio87-')));
 const cli=(...a)=>require('node:child_process').execFileSync(genesisBin,a,{encoding:'utf8'}),hash=x=>createHash('sha256').update(x).digest('hex');
 try{
  const root=path.join(temp,'src'),exported=path.join(temp,'cpp'),v=path.join(temp,'vectors.txt'),compiler=await fs.realpath(process.env.DUR_STUDIO_PHASE87_SMOKE_CXX);
  await fs.mkdir(root);await fs.writeFile(path.join(root,'dur.project'),'DURPROJECT 3\nname studio87\nversion 1.0.0\nprofile typed\nentry main.dur\nmodule util.dur\n');
  await fs.writeFile(path.join(root,'main.dur'),'int main(){return add(40,2);}\n');
  await fs.writeFile(path.join(root,'util.dur'),'int add(int a,int b){return a+b;} int divide(int a,int b){return a/b;} int shift(int a,int b){return a<<b;} bool same(int a,int b){return a==b;}\n');
  cli('typed','project','lock',root);cli('typed','project','build',root);const pin=hash(await fs.readFile(path.join(root,'dur.lock'))),cp=hash(await fs.readFile(compiler));
  cli('typed','project','convert',root,'--to','cpp','--lock-sha256',pin,'--into',exported);await fs.writeFile(v,'DURVECTORS 1\nmain\nadd 9223372036854775807 1\ndivide 1 0\nshift 1 64\nsame 7 7\n');
  const snapshot=async dir=>Promise.all((await fs.readdir(dir)).sort().map(async f=>[f,hash(await fs.readFile(path.join(dir,f)))]));
  const originals=await snapshot(root),generated=await snapshot(exported);
  smoke80Selections=[root,exported,v,compiler].map(file=>({canceled:false,filePaths:[file]}));
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),toggle=by('phase80Toggle'),mode=by('phase80Mode'),pin=by('phase80Pin'),second=by('phase80Second'),run=by('phase80Run'),status=by('phase80Status'),out=by('phase80Output');
    const set=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};
    const wait=async(f,l)=>{for(let i=0;i<600;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
    const pick=async k=>{by('phase80-'+k).click();await wait(()=>!by('phase80-'+k).disabled&&by('phase80-'+k+'Name').textContent!=='Не выбран','pick '+k);};
    toggle.click();set(mode,'cpp-trinity','change');if(!run.disabled||out.textContent)throw Error('automatic compile');
    for(const k of ['project','exported','vectors','compiler'])await pick(k);
    if(!run.disabled)throw Error('missing independent pins');set(pin,${JSON.stringify(pin)});set(second,'0'.repeat(64));run.click();await wait(()=>!run.disabled&&status.className==='error','C++ wrong compiler SHA');
    const refusal=JSON.parse(out.textContent);if(refusal.status!=='UNSUPPORTED'||refusal.compiler_invoked||refusal.native_executed)throw Error('C++ wrong pin ran');
    set(second,${JSON.stringify(cp)});if(out.textContent)throw Error('stale C++ report');run.click();await wait(()=>!run.disabled&&status.className==='ok','C++ compare');
    const r=JSON.parse(out.textContent);if(r.status!=='MATCHED_TESTS'||r.matched!==5||r.proof!==false||JSON.stringify(r.observations.map(x=>x.native))!==JSON.stringify([['i64','42'],['trap','overflow'],['trap','division_by_zero'],['trap','invalid_shift'],['bool',true]]))throw Error('C++ exact outcomes');
    toggle.click();
  })()`);
  if(smoke80Selections.length||JSON.stringify(await snapshot(root))!==JSON.stringify(originals)||JSON.stringify(await snapshot(exported))!==JSON.stringify(generated))throw Error('C++ source/export changed or selection incomplete');
  console.log('Phase87 C++17 project Trinity: 5/5 actual VM/native comparisons, exact three arithmetic trap categories, wrong pin no compile/run, inputs unchanged; finite tests not proof');
 }finally{smoke80Selections=null;phase80Epoch++;phase80Picks={};await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeTrinity(){
  const platform=process.platform;
  if(platform==='win32'){
    await win.webContents.executeJavaScript(`(async()=>{const t=document.querySelector('#trinityToggle'),p=document.querySelector('#trinityPanel'),s=document.querySelector('#trinityStatus');t.click();for(let i=0;i<100&&!s.textContent.includes('недоступна');i++)await new Promise(r=>setTimeout(r,25));if(p.hidden||!s.textContent.includes('недоступна')||!document.querySelector('#trinityRun').disabled)throw Error('Windows must explicitly refuse Native Trinity');t.click();})()`);
    console.log('Trinity UI Windows: explicitly unsupported, no Node execution');return;
  }
  const supplied=process.env.DUR_STUDIO_TRINITY_SMOKE_NODE;
  if(!supplied||!path.isAbsolute(supplied))throw Error('Smoke requires a trusted local Node executable path.');
  const node=await fs.realpath(supplied),m=await fs.lstat(node);
  if(!m.isFile()||m.size<1||m.size>256*1024*1024)throw Error('Smoke requires a bounded real Node executable.');
  const pin=createHash('sha256').update(await fs.readFile(node)).digest('hex');
  const temp=await pickerFixtureDir('dur-trinity-smoke-');
  try{
    const vf=path.join(temp,'vectors.txt');await fs.writeFile(vf,'DURVECTORS 1\nmain\nadd 40 2\nadd 9223372036854775807 1\n',{flag:'wx'});
    smokeTrinitySelections=[{canceled:false,filePaths:[vf]},{canceled:false,filePaths:[node]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),t=by('trinityToggle'),p=by('trinityPanel'),s=by('trinityStatus'),r=by('trinityResults'),v=by('trinityVectorsPick'),n=by('trinityNodePick'),pin=by('trinityPin'),run=by('trinityRun'),editor=by('source');
      const set=(e,value)=>{e.value=value;e.dispatchEvent(new Event('input',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<400;i++){if(f())return;await new Promise(x=>setTimeout(x,50));}throw Error(l+' '+s.textContent);};
      set(editor,'int add(int a,int b){return a+b;} int main(){return add(40,2);}');
      t.click();await wait(()=>!v.disabled,'Trinity open');if(p.hidden||!run.disabled||r.textContent)throw Error('Trinity ran on open');
      v.click();await wait(()=>by('trinityVectorsName').textContent==='vectors.txt','vectors picker');n.click();await wait(()=>by('trinityNodeName').textContent!=='Не выбран','Node picker');
      if(!run.disabled||pin.value||r.textContent)throw Error('Trinity automatically trusted Node or ran');
      set(pin,'0'.repeat(64));run.click();await wait(()=>!run.disabled&&s.textContent.includes('UNSUPPORTED'),'wrong SHA refusal');
      set(pin,${JSON.stringify(pin)});if(r.textContent)throw Error('Trinity retained prior receipt');
      run.click();await wait(()=>!run.disabled&&s.textContent.includes('MATCHED_TESTS'),'real VM/Node comparison');
      if(!s.textContent.includes('3 / 3')||!s.textContent.includes('не доказательство')||!r.textContent.includes('42')||!r.textContent.includes('overflow'))throw Error('Trinity receipt mismatch');
      set(editor,'int main(){return 0;}');if(r.textContent)throw Error('Trinity stale receipt retained');t.click();if(!p.hidden)throw Error('Trinity did not close');
    })()`);
    console.log('Trinity UI Unix: actual VM/Node 3/3 vectors, wrong SHA rejected, finite tests not proof');
  }finally{smokeTrinitySelections=null;trinityVectors=trinityNode=null;trinityEpoch++;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeGenericTwo(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id), example=by('genericExample'),editor=by('source'),profile=by('executionProfile'),run=by('run'),task=by('task'),consoleBox=by('console'),inspect=by('inspectToggle'),start=by('inspectStart'),mode=by('inspectMode'),code=by('inspectCode');
    const before=editor.value;
    const wait=async(f,l)=>{for(let i=0;i<240;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+task.textContent);};
    by('clear').click();example.click();
    await wait(()=>!example.disabled&&editor.value.includes('first<A,B>'),'real checked example load');
    if(profile.value!=='typed'||consoleBox.textContent.includes('▶ Запуск')||before===editor.value)throw Error('Example must open distinct typed tab without execution');
    run.click();await wait(()=>!run.disabled&&task.textContent==='ГОТОВО','explicit typed example run');
    if(!Array.from(consoleBox.querySelectorAll('.log-out')).some(e=>e.textContent==='42'))throw Error('Example did not actually return 42');
    inspect.click();mode.value='ir';mode.dispatchEvent(new Event('change',{bubbles:true}));start.click();
    await wait(()=>!start.disabled&&code.textContent.includes('first__genesis_bool_bool'),'generic IR preview');
    for(const n of ['bool_bool','bool_i64','i64_bool','i64_i64'])if(!code.textContent.includes('fn first__genesis_'+n))throw Error('Missing specialization '+n);
    inspect.click();
  })()`);
  console.log('Generic example: explicit two independent int/bool parameters, 4 actual specializations, VM42');
}
async function smokeMarkerExample(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),example=by('markerExample'),editor=by('source'),profile=by('executionProfile'),run=by('run'),check=by('check'),task=by('task'),consoleBox=by('console'),inspect=by('inspectToggle'),start=by('inspectStart'),mode=by('inspectMode'),code=by('inspectCode');
    const before=editor.value;
    const wait=async(f,l)=>{for(let i=0;i<240;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+task.textContent);};
    by('clear').click();example.click();
    await wait(()=>!example.disabled&&editor.value.includes('trait Numeric'),'real marker example load');
    if(profile.value!=='typed'||consoleBox.textContent.includes('▶ Запуск')||before===editor.value)throw Error('Marker example must open checked draft without execution');
    run.click();await wait(()=>!run.disabled&&task.textContent==='ГОТОВО','explicit marker example run');
    if(!Array.from(consoleBox.querySelectorAll('.log-out')).some(e=>e.textContent==='42'))throw Error('Marker example did not return 42');
    inspect.click();mode.value='ir';mode.dispatchEvent(new Event('change',{bubbles:true}));start.click();
    await wait(()=>!start.disabled&&code.textContent.includes('fn first ')&&code.textContent.includes('i64 x:i64 y:bool'),'marker IR preview');
    if(code.textContent.includes('trait Numeric')||code.textContent.includes('impl Numeric'))throw Error('Marker obligations were not erased after check');
    inspect.click();
    // Only the test buffer is modified; the packaged example stays intact.
    editor.value=editor.value.replace('impl Numeric for int {}','impl Numeric for bool {}');editor.dispatchEvent(new Event('input',{bubbles:true}));
    by('clear').click();check.click();await wait(()=>!check.disabled&&task.textContent==='ОШИБКА','invalid marker specialization refused');
    if(consoleBox.querySelector('.log-ok'))throw Error('Unsatisfied marker incorrectly accepted');
  })()`);
  console.log('Marker example: empty direct scalar obligations checked, VM42, lowered specialization, missing marker implementation refused');
}
async function smokeStaticTraitExample(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),example=by('traitExample'),editor=by('source'),profile=by('executionProfile'),run=by('run'),check=by('check'),task=by('task'),consoleBox=by('console'),inspect=by('inspectToggle'),start=by('inspectStart'),mode=by('inspectMode'),code=by('inspectCode');
    const before=editor.value;
    const wait=async(f,l)=>{for(let i=0;i<240;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+task.textContent);};
    by('clear').click();example.click();
    await wait(()=>!example.disabled&&editor.value.includes('trait Score'),'real static trait example load');
    if(profile.value!=='typed'||consoleBox.textContent.includes('▶ Запуск')||before===editor.value)throw Error('Trait example must open checked draft without execution');
    run.click();await wait(()=>!run.disabled&&task.textContent==='ГОТОВО','explicit static trait example run');
    if(!Array.from(consoleBox.querySelectorAll('.log-out')).some(e=>e.textContent==='42'))throw Error('Static trait example did not return 42');
    inspect.click();mode.value='ir';mode.dispatchEvent(new Event('change',{bubbles:true}));start.click();
    await wait(()=>!start.disabled&&code.textContent.includes('fn __genesis_trait_Score_bool_calc'),'static trait IR preview');
    if(!code.textContent.includes('fn __genesis_trait_Score_i64_calc')||code.textContent.includes('trait Score'))throw Error('Static dispatch did not lower to concrete functions');
    inspect.click();
    editor.value=editor.value.replace('Score::int::calc(','Score::auto::calc(');editor.dispatchEvent(new Event('input',{bubbles:true}));
    by('clear').click();check.click();await wait(()=>!check.disabled&&task.textContent==='ОШИБКА','implicit static trait dispatch refused');
    if(consoleBox.querySelector('.log-ok'))throw Error('Unsupported automatic dispatch accepted');
  })()`);
  console.log('Static trait example: explicit Bool/i64 implementations, VM42, two concrete functions, auto dispatch refused');
}
async function smokeTwoTraitExample(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),example=by('twoTraitExample'),editor=by('source'),profile=by('executionProfile'),run=by('run'),check=by('check'),task=by('task'),consoleBox=by('console'),inspect=by('inspectToggle'),start=by('inspectStart'),mode=by('inspectMode'),code=by('inspectCode');
    const before=editor.value;
    const wait=async(f,l)=>{for(let i=0;i<240;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+task.textContent);};
    by('clear').click();example.click();
    await wait(()=>!example.disabled&&editor.value.includes('trait Duo'),'real two-method trait example load');
    if(profile.value!=='typed'||consoleBox.textContent.includes('▶ Запуск')||before===editor.value)throw Error('Two-method trait example must open checked draft without execution');
    run.click();await wait(()=>!run.disabled&&task.textContent==='ГОТОВО','explicit two-method trait example run');
    if(!Array.from(consoleBox.querySelectorAll('.log-out')).some(e=>e.textContent==='42'))throw Error('Two-method trait example did not return 42');
    inspect.click();mode.value='ir';mode.dispatchEvent(new Event('change',{bubbles:true}));start.click();
    await wait(()=>!start.disabled&&code.textContent.includes('fn __genesis_trait_Duo_bool_pick'),'two-method trait IR preview');
    for(const n of ['bool_pick','bool_score','i64_pick','i64_score'])if(!code.textContent.includes('fn __genesis_trait_Duo_'+n))throw Error('Missing concrete method '+n);
    inspect.click();
    editor.value=editor.value.replace('return a;','return Duo::int::score(a,b);');editor.dispatchEvent(new Event('input',{bubbles:true}));
    by('clear').click();check.click();await wait(()=>!check.disabled&&task.textContent==='ОШИБКА','cross-method cycle refused');
    if(consoleBox.querySelector('.log-ok'))throw Error('Recursive cross-method cycle accepted');
  })()`);
  console.log('Two-method trait example: explicit Bool/i64 implementations, VM42, four concrete methods, cyclic dispatch refused');
}
async function smokeOptionResultExample(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),example=by('optionResultExample'),editor=by('source'),profile=by('executionProfile'),run=by('run'),check=by('check'),task=by('task'),consoleBox=by('console'),inspect=by('inspectToggle'),start=by('inspectStart'),mode=by('inspectMode'),code=by('inspectCode');
    const before=editor.value;
    const wait=async(f,l)=>{for(let i=0;i<240;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+task.textContent);};
    by('clear').click();example.click();await wait(()=>!example.disabled&&editor.value.includes('mut Option<int>')&&editor.value.includes('mut Result<int,int>'),'local standard sum example load');
    if(profile.value!=='typed'||consoleBox.textContent.includes('▶ Запуск')||before===editor.value)throw Error('Option/Result example must open checked draft without execution');
    run.click();await wait(()=>!run.disabled&&task.textContent==='ГОТОВО','explicit Option/Result VM run');
    if(!Array.from(consoleBox.querySelectorAll('.log-out')).some(e=>e.textContent==='42'))throw Error('Option/Result example did not return 42');
    inspect.click();mode.value='ir';mode.dispatchEvent(new Event('change',{bubbles:true}));start.click();
    await wait(()=>!start.disabled&&code.textContent.includes('fn genesis_join_1_1'),'Option/Result lowered IR preview');
    if(!code.textContent.includes('fn option_value')||!code.textContent.includes('fn result_value')||code.textContent.includes('Option<int>')||code.textContent.includes('Result<int,int>'))throw Error('Local sums must lower to scalar IR');
    inspect.click();editor.value=editor.value.replace('Option::None => { return 0; }','');editor.dispatchEvent(new Event('input',{bubbles:true}));
    by('clear').click();check.click();await wait(()=>!check.disabled&&task.textContent==='ОШИБКА','nonexhaustive Option match rejected');
    if(consoleBox.querySelector('.log-ok'))throw Error('Nonexhaustive match accepted');
  })()`);
  console.log('Option/Result example: bounded local int/bool standard sum, VM42, scalar IR joins, nonexhaustive match rejected; no ABI');
}
async function smokeShieldSlots(){
  const program='int helper(int n){return n+2;} int main(){int x=40;return helper(x);}';
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),editor=by('source'),toggle=by('shieldToggle'),panel=by('shieldPanel'),
      check=by('shieldCheck'),run=by('shieldRun'),fuel=by('shieldFuel'),slots=by('shieldSlots'),results=by('shieldResults'),status=by('shieldStatus');
    const set=(el,value)=>{el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));};
    const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,50));}throw Error(label+': '+status.textContent);};
    const values=()=>Array.from(results.querySelectorAll('.shield-row code')).map(x=>x.textContent);
    set(editor,${JSON.stringify(program)});toggle.click();if(panel.hidden||results.textContent)throw Error('Shield ran on open');
    set(fuel,'100');set(slots,'20');if(results.textContent)throw Error('Shield ran on input');
    check.click();await wait(()=>!check.disabled&&status.className==='ok','Shield static slots');
    if(!status.textContent.includes('Код не запускался')||values()[1]!=='9 / 100'||values()[2]!=='4 / 20'||values().length!==6)throw Error('Static slot report mismatch');
    run.click();await wait(()=>!run.disabled&&status.className==='ok','Explicit bounded VM run');
    if(status.textContent!=='VM вернула: 42'||values().slice(-3).join(',')!=='9,4,42')throw Error('VM peak/return mismatch');
    set(slots,'1');if(results.textContent)throw Error('Stale slots result');
    run.click();await wait(()=>!run.disabled&&status.className==='error','Slot refusal');
    if(!status.textContent.includes('4 > 1')||results.textContent)throw Error('Slot refusal mismatch');
    set(slots,'20');set(fuel,'1');check.click();await wait(()=>!check.disabled&&status.className==='error','Fuel refusal');
    if(!status.textContent.includes('9 > 1')||results.textContent)throw Error('Fuel refusal mismatch');
    set(fuel,'100');set(editor,'int main(){return 1/0;}');run.click();
    await wait(()=>!run.disabled&&status.textContent==='VM trap: division_by_zero','Actual bounded trap');
    if(values().at(-1)!=='division_by_zero')throw Error('Trap report mismatch');
    toggle.click();if(!panel.hidden||results.textContent)throw Error('Shield retained closed results');
    set(editor,${JSON.stringify(SAMPLE)});await window.studio.dirty(false);
  })()`);
}
async function smokeSentinelViewer(){
  const temp=await pickerFixtureDir('studio-sentinel-viewer-');
  const good=path.join(temp,'recorded-sentinel.json'),bad=path.join(temp,'invalid-sentinel.json');
  try{
    const fixture=await fs.readFile(path.join(__dirname,'fixtures','sentinel-l4-report.json'));
    const sha=createHash('sha256').update(fixture).digest('hex');
    if(sha!=='25dbfc4dd79c73d5f62000d234e2c41db9ee76d1d20cd4e2c48465716dea168b')throw Error('Recorded Sentinel fixture changed');
    await fs.writeFile(good,fixture,{flag:'wx'});
    await fs.writeFile(bad,fixture.toString('utf8').replace('"certified": false','"certified": true'),{flag:'wx'});
    smokeSentinelSelections=[{canceled:false,filePaths:[good]},{canceled:false,filePaths:[bad]},{canceled:true}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),toggle=by('sentinelToggle'),pick=by('sentinelPick'),panel=by('sentinelPanel'),
        status=by('sentinelStatus'),summary=by('sentinelSummary'),raw=by('sentinelRaw'),editor=by('source'),before=editor.value;
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,50));}throw Error(label+': '+status.textContent);};
      toggle.click();if(panel.hidden||summary.textContent||raw.textContent||pick.disabled)throw Error('Sentinel loaded without picker');
      pick.click();await wait(()=>!pick.disabled&&summary.querySelectorAll('.sentinel-row').length===6,'Actual Sentinel receipt');
      const rows=Array.from(summary.querySelectorAll('.sentinel-row strong')).map(n=>n.textContent);
      const expected=['L1 · В файле: VERIFIED','L2 · В файле: UNSUPPORTED','L3 · В файле: UNSUPPORTED',
        'L4 · В файле: VERIFIED','L5 · В файле: UNSUPPORTED','Shield · В файле: VERIFIED'];
      if(JSON.stringify(rows)!==JSON.stringify(expected)||!summary.textContent.includes(${JSON.stringify(sha)})||
         !status.textContent.includes('НЕ проверены')||raw.textContent!==${JSON.stringify(fixture.toString('utf8'))}||raw.children.length||editor.value!==before)
        throw Error('Imported receipt display mismatch');
      pick.click();await wait(()=>!pick.disabled&&status.textContent.includes('Не удалось'),'Invalid receipt refused');
      if(summary.textContent||raw.textContent)throw Error('Old report remained after refusal');
      pick.click();await wait(()=>!pick.disabled&&status.textContent==='Выбор отменён.','Cancel receipt');
      toggle.click();if(!panel.hidden||summary.textContent||raw.textContent||editor.value!==before)throw Error('Viewer retained state or edited buffer');
    })()`);
    if(!(await fs.readFile(good)).equals(fixture))throw Error('Viewer changed report');
  }finally{smokeSentinelSelections=null;await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeEditorIndent(){
  await win.webContents.executeJavaScript(`(async()=>{
    const editor=document.querySelector('#source');
    const before=${JSON.stringify('int main(){\n// 🌌\nreturn 42;\n}')},after=${JSON.stringify('int main(){\n    // 🌌\n    return 42;\n}')};
    editor.value=before;editor.dispatchEvent(new Event('input',{bubbles:true}));editor.focus();
    const a=before.indexOf('//'),b=before.lastIndexOf('}');editor.setSelectionRange(a,b,'backward');
    const key=shift=>editor.dispatchEvent(new KeyboardEvent('keydown',{key:'Tab',shiftKey:shift,bubbles:true,cancelable:true}));
    key(false);
    if(editor.value!==after||editor.selectionStart!==a||editor.selectionEnd!==b+8||editor.selectionDirection!=='backward')
      throw Error('Indent multiline selection mismatch');
    key(true);
    if(editor.value!==before||editor.selectionStart!==a||editor.selectionEnd!==b||editor.selectionDirection!=='backward')
      throw Error('Unindent multiline selection mismatch');
    if(!document.execCommand('undo')||editor.value!==after)throw Error('Undo did not restore one indentation transaction');
    if(!document.execCommand('undo')||editor.value!==before)throw Error('Undo did not restore original selection text');
    editor.setSelectionRange(a,a);key(false);
    if(editor.value!==before.slice(0,a)+'    '+before.slice(a)||editor.selectionStart!==a+4)throw Error('Single caret indent mismatch');
    key(true);if(editor.value!==before||editor.selectionStart!==a)throw Error('Single caret unindent mismatch');
    editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
  })()`);
}
async function smokeBracketNav(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),editor=by('source'),status=by('bracketStatus'),button=by('bracketNav');
    const text=${JSON.stringify('// 🌌 [comment]\nint main(){ /* } */ if((x[2])){return 42;} }')};
    const set=value=>{editor.value=value;editor.dispatchEvent(new Event('input',{bubbles:true}));};
    const selected=(a,b)=>editor.selectionStart===a&&editor.selectionEnd===b;
    set(text);const a=text.indexOf('{'),b=text.lastIndexOf('}');editor.setSelectionRange(a,a);
    editor.dispatchEvent(new KeyboardEvent('keydown',{code:'KeyM',ctrlKey:true,shiftKey:true,bubbles:true,cancelable:true}));
    if(!selected(b,b+1)||status.textContent!=='Парная скобка выделена')throw Error('Outer bracket selection failed');
    button.click();if(!selected(a,a+1)||editor.value!==text)throw Error('Reverse bracket selection failed');
    const c=text.indexOf('[2]');editor.setSelectionRange(c,c);button.click();
    if(!selected(c+2,c+3))throw Error('Inner bracket selection failed');
    const comment=text.indexOf('[comment]');editor.setSelectionRange(comment,comment);button.click();
    if(!selected(comment,comment)||!status.textContent.includes('не найдена'))throw Error('Comment bracket incorrectly navigated');
    set('([)]');editor.setSelectionRange(0,0);button.click();
    if(!selected(0,0)||!status.textContent.includes('не найдена'))throw Error('Mismatched bracket navigated');
    set(${JSON.stringify(SAMPLE)});if(status.textContent)throw Error('Stale bracket status');
    await window.studio.dirty(false);
  })()`);
}
async function smokeEditorGoto(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),editor=by('source'),input=by('gotoInput'),bar=by('gotoBar'),status=by('gotoStatus');
    const text='// 🌌 alpha\\nint main(){\\n    int answer=42;\\n    return answer;\\n}';
    const set=value=>{editor.value=value;editor.dispatchEvent(new Event('input',{bubbles:true}));};
    const key=(target,key,extra={})=>target.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...extra}));
    set(text);editor.setSelectionRange(0,0);key(editor,'g',{code:'KeyG',ctrlKey:true});
    if(bar.hidden||document.activeElement!==input)throw Error('Goto did not open');
    input.value='1:5';key(input,'Enter');
    if(!bar.hidden||editor.selectionStart!==5||editor.selectionEnd!==5||editor.value!==text)throw Error('Goto Unicode coordinate incorrect');
    by('gotoToggle').click();input.value='99:1';by('gotoSubmit').click();
    if(bar.hidden||!status.textContent.includes('вне файла')||editor.selectionStart!==5)throw Error('Goto accepted invalid coordinate');
    input.value='4:12';by('gotoSubmit').click();
    const expected=text.indexOf('answer;');
    if(!bar.hidden||editor.selectionStart!==expected||editor.value!==text)throw Error('Goto line and column incorrect');
    await new Promise(r=>setTimeout(r,50));
    if(by('position').textContent!=='Стр 4 : 12')throw Error('Goto footer coordinate incorrect');
    by('gotoToggle').click();set('int main(){return 0;}');if(!bar.hidden)throw Error('Goto stale buffer retained');
    set(${JSON.stringify(SAMPLE)});await window.studio.dirty(false);
  })()`);
}
async function smokeEditorFind(){
  await win.webContents.executeJavaScript(`(async()=>{
    const by=id=>document.getElementById(id),editor=by('source'),input=by('findInput');
    const bar=by('findBar'),count=by('findCount'),next=by('findNext'),prev=by('findPrevious');
    const text='// 🌌 literal [ ].\\nint main(){return 42;}// [ ]';
    const set=value=>{editor.value=value;editor.dispatchEvent(new Event('input',{bubbles:true}));};
    const query=value=>{input.value=value;input.dispatchEvent(new Event('input',{bubbles:true}));};
    const key=(target,key,extra={})=>target.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...extra}));
    const selected=(start,end)=>editor.selectionStart===start&&editor.selectionEnd===end;
    const a=text.indexOf('[ ]'),b=text.lastIndexOf('[ ]');
    set(text);editor.setSelectionRange(0,0);
    key(editor,'f',{code:'KeyF',ctrlKey:true});
    if(bar.hidden||document.activeElement!==input)throw Error('Find shortcut did not open');
    query('[ ]');if(count.textContent!=='Найдено: 2'||next.disabled||prev.disabled)throw Error('Find literal count failed');
    key(input,'Enter');if(!selected(a,a+3)||count.textContent!=='1 из 2')throw Error('Find first Unicode offset failed');
    next.click();if(!selected(b,b+3)||count.textContent!=='2 из 2')throw Error('Find second Unicode offset failed');
    next.click();if(!selected(a,a+3))throw Error('Find forward wrap failed');
    prev.click();if(!selected(b,b+3)||editor.value!==text)throw Error('Find reverse wrap or source modified');
    set('int main(){return 1;}');if(count.textContent!=='Нет совпадений'||!next.disabled||!prev.disabled)throw Error('Find retained stale offsets');
    set(text);query('🌌');next.click();const unicode=text.indexOf('🌌');
    if(!selected(unicode,unicode+2))throw Error('Find supplementary character failed');
    key(editor,'Escape');if(!bar.hidden||document.activeElement!==editor)throw Error('Find close/focus failed');
    set(${JSON.stringify(SAMPLE)});await window.studio.dirty(false);
  })()`);
}
async function smokeTimeMachine(){
  const program='int helper(int n){return n+2;} int main(){int x=40;return helper(x);}';
  const trap='int main(){return 1/0;}';
  const long='int main(){mut int x=0;'+'x=x+1;'.repeat(180)+'return x;}';
  // Independent expected records come from the actual pinned compiler,
  // not from synthetic renderer state or an invented replay engine.
  const expected=await recordTypedTimeline(genesisBin,program),trapped=await recordTypedTimeline(genesisBin,trap),truncated=await recordTypedTimeline(genesisBin,long);
  if(!expected.ok||expected.report.value?.int!=='42'||!trapped.ok||trapped.report.trap?.kind!=='division_by_zero'||
     !truncated.ok||truncated.report.trace.length!==512||truncated.report.trace_truncated!==true)throw Error('Actual trace fixtures unavailable');
  await win.webContents.executeJavaScript(`(async()=>{
    const editor=document.querySelector('#source'),toggle=document.querySelector('#timeToggle'),panel=document.querySelector('#timePanel');
    const start=document.querySelector('#timeStart'),first=document.querySelector('#timeFirst'),back=document.querySelector('#timeBack');
    const next=document.querySelector('#timeNext'),last=document.querySelector('#timeLast'),pos=document.querySelector('#timePosition');
    const status=document.querySelector('#timeStatus'),summary=document.querySelector('#timeSummary');
    const event=document.querySelector('#timeEvent'),stack=document.querySelector('#timeStack'),locals=document.querySelector('#timeLocals');
    const set=text=>{editor.value=text;editor.dispatchEvent(new Event('input',{bubbles:true}));};
    const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
    const report=${JSON.stringify(expected.report)},program=${JSON.stringify(program)};
    set(program);toggle.click();if(panel.hidden||!next.disabled||event.textContent)throw Error('Time Machine ran on open');
    start.click();await wait(()=>!start.disabled&&status.className==='ok','Trace recording');
    const fmt=v=>Object.hasOwn(v,'int')?'i64: '+v.int:'bool: '+String(v.bool);
    const vec=v=>v.length?v.map((x,i)=>i+': '+fmt(x)).join('\\n'):'[пусто]';
    function assertSnapshot(index){
      const e=report.trace[index];
      if(pos.textContent!==(index+1)+' / '+report.trace.length||
         !event.textContent.startsWith(e.function+' · pc '+e.pc+' · '+e.phase+' · '+e.op)||
         stack.textContent!==vec(e.stack)||locals.textContent!==vec(e.locals)||editor.value!==program)
         throw Error('Snapshot differs from real VM event '+index);
    }
    for(let i=0;i<report.trace.length;i++){assertSnapshot(i);if(i+1<report.trace.length)next.click();}
    if(!next.disabled||!last.disabled)throw Error('Invented future snapshot');
    for(let i=report.trace.length-2;i>=0;i--){back.click();assertSnapshot(i);}
    if(!back.disabled||!first.disabled)throw Error('Invented earlier snapshot');
    last.click();assertSnapshot(report.trace.length-1);first.click();assertSnapshot(0);
    set(${JSON.stringify(trap)});if(event.textContent||!back.disabled||!next.disabled)throw Error('Stale trace retained after edit');
    start.click();await wait(()=>!start.disabled&&status.className==='error'&&summary.textContent.includes('division_by_zero'),'Trap recording');
    last.click();if(!event.textContent.includes('before · Div')||!next.disabled)throw Error('Trap snapshot missing');
    set(${JSON.stringify(long)});start.click();await wait(()=>!start.disabled&&summary.textContent.includes('ОБРЕЗАНО'),'Truncated trace');
    last.click();if(pos.textContent!=='512 / 512'||!next.disabled||!last.disabled)throw Error('Truncated boundary incorrect');
    toggle.click();if(!panel.hidden||event.textContent||summary.textContent)throw Error('Closing retained trace');
    set(${JSON.stringify(SAMPLE)});await window.studio.dirty(false);
  })()`);
}
async function smokeVerifyPinnedProject(){
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-pin-smoke-'));
  const sha=text=>createHash('sha256').update(text,'utf8').digest('hex');
  try{
    const manifest='DURPROJECT 2\nname pin-demo\nversion 0.1.0\nprofile typed\nentry main.dur\n';
    const source='int main(){return 42;}\n';
    const ir='DURIR 8 i64-bool-checked\nfn main 18 20 i64\nconst 42\nret\nend\n';
    const lock='DURLOCK 2\nprofile typed\nmanifest '+sha(manifest)+'\nsource '+sha(source)+'\nir '+sha(ir)+'\n';
    const pin=sha(lock),files=[['dur.project',manifest],['main.dur',source],['dur.lock',lock],['project.durir',ir]];
    for(const [name,text] of files)await fs.writeFile(path.join(temp,name),text,{flag:'wx'});
    smokeSelections=[{canceled:false,filePaths:[temp]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const toggle=document.querySelector('#dpmToggle'),profile=document.querySelector('#dpmProfile'),pick=document.querySelector('#dpmPick');
      const pin=document.querySelector('#dpmPin'),budget=document.querySelector('#dpmBudget'),verify=document.querySelector('#dpmVerify');
      const status=document.querySelector('#dpmStatus'),results=document.querySelector('#dpmResults');
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
      const value=(input,text)=>{input.value=text;input.dispatchEvent(new Event('input',{bubbles:true}));};
      const expected=${JSON.stringify(pin)};
      toggle.click();profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
      pick.click();await wait(()=>!pick.disabled&&!pin.disabled,'Pin picker');
      if(pin.value||budget.value||!verify.disabled)throw Error('Implicit trust pin or budget');
      value(pin,'0'.repeat(64));value(budget,'2');verify.click();
      await wait(()=>!verify.disabled&&status.className==='error','Wrong independent pin');
      if(results.textContent)throw Error('Wrong pin exposed report');
      value(pin,expected);value(budget,'1');verify.click();
      await wait(()=>!verify.disabled&&status.className==='error','Insufficient budget');
      if(results.textContent)throw Error('Low budget exposed report');
      value(budget,'2');verify.click();await wait(()=>!verify.disabled&&status.className==='ok','Pinned verification');
      const values=Array.from(results.querySelectorAll('.dpm-verify-value')).map(n=>n.textContent);
      if(JSON.stringify(values)!==JSON.stringify([expected,${JSON.stringify(sha(ir))},'main','2','2','1','1','0'])||
         !status.textContent.includes('Код не запускался'))throw Error('Verified report fields mismatch');
      value(budget,'3');if(results.textContent||status.className==='ok')throw Error('Pin change retained result');
      value(budget,'2');
    })()`);
    for(const [name,text] of files)if(await fs.readFile(path.join(temp,name),'utf8')!==text)throw Error('Verify mutated fixture');
    if((await fs.readdir(temp)).sort().join(',')!==files.map(x=>x[0]).sort().join(','))throw Error('Verify wrote files');
    await fs.writeFile(path.join(temp,'project.durir'),ir.replace('42','41'));
    await win.webContents.executeJavaScript(`(async()=>{
      const verify=document.querySelector('#dpmVerify'),status=document.querySelector('#dpmStatus'),results=document.querySelector('#dpmResults');
      verify.click();
      for(let i=0;i<200;i++){if(!verify.disabled&&status.className==='error'){if(results.textContent)throw Error('Tampered artifact report exposed');document.querySelector('#dpmToggle').click();return;}await new Promise(r=>setTimeout(r,100));}
      throw Error('Tampered artifact was not rejected');
    })()`);
    if(smokeSelections.length)throw Error('Pin picker sequence incomplete');
    for(const [name,text] of files)if(await fs.readFile(path.join(temp,name),'utf8')!==(name==='project.durir'?ir.replace('42','41'):text))throw Error('Verify mutated tampered fixture');
  }finally{smokeSelections=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeCreateProjectLock(){
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-lock-smoke-'));
  const sha=text=>createHash('sha256').update(text,'utf8').digest('hex');
  const originals=[];
  async function fixture(name,version){
    const folder=path.join(temp,name);await fs.mkdir(folder,{mode:0o700});
    const manifest='DURPROJECT '+version+'\nname '+name+'\nversion 0.1.0\nprofile typed\nentry main.dur\n'+(version===3?'module alpha.dur\n':'');
    const files=[['dur.project',manifest],['main.dur',version===3?'int main(){return answer();}\n':'int main(){return 42;}\n']];
    if(version===3)files.push(['alpha.dur','int answer(){return 42;}\n']);
    for(const [name,text] of files){const file=path.join(folder,name);await fs.writeFile(file,text,{flag:'wx'});originals.push([file,text]);}
    return folder;
  }
  try{
    const v2=await fixture('lock-v2',2),v3=await fixture('lock-v3',3);
    smokeSelections=[{canceled:false,filePaths:[v2]},{canceled:false,filePaths:[v3]}];
    smokeLockConfirmations=[0,1,1];
    await win.webContents.executeJavaScript(`(async()=>{
      const editor=document.querySelector('#source');
      editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=document.querySelector('#dpmToggle'),profile=document.querySelector('#dpmProfile');
      const pick=document.querySelector('#dpmPick'),create=document.querySelector('#dpmCreateLock'),inventory=document.querySelector('#dpmInventory');
      const status=document.querySelector('#dpmStatus'),selected=document.querySelector('#dpmSelected');
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
      toggle.click();profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
      if(!create.disabled)throw Error('Legacy lock creation allowed');
      profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
      pick.click();await wait(()=>!create.disabled&&selected.textContent==='lock-v2','Lock picker');
      await window.studio.dirty(true);
      const refused=await window.studio.createProjectLock('typed');
      if(refused.ok||refused.status!=='error')throw Error('Dirty lock request not refused');
      await window.studio.dirty(false);
      create.click();await wait(()=>!create.disabled&&status.textContent==='Создание отменено.','Cancel lock');
    })()`);
    if(await fs.lstat(path.join(v2,'dur.lock')).catch(e=>{if(e.code==='ENOENT')return null;throw e;}))throw Error('Cancelled lock was created');
    await win.webContents.executeJavaScript(`(async()=>{
      const create=document.querySelector('#dpmCreateLock'),inventory=document.querySelector('#dpmInventory');
      const status=document.querySelector('#dpmStatus');
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
      create.click();await wait(()=>!create.disabled&&status.className==='ok'&&status.textContent.includes('dur.lock создан'),'Create lock V2');
      inventory.click();await wait(()=>!inventory.disabled&&status.className==='ok'&&status.textContent.includes('DURPROJECT 2'),'Actual V2 inventory');
    })()`);
    const oldLock=await fs.readFile(path.join(v2,'dur.lock'),'utf8');
    await win.webContents.executeJavaScript(`(async()=>{
      const create=document.querySelector('#dpmCreateLock'),inventory=document.querySelector('#dpmInventory');
      const pick=document.querySelector('#dpmPick'),status=document.querySelector('#dpmStatus'),selected=document.querySelector('#dpmSelected');
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
      create.click();await wait(()=>!create.disabled&&status.className==='error'&&status.textContent.includes('уже существует'),'Existing lock refusal');
      pick.click();await wait(()=>!create.disabled&&selected.textContent==='lock-v3','Lock V3 picker');
      create.click();await wait(()=>!create.disabled&&status.className==='ok'&&status.textContent.includes('dur.lock создан'),'Create lock V3');
      inventory.click();await wait(()=>!inventory.disabled&&status.className==='ok'&&status.textContent.includes('DURPROJECT 3'),'Actual V3 inventory');
      document.querySelector('#dpmToggle').click();
    })()`);
    if(smokeSelections.length||smokeLockConfirmations.length)throw Error('Lock smoke sequence incomplete');
    if(await fs.readFile(path.join(v2,'dur.lock'),'utf8')!==oldLock)throw Error('Lock overwrite');
    for(const [folder,version,expectedFiles] of [[v2,2,'dur.lock,dur.project,main.dur'],[v3,3,'alpha.dur,dur.lock,dur.project,main.dur']]){
      const report=await runProjectInventory(genesisBin,await fs.realpath(folder));
      if(!report.ok||report.report.manifest_format!==version||report.report.lock_sha256!==sha(await fs.readFile(path.join(folder,'dur.lock'),'utf8')))throw Error('Lock hash mismatch');
      if((await fs.readdir(folder)).sort().join(',')!==expectedFiles)throw Error('Lock creation wrote unexpected files');
    }
    for(const [file,text] of originals)if(await fs.readFile(file,'utf8')!==text)throw Error('Lock creation changed source');
  }finally{smokeSelections=null;smokeLockConfirmations=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeProjectMorph(){
  const temp=await pickerFixtureDir('dur-morph-project-smoke-'),src=path.join(temp,'project'),out=path.join(temp,'exports');
  try{await fs.mkdir(src);await fs.mkdir(out);
    await fs.writeFile(path.join(src,'dur.project'),'DURPROJECT 3\nname project-morph\nversion 1.0.0\nprofile typed\nentry main.dur\nmodule util.dur\n');
    await fs.writeFile(path.join(src,'main.dur'),'int main(){return square(6)+6;}\n');await fs.writeFile(path.join(src,'util.dur'),'int square(int x){return x*x;}\n');
    const {execFileSync}=require('node:child_process');for(const mode of ['lock','build'])execFileSync(genesisBin,['typed','project',mode,src],{timeout:10000,windowsHide:true});
    const pin=createHash('sha256').update(await fs.readFile(path.join(src,'dur.lock'))).digest('hex');
    const originals=await Promise.all((await fs.readdir(src)).map(async file=>[file,await fs.readFile(path.join(src,file))]));
    const tampered=path.join(temp,'tampered');execFileSync(genesisBin,['typed','project','convert',src,'--to','rust','--lock-sha256',pin,'--into',tampered],{timeout:10000,windowsHide:true});await fs.appendFile(path.join(tampered,'README.md'),'edited');const changed=await fs.readFile(path.join(tampered,'README.md'));
    smokeMorphVerifySelections=[{canceled:false,filePaths:[path.join(out,'native-rust')]},{canceled:false,filePaths:[tampered]},{canceled:false,filePaths:[path.join(out,'native-rust')]},{canceled:true,filePaths:[]},{canceled:false,filePaths:[path.join(out,'native-go')]},{canceled:false,filePaths:[path.join(out,'native-python')]},{canceled:false,filePaths:[path.join(out,'native-js')]},{canceled:false,filePaths:[path.join(out,'native-ts')]},{canceled:false,filePaths:[path.join(out,'native-cpp')]},{canceled:false,filePaths:[path.join(out,'native-kotlin')]}];
    smokeSelections=[{canceled:false,filePaths:[src]}];smokeMorphParents=Array.from({length:13},()=>({canceled:false,filePaths:[out]}));
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),editor=by('source');editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPick'),button=by('dpmMorphExport'),controls=by('dpmMorphControls'),pin=by('dpmPin'),target=by('dpmMorphTarget'),name=by('dpmMorphName'),status=by('dpmStatus'),results=by('dpmResults');
      const change=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();change(profile,'legacy','change');if(!controls.hidden||!button.disabled)throw Error('Legacy project Morph available');
      change(profile,'typed','change');pick.click();await wait(()=>!pick.disabled&&by('dpmSelected').textContent==='project','Morph pick');controls.open=true;
      if(!button.disabled||results.textContent)throw Error('Morph ran on picker');
      change(pin,'0'.repeat(64));change(name,'bad');button.click();await wait(()=>!button.disabled&&status.className==='error','Morph bad pin');
      change(pin,${JSON.stringify(pin)});change(name,'native-c');button.click();await wait(()=>!button.disabled&&status.className==='ok','Morph C');
      if(!results.textContent.includes('dur_project.h')||!results.textContent.includes('util.dur')||!results.textContent.includes('Без запуска'))throw Error('Morph C provenance');
      change(target,'rust','change');change(name,'native-rust');button.click();await wait(()=>!button.disabled&&status.className==='ok','Morph Rust');
      if(!results.textContent.includes('Cargo.toml')||!results.textContent.includes('source.durir'))throw Error('Morph Rust provenance');
      const verifyMorph=by('dpmMorphVerify');if(verifyMorph.disabled)throw Error('Morph verification unavailable');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение'),'Morph verify original');
      if(!results.textContent.includes('morph.json')||!results.textContent.includes('Только чтение')||!results.textContent.includes('Не доказательство'))throw Error('Morph verification receipt missing');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='error','Morph verify edited');if(results.textContent)throw Error('Morph verification stale receipt');
      change(pin,'0'.repeat(64));verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='error','Morph verify wrong pin');if(results.textContent)throw Error('Morph wrong pin stale receipt');
      change(pin,${JSON.stringify(pin)});verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.textContent.includes('отменена'),'Morph verify cancel');
      change(target,'go','change');change(name,'native-go');button.click();await wait(()=>!button.disabled&&status.className==='ok'&&status.textContent.includes('Go'),'Morph Go');
      if(!results.textContent.includes('go.mod')||!results.textContent.includes('dur_runtime.go')||!results.textContent.includes('unit_01_util_durunit.go'))throw Error('Morph Go provenance');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение · Go'),'Morph verify Go');
      if(!results.textContent.includes('go.mod')||!results.textContent.includes('dur_runtime.go')||!results.textContent.includes('Только чтение'))throw Error('Morph Go verification receipt missing');
      change(target,'python','change');change(name,'native-python');button.click();await wait(()=>!button.disabled&&status.className==='ok'&&status.textContent.includes('Python'),'Morph Python');
      if(!results.textContent.includes('dur_project_link.py')||!results.textContent.includes('dur_runtime.py')||!results.textContent.includes('unit_01_util.py')||!results.textContent.includes('Без запуска'))throw Error('Morph Python provenance');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение · Python'),'Morph verify Python');
      if(!results.textContent.includes('dur_entry.py')||!results.textContent.includes('dur_project_link.py')||!results.textContent.includes('Только чтение'))throw Error('Morph Python verification receipt missing');
      change(target,'javascript','change');change(name,'native-js');button.click();await wait(()=>!button.disabled&&status.className==='ok'&&status.textContent.includes('JavaScript'),'Morph JS');
      if(!results.textContent.includes('dur_project_link.mjs')||!results.textContent.includes('dur_runtime.mjs')||!results.textContent.includes('unit_01_util.mjs')||!results.textContent.includes('Без запуска'))throw Error('Morph JS provenance');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение · JavaScript'),'Morph verify JS');
      if(!results.textContent.includes('dur_entry.mjs')||!results.textContent.includes('Только чтение'))throw Error('Morph JS verified receipt missing');
      button.click();await wait(()=>!button.disabled&&status.className==='error','Morph JS no clobber');if(results.textContent)throw Error('Morph JS retained stale output');
      change(target,'typescript','change');change(name,'native-ts');button.click();await wait(()=>!button.disabled&&status.className==='ok'&&status.textContent.includes('TypeScript'),'Morph TS');
      if(!results.textContent.includes('dur_project_link.mts')||!results.textContent.includes('dur_runtime.mts')||!results.textContent.includes('unit_01_util.mts')||!results.textContent.includes('Без запуска'))throw Error('Morph TS provenance');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение · TypeScript'),'Morph verify TS');
      if(!results.textContent.includes('dur_entry.mts')||!results.textContent.includes('Только чтение'))throw Error('Morph TS verified receipt missing');
      button.click();await wait(()=>!button.disabled&&status.className==='error','Morph TS no clobber');if(results.textContent)throw Error('Morph TS retained stale output');
      change(target,'cpp','change');change(name,'native-cpp');button.click();await wait(()=>!button.disabled&&status.className==='ok'&&status.textContent.includes('C++17'),'Morph C++');
      if(!results.textContent.includes('dur_project.hpp')||!results.textContent.includes('Makefile')||!results.textContent.includes('unit_01_util.cpp')||!results.textContent.includes('Без запуска'))throw Error('Morph C++ provenance');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение · C++17'),'Morph verify C++');
      if(!results.textContent.includes('dur_entry.cpp')||!results.textContent.includes('Только чтение'))throw Error('Morph C++ verified receipt missing');
      button.click();await wait(()=>!button.disabled&&status.className==='error','Morph C++ no clobber');if(results.textContent)throw Error('Morph C++ retained stale output');
      change(target,'kotlin','change');change(name,'native-kotlin');button.click();await wait(()=>!button.disabled&&status.className==='ok'&&status.textContent.includes('Kotlin/JVM'),'Morph Kotlin');
      if(!results.textContent.includes('DurProgram.kt')||!results.textContent.includes('unit_01_util.kt')||!results.textContent.includes('Без запуска'))throw Error('Morph Kotlin provenance');
      verifyMorph.click();await wait(()=>!verifyMorph.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение · Kotlin/JVM'),'Morph verify Kotlin');
      if(!results.textContent.includes('DurProgram.kt')||!results.textContent.includes('Только чтение')||!results.textContent.includes('Не доказательство'))throw Error('Morph Kotlin verified receipt missing');
      button.click();await wait(()=>!button.disabled&&status.className==='error','Morph Kotlin no clobber');if(results.textContent)throw Error('Morph Kotlin retained stale output');



      toggle.click();
    })()`);
    if(smokeSelections.length||smokeMorphParents.length||smokeMorphVerifySelections.length||(await fs.readdir(out)).sort().join(',')!=='native-c,native-cpp,native-go,native-js,native-kotlin,native-python,native-rust,native-ts')throw Error('Project Morph created unexpected folder');
    for(const [file,bytes] of originals)if(!(await fs.readFile(path.join(src,file))).equals(bytes))throw Error('Project Morph modified input');
    if(!(await fs.readFile(path.join(tampered,'README.md'))).equals(changed))throw Error('Morph verification modified edited file');
    console.log('Project Morph verify: exact Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin contents and manifest; edited/wrong pin refused; cancellation; read-only');
    console.log('Project Morph: pinned C11/Rust/Go/Python/JavaScript/TypeScript/C++17/Kotlin multi-source exports, source and output digests, wrong pin denied, no execution');
  }finally{smokeSelections=null;smokeMorphParents=null;smokeMorphVerifySelections=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeDependencies(){
  const temp=await pickerFixtureDir('dur-deps-smoke-'),src=path.join(temp,'app'),pkg=path.join(temp,'pkg'),reg=path.join(temp,'registry');
  try{await fs.mkdir(reg);const {execFileSync}=require('node:child_process'),cli=(...args)=>execFileSync(genesisBin,args,{timeout:10000,windowsHide:true,encoding:'utf8'}),hash=b=>createHash('sha256').update(b).digest('hex');
    async function create(folder,name){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),'DURPROJECT 2\nname '+name+'\nversion 1.0.0\nprofile typed\nentry main.dur\n');await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
    const pin=await create(src,'app'),pkgLock=await create(pkg,'pkg');cli('typed','project','build',pkg);cli('typed','project','pack',pkg,'--lock-sha256',pkgLock,'--budget','100');const raw=await fs.readFile(path.join(pkg,'project.durpkg')),pkgPin=hash(raw),row='pkg 1.0.0 '+pkgPin;await fs.writeFile(path.join(reg,pkgPin+'.durpkg'),raw);
    // Existing independently pinned audit fixture; GUI plan itself never writes it.
    const deps='DURDEPS 1\nproject-lock '+pin+'\npackage '+row+'\n',depsPin=hash(deps);await fs.writeFile(path.join(src,'dur.deps'),deps);
    const original=await Promise.all((await fs.readdir(src)).map(async file=>[file,await fs.readFile(path.join(src,file))]));
    smokeSelections=[{canceled:false,filePaths:[src]}];smokeDependencyRegistries=[{canceled:false,filePaths:[reg]},{canceled:false,filePaths:[reg]},{canceled:false,filePaths:[reg]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),editor=by('source');editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPick'),plan=by('dpmDepsPlan'),audit=by('dpmDepsAudit'),controls=by('dpmDepsControls'),pin=by('dpmPin'),budget=by('dpmBudget'),rows=by('dpmDepsRows'),depsPin=by('dpmDepsPin'),status=by('dpmStatus'),results=by('dpmResults');
      const change=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();change(profile,'legacy','change');if(!controls.hidden||!plan.disabled||!audit.disabled)throw Error('Legacy dependencies enabled');
      change(profile,'typed','change');pick.click();await wait(()=>!pick.disabled&&by('dpmSelected').textContent==='app','deps project');controls.open=true;
      if(!plan.disabled||!audit.disabled||results.textContent)throw Error('Dependency action ran automatically');change(pin,${JSON.stringify(pin)});change(budget,'100');change(rows,${JSON.stringify(row)});plan.click();await wait(()=>!plan.disabled&&status.className==='ok','deps plan');
      if(!results.textContent.includes('DURDEPS 1')||!results.textContent.includes('pkg 1.0.0')||depsPin.value!=='')throw Error('Plan preview missing or auto-pin');
      change(depsPin,${JSON.stringify(depsPin)});audit.click();await wait(()=>!audit.disabled&&status.className==='ok'&&status.textContent.includes('Список проверен'),'deps audit');
      if(!results.textContent.includes('IR8:')||!results.textContent.includes('Без связывания')||!results.textContent.includes(${JSON.stringify(pkgPin)}))throw Error('Audit receipt missing');
      change(depsPin,'0'.repeat(64));audit.click();await wait(()=>!audit.disabled&&status.className==='error','deps wrong pin');if(results.textContent)throw Error('Stale dependency receipt');
      change(depsPin,${JSON.stringify(depsPin)});audit.click();await wait(()=>!audit.disabled&&status.textContent.includes('отменена'),'deps cancel');toggle.click();
    })()`);
    if(smokeSelections.length||smokeDependencyRegistries.length)throw Error('Dependency chooser sequence incomplete');for(const [file,bytes] of original)if(!(await fs.readFile(path.join(src,file))).equals(bytes))throw Error('Dependency actions modified files');if(!(await fs.readFile(path.join(reg,pkgPin+'.durpkg'))).equals(raw))throw Error('Dependency actions modified package');
    console.log('DPM dependencies: real local plan and audit, no auto-pin, wrong pin denied and cancel, no writes/linking/execution');
  }finally{smokeSelections=null;smokeDependencyRegistries=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeDependencyIntent(){
  const temp=await pickerFixtureDir('dur-deps-intent-smoke-'),src=path.join(temp,'app'),reg=path.join(temp,'registry'),next=path.join(src,'dur.deps.next');
  try{
    await fs.mkdir(reg);const {execFileSync}=require('node:child_process'),cli=(...args)=>execFileSync(genesisBin,args,{timeout:10000,windowsHide:true,encoding:'utf8'}),hash=b=>createHash('sha256').update(b).digest('hex');
    async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),'DURPROJECT 2\nname '+name+'\nversion '+v+'\nprofile typed\nentry main.dur\n');await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
    async function pack(folder,v){const lock=await create(folder,'pkg',v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),p=hash(raw);await fs.writeFile(path.join(reg,p+'.durpkg'),raw);return [v,p,raw];}
    const pin=await create(src,'app','1.0.0'),old=await pack(path.join(temp,'old'),'1.0.0'),updated=await pack(path.join(temp,'new'),'2.0.0');
    const deps='DURDEPS 1\nproject-lock '+pin+'\npackage pkg '+old[0]+' '+old[1]+'\n',depsPin=hash(deps),input='pkg '+old[0]+' '+old[1]+' '+updated[0]+' '+updated[1],proposed='DURDEPS 1\nproject-lock '+pin+'\npackage pkg '+updated[0]+' '+updated[1]+'\n';
    await fs.writeFile(path.join(src,'dur.deps'),deps);const original=await Promise.all((await fs.readdir(src)).map(async file=>[file,await fs.readFile(path.join(src,file))]));
    smokeSelections=[{canceled:false,filePaths:[src]}];smokeDependencyRegistries=[...Array.from({length:5},()=>({canceled:false,filePaths:[reg]})),{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),editor=by('source');editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPick'),plan=by('dpmIntentPlan'),stage=by('dpmIntentStage'),controls=by('dpmDepsControls'),pin=by('dpmPin'),budget=by('dpmBudget'),action=by('dpmIntentAction'),tuple=by('dpmIntentTuple'),depsPin=by('dpmDepsPin'),status=by('dpmStatus'),results=by('dpmResults');
      const change=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();change(profile,'legacy','change');if(!controls.hidden||!plan.disabled||!stage.disabled)throw Error('Legacy intent enabled');
      change(profile,'typed','change');pick.click();await wait(()=>!pick.disabled&&by('dpmSelected').textContent==='app','intent project');controls.open=true;by('dpmIntentControls').open=true;
      if(!plan.disabled||!stage.disabled||results.textContent)throw Error('Intent auto execution');change(pin,${JSON.stringify(pin)});change(budget,'100');change(depsPin,${JSON.stringify(depsPin)});change(action,'update','change');change(tuple,${JSON.stringify(input)});
      if(!stage.disabled)throw Error('Stage enabled before review');if(plan.disabled)throw Error('Intent plan unexpectedly disabled before review: '+status.textContent);plan.click();await wait(()=>!plan.disabled&&!stage.disabled&&status.className==='ok','intent plan');
      if(!results.textContent.includes(${JSON.stringify(proposed)})||!results.textContent.includes('Только чтение'))throw Error('Intent plan missing');change(tuple,'bad');if(!plan.disabled||!stage.disabled||results.textContent)throw Error('Stale intent retained');
      change(tuple,${JSON.stringify(input)});plan.click();await wait(()=>!stage.disabled&&status.className==='ok','intent replan');stage.click();await wait(()=>!plan.disabled&&status.className==='ok'&&status.textContent.includes('dur.deps.next создан'),'intent stage');
      if(!stage.disabled||!results.textContent.includes('Без замены dur.deps')||!results.textContent.includes(${JSON.stringify(hash(proposed))}))throw Error('Intent stage receipt missing');
      plan.click();await wait(()=>!stage.disabled&&status.className==='ok','intent plan with existing candidate');stage.click();await wait(()=>!plan.disabled&&status.className==='error','intent no clobber');if(results.textContent||!stage.disabled)throw Error('Stale intent after failure');
      change(depsPin,${JSON.stringify(depsPin)});plan.click();await wait(()=>!plan.disabled&&status.textContent.includes('отменена'),'intent cancel');if(results.textContent||!stage.disabled)throw Error('Intent stale on cancel');toggle.click();
    })()`);
    if(smokeSelections.length||smokeDependencyRegistries.length)throw Error('Intent chooser sequence incomplete');
    for(const [file,bytes] of original)if(!(await fs.readFile(path.join(src,file))).equals(bytes))throw Error('Intent modified active project');
    if(await fs.readFile(next,'utf8')!==proposed||JSON.stringify((await fs.readdir(src)).sort())!==JSON.stringify([...original.map(x=>x[0]),'dur.deps.next'].sort()))throw Error('Intent staging wrong content or extra files');
    for(const [,p,raw] of [old,updated])if(!(await fs.readFile(path.join(reg,p+'.durpkg'))).equals(raw))throw Error('Intent modified registry');
    console.log('DPM intent: actual read-only update plan, explicit reviewed no-clobber dur.deps.next, active bytes unchanged, stale input and cancel');
  }finally{smokeSelections=null;smokeDependencyRegistries=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeDependencyActivation(){
  const temp=await pickerFixtureDir('dur-deps-activate-smoke-'),src=path.join(temp,'app'),reg=path.join(temp,'registry'),dest=path.join(temp,'activated');
  try{
    await fs.mkdir(reg);const {execFileSync}=require('node:child_process'),cli=(...args)=>execFileSync(genesisBin,args,{timeout:10000,windowsHide:true,encoding:'utf8'}),hash=b=>createHash('sha256').update(b).digest('hex');
    async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),'DURPROJECT 2\nname '+name+'\nversion '+v+'\nprofile typed\nentry main.dur\n');await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
    async function pack(folder,v){const lock=await create(folder,'pkg',v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),p=hash(raw);await fs.writeFile(path.join(reg,p+'.durpkg'),raw);return [v,p,raw];}
    const pin=await create(src,'app','1.0.0'),old=await pack(path.join(temp,'old'),'1.0.0'),updated=await pack(path.join(temp,'new'),'2.0.0');
    const deps='DURDEPS 1\nproject-lock '+pin+'\npackage pkg '+old[0]+' '+old[1]+'\n',depsPin=hash(deps),candidate=deps.replace(old[0]+' '+old[1],updated[0]+' '+updated[1]),candidatePin=hash(candidate);
    await fs.writeFile(path.join(src,'dur.deps'),deps);cli('typed','project','deps-edit-lock',src,'--lock-sha256',pin,'--deps-sha256',depsPin,'--registry',reg,'--budget','100','--update','pkg',old[0],old[1],updated[0],updated[1]);
    if(await fs.readFile(path.join(src,'dur.deps.next'),'utf8')!==candidate)throw Error('Activation fixture candidate wrong');
    await fs.writeFile(path.join(src,'project.durir'),'stale artifact must regenerate');await fs.writeFile(path.join(src,'unrelated'),'do not copy');
    const original=await Promise.all((await fs.readdir(src)).map(async file=>[file,await fs.readFile(path.join(src,file))]));
    smokeSelections=[{canceled:false,filePaths:[src]}];smokeDependencyRegistries=Array.from({length:8},()=>({canceled:false,filePaths:[reg]}));smokeActivationParents=[{canceled:false,filePaths:[temp]},{canceled:false,filePaths:[temp]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),editor=by('source');editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPick'),review=by('dpmActivationReview'),activate=by('dpmActivationRun'),controls=by('dpmDepsControls'),pin=by('dpmPin'),budget=by('dpmBudget'),candidate=by('dpmActivationPin'),name=by('dpmActivationName'),depsPin=by('dpmDepsPin'),status=by('dpmStatus'),results=by('dpmResults'),tabs=by('tabs').textContent,original=editor.value;
      const change=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();change(profile,'legacy','change');if(!controls.hidden||!review.disabled||!activate.disabled)throw Error('Legacy activation enabled');
      change(profile,'typed','change');pick.click();await wait(()=>!pick.disabled&&by('dpmSelected').textContent==='app','activation project');controls.open=true;by('dpmActivationControls').open=true;
      if(!review.disabled||!activate.disabled||results.textContent)throw Error('Activation auto execution');change(pin,${JSON.stringify(pin)});change(budget,'100');change(depsPin,${JSON.stringify(depsPin)});change(name,'activated');change(candidate,'0'.repeat(64));
      review.click();await wait(()=>!review.disabled&&status.className==='error','wrong independent candidate pin');if(!activate.disabled||results.textContent)throw Error('Wrong candidate authorized');
      change(candidate,${JSON.stringify(candidatePin)});if(!activate.disabled||review.disabled)throw Error('Activation before current review');review.click();await wait(()=>!activate.disabled&&status.className==='ok','actual review');
      if(!results.textContent.includes(${JSON.stringify(candidate)})||!results.textContent.includes('Только чтение'))throw Error('Activation review missing');
      change(name,'different');if(!activate.disabled||results.textContent)throw Error('Stale activation authorized');change(name,'activated');review.click();await wait(()=>!activate.disabled&&status.className==='ok','re-review');
      activate.click();await wait(()=>!review.disabled&&status.className==='ok'&&status.textContent.includes('Новый проект создан'),'new project created');if(!activate.disabled||!results.textContent.includes('IR заново построен')||!results.textContent.includes(${JSON.stringify(candidatePin)}))throw Error('Activation receipt missing');
      review.click();await wait(()=>!activate.disabled&&status.className==='ok','repeat review');activate.click();await wait(()=>!review.disabled&&status.className==='error','existing target refused');if(!activate.disabled||results.textContent)throw Error('Stale activation report');
      // A fresh review uses the seventh registry pick, its activate asks an eighth
      // registry choice and a parent cancellation; no new directory is written.
      change(name,'cancelled');review.click();await wait(()=>!activate.disabled&&status.className==='ok','cancel review');activate.click();await wait(()=>!review.disabled&&status.textContent.includes('отменена'),'activation cancel');
      if(editor.value!==original||by('tabs').textContent!==tabs||results.textContent||!activate.disabled)throw Error('Activation modified editor or stale receipt');toggle.click();
    })()`);
    if(smokeSelections.length||smokeDependencyRegistries.length||smokeActivationParents.length)throw Error('Activation chooser sequence incomplete');
    for(const [file,bytes] of original)if(!(await fs.readFile(path.join(src,file))).equals(bytes))throw Error('Activation modified source project');
    if(JSON.stringify((await fs.readdir(dest)).sort())!==JSON.stringify(['dur.deps','dur.lock','dur.project','main.dur','project.durir'])||await fs.readFile(path.join(dest,'dur.deps'),'utf8')!==candidate||await fs.readFile(path.join(dest,'project.durir'),'utf8')==='stale artifact must regenerate')throw Error('Activation output mismatch');
    for(const [,p,raw] of [old,updated])if(!(await fs.readFile(path.join(reg,p+'.durpkg'))).equals(raw))throw Error('Activation modified registry');
    try{await fs.lstat(path.join(temp,'cancelled'));throw Error('Cancel created project');}catch(e){if(e.code!=='ENOENT')throw e;}
    console.log('DPM activation: actual independent candidate review and new-project-only clone, IR regenerated, original/registry/editor unchanged, wrong pin/clobber/cancel refused');
  }finally{smokeSelections=null;smokeDependencyRegistries=null;smokeActivationParents=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeDependencyResolver(){
  const temp=await pickerFixtureDir('dur-deps-resolver-smoke-'),src=path.join(temp,'app'),reg=path.join(temp,'registry');
  try{
    await fs.mkdir(reg);const {execFileSync}=require('node:child_process'),cli=(...args)=>execFileSync(genesisBin,args,{timeout:10000,windowsHide:true,encoding:'utf8'}),hash=b=>createHash('sha256').update(b).digest('hex');
    async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),'DURPROJECT 2\nname '+name+'\nversion '+v+'\nprofile typed\nentry main.dur\n');await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
    async function pack(folder,v){const lock=await create(folder,'pkg',v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),p=hash(raw);await fs.writeFile(path.join(reg,p+'.durpkg'),raw);return [v,p,raw];}
    const pin=await create(src,'app','1.0.0'),v9=await pack(path.join(temp,'v9'),'1.2.9'),v10=await pack(path.join(temp,'v10'),'1.2.10'),high=await pack(path.join(temp,'high'),'1.10.0');
    const catalog='DURREGISTRY 1\n'+[v9,v10,high].map(([v,p])=>'package pkg '+v+' '+p+'\n').join(''),catalogPin=hash(catalog),proposed='DURDEPS 1\nproject-lock '+pin+'\npackage pkg '+high[0]+' '+high[1]+'\n';
    await fs.writeFile(path.join(src,'dur.deps'),'old active list untouched');await fs.writeFile(path.join(src,'dur.deps.next'),'old staged file untouched');
    const original=await Promise.all((await fs.readdir(src)).map(async file=>[file,await fs.readFile(path.join(src,file))]));
    smokeSelections=[{canceled:false,filePaths:[src]}];smokeDependencyRegistries=[...Array.from({length:3},()=>({canceled:false,filePaths:[reg]})),{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),editor=by('source');editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPick'),catalog=by('dpmResolverCatalog'),run=by('dpmResolverRun'),controls=by('dpmDepsControls'),pin=by('dpmPin'),budget=by('dpmBudget'),catalogPin=by('dpmResolverPin'),rows=by('dpmResolverRows'),status=by('dpmStatus'),results=by('dpmResults'),tabs=by('tabs').textContent,original=editor.value;
      const change=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();change(profile,'legacy','change');if(!controls.hidden||!catalog.disabled||!run.disabled)throw Error('Legacy resolver enabled');
      change(profile,'typed','change');pick.click();await wait(()=>!pick.disabled&&by('dpmSelected').textContent==='app','resolver project');controls.open=true;by('dpmResolverControls').open=true;
      if(!catalog.disabled||!run.disabled||results.textContent)throw Error('Resolver auto execution');change(pin,${JSON.stringify(pin)});change(budget,'100');catalog.click();await wait(()=>!catalog.disabled&&status.className==='ok','catalog observed');
      if(catalogPin.value!==''||!run.disabled||!results.textContent.includes(${JSON.stringify(catalog)})||!results.textContent.includes('не независимый pin'))throw Error('Catalog auto authority or missing');
      change(catalogPin,'0'.repeat(64));change(rows,'pkg >=1.0.0,<2.0.0');run.click();await wait(()=>!run.disabled&&status.className==='error','wrong independent catalog pin');if(results.textContent)throw Error('Stale catalog output');
      change(catalogPin,${JSON.stringify(catalogPin)});run.click();await wait(()=>!run.disabled&&status.className==='ok','numeric plan');
      if(!results.textContent.includes(${JSON.stringify(proposed)})||!results.textContent.includes('Не публикует и не активирует'))throw Error('Numeric selection or plan scope missing');
      change(rows,'pkg =1.2.10');if(results.textContent)throw Error('Stale resolver plan');run.click();await wait(()=>!run.disabled&&status.textContent.includes('отменена'),'resolver cancel');if(editor.value!==original||by('tabs').textContent!==tabs||results.textContent)throw Error('Resolver changed editor or retained stale output');toggle.click();
    })()`);
    if(smokeSelections.length||smokeDependencyRegistries.length)throw Error('Resolver chooser sequence incomplete');
    for(const [file,bytes] of original)if(!(await fs.readFile(path.join(src,file))).equals(bytes))throw Error('Resolver modified active or staged project');
    if(JSON.stringify((await fs.readdir(src)).sort())!==JSON.stringify(original.map(x=>x[0]).sort()))throw Error('Resolver wrote files');
    for(const [,p,raw] of [v9,v10,high])if(!(await fs.readFile(path.join(reg,p+'.durpkg'))).equals(raw))throw Error('Resolver changed registry');
    console.log('DPM resolver: actual unsigned catalog, independent pin, greatest numeric release 1.10.0, plan only; active/staged/editor/registry unchanged, wrong pin/cancel refused');
  }finally{smokeSelections=null;smokeDependencyRegistries=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeDependencyGraph(){
  const temp=await pickerFixtureDir('dur-deps-graph-smoke-'),src=path.join(temp,'app'),reg=path.join(temp,'registry'),graphFile=path.join(temp,'graph.drg');
  try{
    await fs.mkdir(reg);const {execFileSync}=require('node:child_process'),cli=(...args)=>execFileSync(genesisBin,args,{timeout:10000,windowsHide:true,encoding:'utf8'}),hash=b=>createHash('sha256').update(b).digest('hex');
    async function create(folder,name,v){await fs.mkdir(folder);await fs.writeFile(path.join(folder,'dur.project'),'DURPROJECT 2\nname '+name+'\nversion '+v+'\nprofile typed\nentry main.dur\n');await fs.writeFile(path.join(folder,'main.dur'),'int main(){return 42;}\n');cli('typed','project','lock',folder);return hash(await fs.readFile(path.join(folder,'dur.lock')));}
    async function pack(folder,name,v){const lock=await create(folder,name,v);cli('typed','project','build',folder);cli('typed','project','pack',folder,'--lock-sha256',lock,'--budget','100');const raw=await fs.readFile(path.join(folder,'project.durpkg')),p=hash(raw);await fs.writeFile(path.join(reg,p+'.durpkg'),raw);return [name,v,p,raw];}
    const pin=await create(src,'app','1.0.0'),helper=await pack(path.join(temp,'helper'),'helper','1.0.0'),low=await pack(path.join(temp,'low'),'pkg','1.2.0'),high=await pack(path.join(temp,'high'),'pkg','1.10.0');
    const all=[helper,low,high],catalog='DURREGISTRY 1\n'+all.map(([n,v,p])=>'package '+n+' '+v+' '+p+'\n').join(''),catalogPin=hash(catalog),graph='DURGRAPH 1\ncatalog '+catalogPin+'\n'+all.map(x=>x[2]).sort().map(p=>'node '+p+'\n'+(p===low[2]?'require helper =1.0.0\n':p===high[2]?'require helper =2.0.0\n':'')).join(''),graphPin=hash(graph);
    await fs.writeFile(graphFile,graph);const expected='DURGRAPHLOCK 1\nproject-lock '+pin+'\ncatalog '+catalogPin+'\ngraph '+graphPin+'\nroot pkg >=1.0.0,<2.0.0\npackage helper 1.0.0 '+helper[2]+'\npackage pkg 1.2.0 '+low[2]+'\nedge pkg helper =1.0.0\norder helper\norder pkg\n';
    await fs.writeFile(path.join(src,'dur.deps'),'old active list untouched');await fs.writeFile(path.join(src,'dur.deps.next'),'old staged file untouched');
    const original=await Promise.all((await fs.readdir(src)).map(async file=>[file,await fs.readFile(path.join(src,file))]));
    smokeSelections=[{canceled:false,filePaths:[src]}];smokeDependencyRegistries=Array.from({length:8},()=>({canceled:false,filePaths:[reg]}));smokeDependencyGraphs=[...Array.from({length:7},()=>({canceled:false,filePaths:[graphFile]})),{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),editor=by('source');editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPick'),run=by('dpmGraphRun'),lock=by('dpmGraphLock'),verify=by('dpmGraphVerify'),lockPin=by('dpmGraphLockPin'),controls=by('dpmDepsControls'),pin=by('dpmPin'),budget=by('dpmBudget'),catalogPin=by('dpmResolverPin'),graphPin=by('dpmGraphPin'),rows=by('dpmResolverRows'),status=by('dpmStatus'),results=by('dpmResults'),tabs=by('tabs').textContent,original=editor.value;
      const change=(e,v,event='input')=>{e.value=v;e.dispatchEvent(new Event(event,{bubbles:true}));};const wait=async(f,l)=>{for(let i=0;i<300;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();change(profile,'legacy','change');if(!controls.hidden||!run.disabled)throw Error('Legacy graph enabled');
      change(profile,'typed','change');pick.click();await wait(()=>!pick.disabled&&by('dpmSelected').textContent==='app','graph project');controls.open=true;by('dpmResolverControls').open=true;by('dpmGraphControls').open=true;
      if(!run.disabled||!lock.disabled||!verify.disabled||results.textContent)throw Error('Graph auto execution');change(pin,${JSON.stringify(pin)});change(budget,'100');change(catalogPin,${JSON.stringify(catalogPin)});change(rows,'pkg >=1.0.0,<2.0.0');if(!run.disabled)throw Error('Graph independent pin missing');
      change(graphPin,'0'.repeat(64));run.click();await wait(()=>!run.disabled&&status.className==='error','wrong independent graph pin');if(results.textContent)throw Error('Stale graph output');
      change(graphPin,${JSON.stringify(graphPin)});run.click();await wait(()=>!run.disabled&&status.className==='ok','graph plan');
      if(!results.textContent.includes(${JSON.stringify(expected)})||!results.textContent.includes('Без установки'))throw Error('Graph plan/order/scope missing');
      if(lock.disabled||!verify.disabled||lockPin.value!=='')throw Error('Graph lock not gated by review or independent pin');
      lock.click();await wait(()=>!run.disabled&&status.className==='ok'&&status.textContent.includes('создан'),'Graph lock created');
      if(!lock.disabled||!verify.disabled||lockPin.value!==''||!results.textContent.includes('Активный dur.deps'))throw Error('Graph lock publication scope');
      change(lockPin,'0'.repeat(64));verify.click();await wait(()=>!verify.disabled&&status.className==='error','Graph lock wrong independent pin');if(results.textContent)throw Error('Stale lock result');
      change(lockPin,${JSON.stringify(hash(expected))});verify.click();await wait(()=>!verify.disabled&&status.className==='ok'&&status.textContent.includes('Точное совпадение'),'Graph lock verified');
      if(!results.textContent.includes('Без записи файлов')||!results.textContent.includes(${JSON.stringify(expected)}))throw Error('Verified graph lock scope');
      run.click();await wait(()=>!run.disabled&&status.className==='ok','Graph plan reviewed again');lock.click();await wait(()=>!run.disabled&&status.className==='error','Existing graph lock refused');if(results.textContent)throw Error('No-clobber stale result');
      change(rows,'pkg =1.2.0');if(results.textContent)throw Error('Stale graph plan');run.click();await wait(()=>!run.disabled&&status.textContent.includes('отменена'),'graph cancel');if(editor.value!==original||by('tabs').textContent!==tabs||results.textContent)throw Error('Graph changed editor or retained stale output');toggle.click();
    })()`);
    if(smokeSelections.length||smokeDependencyRegistries.length||smokeDependencyGraphs.length)throw Error('Graph chooser sequence incomplete');
    for(const [file,bytes] of original)if(!(await fs.readFile(path.join(src,file))).equals(bytes))throw Error('Graph modified active or staged project');
    if(JSON.stringify((await fs.readdir(src)).sort())!==JSON.stringify([...original.map(x=>x[0]),'dur.graphlock'].sort())||(await fs.readFile(graphFile,'utf8'))!==graph||(await fs.readFile(path.join(src,'dur.graphlock'),'utf8'))!==expected)throw Error('Graph wrote files');
    for(const [,,p,raw] of all)if(!(await fs.readFile(path.join(reg,p+'.durpkg'))).equals(raw))throw Error('Graph changed registry');
    console.log('DPM graph: actual independently pinned catalog and graph; bounded fallback to pkg1.2.0, transitive helper first; reviewed separate no-clobber graph lock, independent full canonical recheck, wrong pins/cancel refused; active/project source/registry inputs unchanged');
  }finally{smokeSelections=null;smokeDependencyRegistries=null;smokeDependencyGraphs=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}

async function smokeProjectFormat(){
  const temp=await pickerFixtureDir('dur-format-smoke-'),original=[];
  const clean=path.join(temp,'fmt-clean'),needed=path.join(temp,'fmt-needed');
  async function put(folder,name,text){const file=path.join(folder,name);await fs.writeFile(file,text,{flag:'wx',mode:0o600});original.push([file,text]);}
  try{
    await fs.mkdir(clean);await fs.mkdir(needed);
    const manifest=name=>'DURPROJECT 2\nname '+name+'\nversion 1.0.0\nprofile typed\nentry main.dur\n';
    await put(clean,'dur.project',manifest('fmt-clean'));await put(clean,'main.dur','int main() {\n    return undefined_name;\n}\n');
    await put(needed,'dur.project',manifest('fmt-needed'));await put(needed,'main.dur','  int main() {\n\treturn 42;   \n    }\n');await put(needed,'dur.lock','stale lock ignored');
    smokeSelections=[{canceled:false,filePaths:[clean]},{canceled:false,filePaths:[needed]},{canceled:true,filePaths:[]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const by=id=>document.getElementById(id),editor=by('source');editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=by('dpmToggle'),profile=by('dpmProfile'),pick=by('dpmPick'),format=by('dpmFormat'),selected=by('dpmSelected'),status=by('dpmStatus'),results=by('dpmResults');
      const choose=v=>{profile.value=v;profile.dispatchEvent(new Event('change',{bubbles:true}));};
      const wait=async(f,l)=>{for(let i=0;i<200;i++){if(f())return;await new Promise(r=>setTimeout(r,50));}throw Error(l+' '+status.textContent);};
      toggle.click();choose('legacy');if(!format.disabled)throw Error('Legacy format enabled');
      choose('typed');pick.click();await wait(()=>!format.disabled&&selected.textContent==='fmt-clean','format picker');
      if(results.textContent)throw Error('Format ran on selection');format.click();await wait(()=>!format.disabled&&status.className==='ok','format clean');
      if(!status.textContent.includes('Формат чист')||!results.textContent.includes('main.dur')||!results.textContent.includes('Без lock'))throw Error('Format clean lexical-only report missing');
      pick.click();await wait(()=>!format.disabled&&selected.textContent==='fmt-needed','format dirty picker');
      format.click();await wait(()=>!format.disabled&&status.className==='error','format needed');
      if(!status.textContent.includes('Требуется форматирование')||!results.textContent.includes('main.dur')||!results.textContent.includes('Без lock'))throw Error('Format needed report missing');
      pick.click();await wait(()=>format.disabled&&!pick.disabled&&selected.textContent==='Проект не выбран','format cancel');
      if(results.textContent)throw Error('Format stale receipt retained');toggle.click();
    })()`);
    if(smokeSelections.length)throw Error('Format picker sequence incomplete');
    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Format check modified project bytes');
    if((await fs.readdir(clean)).sort().join(',')!=='dur.project,main.dur'||(await fs.readdir(needed)).sort().join(',')!=='dur.lock,dur.project,main.dur')throw Error('Format check wrote project files');
    console.log('DPM fmt-check: no lock required; clean layout with unresolved identifier; formatting needed; stale lock untouched; no writes');
  }finally{smokeSelections=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
async function smokeProjectInventory(){
  const temp=await fs.mkdtemp(path.join(os.tmpdir(),'dur-studio-inventory-smoke-'));
  const sha=text=>createHash('sha256').update(text,'utf8').digest('hex');
  const original=[],folders=[];
  async function makeFixture(name,version,files,ir,stale=false){
    const folder=path.join(temp,name);await fs.mkdir(folder,{mode:0o700});
    const manifest='DURPROJECT '+version+'\nname '+name+'\nversion 0.1.0\nprofile typed\nentry '+files[0][0]+'\n'+
      (version===3?files.slice(1).map(([file])=>'module '+file+'\n').join(''):'');
    const lock='DURLOCK '+version+'\nprofile typed\nmanifest '+sha(manifest)+'\n'+
      files.map(([file,text])=>'source '+(version===3?file+' ':'')+sha(text)+'\n').join('')+'ir '+sha(ir)+'\n';
    const contents=[['dur.project',manifest],['dur.lock',lock],...files.map(([file,text],i)=>[file,stale&&i===1?text.replace('42','41'):text])];
    for(const [file,text] of contents){
      const target=path.join(folder,file);await fs.writeFile(target,text,{flag:'wx',mode:0o600});original.push([target,text]);
    }
    folders.push([folder,contents.map(x=>x[0]).sort().join(',')]);
    return {folder,expected:{version,sources:files.map(([file,text])=>({file,sha256:sha(text)})),digests:[sha(manifest),sha(ir),sha(lock)],texts:files.map(x=>x[1])}};
  }
  try{
    const files=[['main.dur','int main(){return answer();}\n'],['alpha.dur','int answer(){return 42;}\n'],['beta.dur','int test_ok(){return 0;}\n']];
    const ir='DURIR 8 i64-bool-checked\nfn answer 50 52 i64\nconst 42\nret\nend\nfn main 18 26 i64\ncall 0\nret\nend\nfn test_ok 77 78 i64\nconst 0\nret\nend\n';
    const multi=await makeFixture('inventory-v3',3,files,ir);
    const single=await makeFixture('inventory-v2',2,[['main.dur','int main(){return 42;}\n']],
      'DURIR 8 i64-bool-checked\nfn main 18 20 i64\nconst 42\nret\nend\n');
    const stale=await makeFixture('inventory-stale',3,files,ir,true);
    const previewStale=await makeFixture('preview-stale',3,files,ir);
    smokeSelections=[...([multi,single,stale].map(item=>({canceled:false,filePaths:[item.folder]}))),{canceled:true,filePaths:[]}];
    const expected=[multi.expected,single.expected];
    await win.webContents.executeJavaScript(`(async()=>{
      const editor=document.querySelector('#source');
      editor.value=${JSON.stringify(SAMPLE)};editor.dispatchEvent(new Event('input',{bubbles:true}));await window.studio.dirty(false);
      const toggle=document.querySelector('#dpmToggle'),panel=document.querySelector('#dpmPanel'),profile=document.querySelector('#dpmProfile');
      const pick=document.querySelector('#dpmPick'),inventory=document.querySelector('#dpmInventory'),status=document.querySelector('#dpmStatus');
      const selected=document.querySelector('#dpmSelected'),results=document.querySelector('#dpmResults');
      const expected=${JSON.stringify(expected)};
      if(!toggle||!panel||!profile||!pick||!inventory||!status||!selected||!results)throw Error('DPM inventory UI missing');
      const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
      const choose=value=>{profile.value=value;profile.dispatchEvent(new Event('change',{bubbles:true}));};
      const rows=()=>Array.from(results.querySelectorAll('.dpm-inventory-source'));
      toggle.click();choose('legacy');if(!inventory.disabled)throw Error('Legacy inventory should be disabled');
      choose('typed');
      for(const [i,name] of ['inventory-v3','inventory-v2'].entries()){
        pick.click();await wait(()=>!inventory.disabled&&selected.textContent===name,'Inventory picker');
        if(rows().length)throw Error('Selection itself ran inventory');
        inventory.click();await wait(()=>!inventory.disabled&&status.className==='ok','Lock inventory');
        if(!status.textContent.includes('DURPROJECT '+expected[i].version)||rows().length!==expected[i].sources.length)
          throw Error('Inventory format/count mismatch');
        for(const [j,row] of rows().entries()){
          if(!row.querySelector('.dpm-inventory-file').textContent.endsWith(expected[i].sources[j].file)||
             row.querySelector('.dpm-inventory-hash').textContent!==expected[i].sources[j].sha256)throw Error('Source digest/order mismatch');
        }
        const digests=Array.from(results.querySelectorAll('.dpm-inventory-digest code')).map(el=>el.textContent);
        if(JSON.stringify(digests)!==JSON.stringify(expected[i].digests))throw Error('Lock/manifest/IR digest mismatch');
        const editorSnapshot=editor.value,tabs=document.querySelector('#tabs').textContent;
        const buttons=Array.from(results.querySelectorAll('.dpm-preview-button'));
        if(buttons.length!==expected[i].sources.length)throw Error('Source preview controls absent');
        for(const [j,button] of buttons.entries()){
          button.click();await wait(()=>!button.disabled&&status.className==='ok'&&
            status.textContent.includes(expected[i].sources[j].file),'Verified source preview');
          const source=results.querySelector('.dpm-source-preview-text');
          if(source?.textContent!==expected[i].texts[j]||
             !results.querySelector('.dpm-source-preview-title')?.textContent.includes('SHA-256 совпадает'))
            throw Error('Read-only source preview mismatch');
          if(editor.value!==editorSnapshot||document.querySelector('#tabs').textContent!==tabs)
            throw Error('Source preview changed editor');
          const compare=results.querySelector('.dpm-compare-button');
          if(!compare)throw Error('Verified comparison missing');
          compare.click();
          const diff=results.querySelector('.dpm-diff');
          const removed=Array.from(diff.querySelectorAll('.dpm-diff-row.removed .dpm-diff-content')).map(n=>n.textContent);
          const added=Array.from(diff.querySelectorAll('.dpm-diff-row.added .dpm-diff-content')).map(n=>n.textContent);
          if(diff.hidden||!diff.querySelector('.dpm-diff-note').textContent.includes(expected[i].sources[j].sha256)||
             !removed.includes(expected[i].texts[j].trimEnd())||!added.includes('// Первый проект на DUR')||
             editor.value!==editorSnapshot||document.querySelector('#tabs').textContent!==tabs)
            throw Error('Actual selected-source comparison mismatch');
          document.querySelector('#tabs .tabwrap.on > button').click();
          if(!diff.hidden||diff.textContent)throw Error('Editor tab change retained comparison');

        }
      }
      const doc=document.querySelector('#dpmDocumentation');
      doc.click();await wait(()=>!doc.disabled&&status.className==='ok','Verified project documentation');
      const reference=results.querySelector('.dpm-documentation');
      if(!reference||!reference.textContent.includes('# inventory-v2 0.1.0')||
         !reference.textContent.includes(expected[1].digests[2])||!reference.textContent.includes('main() -> i64')||
         reference.children.length||!status.textContent.includes('Код не запускался'))throw Error('Document snapshot mismatch');
      pick.click();await wait(()=>!inventory.disabled&&selected.textContent==='inventory-stale','Stale chooser');
      doc.click();await wait(()=>!doc.disabled&&status.className==='error','Stale documentation refusal');
      if(results.textContent)throw Error('Stale lock exposed documentation');
      inventory.click();await wait(()=>!inventory.disabled&&status.className==='error','Stale lock refusal');
      if(rows().length||results.textContent)throw Error('Stale lock exposed inventory');
      choose('legacy');if(!inventory.disabled||results.textContent)throw Error('Profile switch retained inventory');
      choose('typed');pick.click();await wait(()=>!pick.disabled&&inventory.disabled&&selected.textContent==='Проект не выбран','Cancel inventory');
      toggle.click();if(!panel.hidden||!inventory.disabled)throw Error('Inventory close failed');
    })()`);
    if(smokeSelections.length)throw Error('Inventory chooser sequence incomplete');
    // Pick a valid V3 project, then deliberately mutate a different module
    // in the smoke fixture before requesting preview of unchanged main.dur.
    // The entire previously verified inventory must now be rejected.
    smokeSelections=[{canceled:false,filePaths:[previewStale.folder]}];
    await win.webContents.executeJavaScript(`(async()=>{
      const toggle=document.querySelector('#dpmToggle'),profile=document.querySelector('#dpmProfile');
      const pick=document.querySelector('#dpmPick'),inventory=document.querySelector('#dpmInventory');
      const status=document.querySelector('#dpmStatus'),selected=document.querySelector('#dpmSelected');
      const wait=async(pred)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(status.textContent);};
      toggle.click();profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
      pick.click();await wait(()=>!inventory.disabled&&selected.textContent==='preview-stale');
      inventory.click();await wait(()=>!inventory.disabled&&status.className==='ok');
    })()`);
    const changed=path.join(previewStale.folder,'alpha.dur'),newSource='int answer(){return 41;}\n';
    await fs.writeFile(changed,newSource);
    original.find(row=>row[0]===changed)[1]=newSource; // deliberate test-only mutation
    await win.webContents.executeJavaScript(`(async()=>{
      const results=document.querySelector('#dpmResults'),inventory=document.querySelector('#dpmInventory'),status=document.querySelector('#dpmStatus');
      const preview=results.querySelector('.dpm-preview-button');if(!preview)throw Error('Preview control missing');
      preview.click();
      for(let i=0;i<200&&inventory.disabled;i++)await new Promise(r=>setTimeout(r,100));
      if(inventory.disabled||status.className!=='error'||results.textContent)throw Error('Stale preview exposed source or retained inventory');
      document.querySelector('#dpmToggle').click();
    })()`);
    if(smokeSelections.length)throw Error('Preview stale chooser sequence incomplete');

    for(const [file,text] of original)if(await fs.readFile(file,'utf8')!==text)throw Error('Inventory wrote project input');
    for(const [folder,names] of folders)if((await fs.readdir(folder)).sort().join(',')!==names)throw Error('Inventory created files');
  }finally{smokeSelections=null;testSelection=null;invalidateProjectInventory();await fs.rm(temp,{recursive:true,force:true});}
}
let phase = 'ready';
const notes = [];
const note = msg => { if (smoke && notes.length < 20) notes.push(String(msg).slice(0, 1000)); };
async function startupFailure(error) {
  console.error(error);
  if (smoke) {
    const message = 'DUR Studio smoke failed [' + phase + ']: ' + String(error?.stack || error);
    try { await writeSmokeResult([message, ...notes].join('\n').slice(0, 12000)); }
    catch (markerError) { console.error('Cannot write smoke marker:', markerError); }
  }
  app.exit(1);
}
app.whenReady().then(async()=>{
  phase = 'resolve local editor path';
  canonicalIndex = await fs.realpath(indexPath);
  page = pathToFileURL(canonicalIndex).href;
  phase = 'initialize Electron window';
  session.defaultSession.setPermissionRequestHandler((_w,_p,done)=>done(false));
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*','ws://*/*','wss://*/*']},(_d,done)=>done({cancel:true}));
  Menu.setApplicationMenu(process.platform === 'darwin' ? Menu.buildFromTemplate([{role:'appMenu'},{role:'editMenu'},{role:'windowMenu'}]) : null);
  win=new BrowserWindow({width:1180,height:790,minWidth:760,minHeight:520,
    title:'DUR Studio',backgroundColor:'#181b21',show:false,
    webPreferences:{preload:path.join(__dirname,'preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webviewTag:false,devTools:!distributed}});
  win.webContents.setWindowOpenHandler(()=>({action:'deny'}));
  win.webContents.on('will-navigate',e=>e.preventDefault());
  win.on('close',e=>{if(dirty && !discarded()) e.preventDefault();});
  if (smoke) {
    win.webContents.on('preload-error', (_event, file, error) => note('Preload failed: '+file+': '+error));
    win.webContents.on('render-process-gone', (_event, details) => note('Renderer stopped: '+JSON.stringify(details)));
    win.webContents.on('console-message', (_event, details) => note('Renderer: '+(details?.message || details)));
    note('Packaged: '+distributed+'; compiler: '+bin+'; page: '+page);
  }
  phase = 'load editor';
  await win.loadFile(canonicalIndex);
  if(smoke){
      phase = 'click Run and verify compiler output';
      // Exercise the same Run button, renderer IPC, build and VM as a user would.
      const out=await win.webContents.executeJavaScript(`(async()=>{
        const editor=document.querySelector('#source'), run=document.querySelector('#run');
        if(!editor?.value.includes('main')||!run)throw Error('Editor failed to initialize');
        run.click();
        for(let i=0;i<160;i++){
          await new Promise(resolve=>setTimeout(resolve,100));
          if(!run.disabled)break;
        }
        const output=document.querySelector('#console .log-out')?.textContent?.trim();
        if(run.disabled||output!=='42'||document.querySelector('#task').textContent!=='ГОТОВО')
          throw Error('Run test failed: '+document.querySelector('#console').textContent);
        return output;})()`);
      // Extended preview smoke is opt-in via the presence of the trusted
      // second compiler. Historical Studio builds retain their Run-only gate.
      const hasGenesis = (await fs.stat(genesisBin).catch(() => null))?.isFile() === true;
      const requireGenesis = process.env.DUR_STUDIO_REQUIRE_GENESIS === '1';
      if (requireGenesis && !hasGenesis) throw Error('Required bundled Genesis compiler missing.');
      if (hasGenesis) {
        phase = 'exercise IR6, IR7 and logical Live Morph preview';
        await win.webContents.executeJavaScript(`(async()=>{
          const editor=document.querySelector('#source'), toggle=document.querySelector('#morphToggle');
          const target=document.querySelector('#morphTarget'), code=document.querySelector('#morphCode');
          const status=document.querySelector('#morphStatus');
          editor.value='int combine(int a,int b){return (a & b) | (a ^ b);} int main(){return combine(5,3);}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));toggle.click();
          async function expect(...fragments){
            for(let i=0;i<160;i++){
              if(status.className==='ok'&&fragments.every(fragment=>code.textContent.includes(fragment)))return;
              if(status.className==='error')throw Error(status.textContent);
              await new Promise(resolve=>setTimeout(resolve,100));
            }
            throw Error('Morph test timed out: '+status.textContent);
          }
          await expect('int64_t');
          target.value='rust';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('fn ');
          target.value='python';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('def ');
          editor.value='int shiftleft(int a,int b){return a << b;} int main(){return shiftleft(3,3);}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));
          await expect('shiftleft');
          target.value='c';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('int64_t');
          target.value='rust';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('fn ');
          editor.value='int lazycheck(int x){if(x==0 || (84/x==42 && !(x==1))){return 21;}else{return 0;}} int main(){return lazycheck(0);}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));
          await expect('lazycheck','fn ');
          target.value='python';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('lazycheck','def ');
          target.value='c';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('lazycheck','int64_t');
          editor.value='int boolgate(int x){if(false && 1/x>0){return 1;}else{if(true || 1/x>0){return 42;}else{return 0;}}} int main(){return boolgate(0);}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));
          await expect('boolgate','int64_t');
          target.value='rust';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('boolgate','fn ');
          target.value='python';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('boolgate','def ');
          target.value='go';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('boolgate','package main');
          const profile=document.querySelector('#morphProfile');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typedgate','package main','bool');
          target.value='c';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typedgate','_Bool');
          target.value='rust';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typedgate','bool','fn ');
          target.value='python';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typedgate','bool','def ');
          if(document.querySelector('#morphJsOption').disabled)throw Error('Typed JavaScript unavailable');
          target.value='javascript';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('export function dur_fn_main()','BigInt','DurTrap','typedgate');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('JavaScript invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('export function dur_fn_main()','DurTrap');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphJsOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy JS not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphCppOption').disabled)throw Error('Typed C++17 unavailable');
          target.value='cpp';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('checked C++17','namespace dur_genesis','DurTrap','dur_fn_main');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('C++ invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('checked C++17','dur_fn_main');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphCppOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy C++ not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphTsOption').disabled)throw Error('Typed TypeScript unavailable');
          target.value='typescript';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typed TypeScript ESM export','dur_fn_main(): bigint','boolean','DurTrapKind');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('TypeScript invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('typed TypeScript ESM export','dur_fn_main(): bigint');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphTsOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy TS not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphJavaOption').disabled)throw Error('Typed Java unavailable');
          target.value='java';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('public final class DurProgram','DurTrap','dur_fn_main','Boolean');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('Java invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('public final class DurProgram','dur_fn_main');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphJavaOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy Java not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphWatOption').disabled)throw Error('Typed WAT unavailable');
          target.value='wat';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typed WebAssembly text','(module','dur_last_trap','dur_fn_main');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('WAT invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('typed WebAssembly text','dur_fn_main');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphWatOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy WAT not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphZigOption').disabled)throw Error('Typed Zig unavailable');
          target.value='zig';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typed Zig export','pub const DurError','pub fn dur_fn_main()','@compileError');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('Zig invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('typed Zig export','dur_fn_main');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphZigOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy Zig not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphKotlinOption').disabled)throw Error('Typed Kotlin unavailable');
          target.value='kotlin';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typed Kotlin/JVM export','object DurProgram','fun dur_fn_main(): Long','Boolean','DurTrap');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('Kotlin invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('typed Kotlin/JVM export','dur_fn_main');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphKotlinOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy Kotlin not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphCsharpOption').disabled)throw Error('Typed C# unavailable');
          target.value='csharp';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typed C# export','public static class DurProgram','public static long dur_fn_main()','DurTrap');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('C# invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('typed C# export','dur_fn_main');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphCsharpOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy C# not explicitly refused');
          profile.value='typed';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(document.querySelector('#morphSwiftOption').disabled)throw Error('Typed Swift unavailable');
          target.value='swift';target.dispatchEvent(new Event('change',{bubbles:true}));
          await expect('typed Swift export','public enum DurTrap','public func dur_fn_main() throws -> Int64','Bool');
          editor.value='int main(){return unknown;}';editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('Swift invalid source exposed stale output');
          editor.value='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));await expect('typed Swift export','dur_fn_main');
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          if(!document.querySelector('#morphSwiftOption').disabled||status.className!=='error'||code.textContent||!status.textContent.includes('только в Typed IR8'))throw Error('Legacy Swift not explicitly refused');




          target.value='python';target.dispatchEvent(new Event('change',{bubbles:true}));
          profile.value='legacy';profile.dispatchEvent(new Event('change',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('Legacy profile silently admitted typed source');
          editor.value='int main(){return unknown;}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('Morph invalid source did not clear output');
          toggle.click();
          if(!document.querySelector('#morphPanel').hidden)throw Error('Morph panel did not close');
        })()`);
      }
      if(hasGenesis) {
        phase = 'exercise typed IR8 Run and Check through editor IPC';
        await win.webContents.executeJavaScript(`(async()=>{
          const editor=document.querySelector('#source'), profile=document.querySelector('#executionProfile');
          const run=document.querySelector('#run'), check=document.querySelector('#check');
          const task=document.querySelector('#task'), clear=document.querySelector('#clear');
          const consoleBox=document.querySelector('#console');
          if(!profile||profile.value!=='legacy'||!clear)throw Error('Missing explicit execution profile');
          const source=text=>{editor.value=text;editor.dispatchEvent(new Event('input',{bubbles:true}));};
          const choose=value=>{profile.value=value;profile.dispatchEvent(new Event('change',{bubbles:true}));};
          const typed='bool typedgate(bool b){return !b;} int main(){if(typedgate(false)){return 42;}else{return 0;}}';
          async function execute(button,ok,output,diagnostic){
            clear.click();button.click();
            for(let i=0;i<160&&button.disabled;i++)await new Promise(resolve=>setTimeout(resolve,100));
            const stdout=[...consoleBox.querySelectorAll('.log-out')].map(e=>e.textContent.trim()).join(' ');
            if(button.disabled||task.textContent!==(ok?'ГОТОВО':'ОШИБКА')||
              (output===null?stdout!=='':!stdout.includes(output))||
              (diagnostic&&!consoleBox.textContent.includes(diagnostic)))
                throw Error('Execution profile smoke failed: '+consoleBox.textContent);
          }
          source(typed);choose('typed');
          await execute(check,true,'OK DURIR 8 i64-bool-checked');
          await execute(run,true,'42');
          source('int main(){return 1/0;}');
          await execute(run,false,null,'division_by_zero');
          source('bool flag(int a){return a;} int main(){return 42;}');
          await execute(check,false,null);
          // Generics are admitted by the historical compiler but not by
          // bounded IR8. A refusal must never automatically run legacy.
          source('T id<T>(T a){return a;} int main(){return id(42);}');
          await execute(run,false,null);
          source(typed);await execute(run,true,'42');
          choose('legacy');
          source('int main(){return 42;}');await execute(check,true,'OK');
          await execute(run,true,'42');
        })()`);
      }
      if(hasGenesis) {
        phase = 'exercise DPM project picker + passing/failing test reports';
        await smokeDpm();
      }
      if(hasGenesis){phase='exercise explicit Typed Morph source and metadata import';await smokeTypedImport();}
      if(hasGenesis){
        phase='exercise read-only typed IR8 and LLVM inspection';
        await win.webContents.executeJavaScript(`(async()=>{
          const toggle=document.querySelector('#inspectToggle'),panel=document.querySelector('#inspectPanel');
          const mode=document.querySelector('#inspectMode'),start=document.querySelector('#inspectStart');
          const status=document.querySelector('#inspectStatus'),code=document.querySelector('#inspectCode'),editor=document.querySelector('#source');
          if(!toggle||!panel||!mode||!start||!status||!code)throw Error('Inspection panel missing');
          const text='bool gate(bool b){return !b;} int main(){if(gate(false)){return 42;}else{return 0;}}';
          const setSource=value=>{editor.value=value;editor.dispatchEvent(new Event('input',{bubbles:true}));};
          const choose=value=>{mode.value=value;mode.dispatchEvent(new Event('change',{bubbles:true}));};
          setSource(text);const tabs=document.querySelector('#tabs').textContent;
          async function run(expected,fragment){
            start.click();
            for(let i=0;i<200&&start.disabled;i++)await new Promise(resolve=>setTimeout(resolve,100));
            if(start.disabled||status.className!==expected)throw Error('Inspection failed: '+status.textContent);
            if(expected==='ok'?!code.textContent.includes(fragment):code.textContent!=='')
              throw Error('Inspection output mismatch');
          }
          toggle.click();if(panel.hidden)throw Error('Inspection did not open');
          choose('ir');await run('ok','DURIR 8 i64-bool-checked');
          if(!code.textContent.includes('brfalse')||!code.textContent.includes('fn gate'))throw Error('IR8 wire incomplete');
          for(const [target,triple] of [
            ['arm64-macos','arm64-apple-macosx11.0.0'],
            ['arm64-linux','aarch64-unknown-linux-gnu'],['x86_64-linux','x86_64-unknown-linux-gnu']
          ]){
            choose(target);if(code.textContent)throw Error('Target switch retained old output');
            await run('ok','target triple = "'+triple+'"');
            if(!code.textContent.includes('@dur8_gate'))throw Error('LLVM function missing');
          }
          if(editor.value!==text||document.querySelector('#tabs').textContent!==tabs)throw Error('Inspection changed editor');
          setSource('int main(){return unknown;}');
          if(code.textContent)throw Error('Editing retained stale inspection');
          await run('error','');
          choose('ir');await run('error','');
          setSource(text);await run('ok','DURIR 8 i64-bool-checked');
          toggle.click();if(!panel.hidden||code.textContent)throw Error('Closing retained inspection');
        })()`);
      }
      if(hasGenesis){phase='exercise explicit no-clobber IR8/LLVM Save As';await smokeInspectionSave();}
      if(hasGenesis){
        phase='exercise actual IR8 source-span navigator';
        await win.webContents.executeJavaScript(`(async()=>{
          const toggle=document.querySelector('#inspectToggle'),panel=document.querySelector('#inspectPanel');
          const mode=document.querySelector('#inspectMode'),start=document.querySelector('#inspectStart');
          const span=document.querySelector('#inspectSpan'),jump=document.querySelector('#inspectJump');
          const status=document.querySelector('#inspectStatus'),editor=document.querySelector('#source');
          if(!toggle||!panel||!mode||!start||!span||!jump||!status||!editor)throw Error('Span navigator missing');
          const text='// Привет 🌌\\nbool gate(bool b){return !b;}\\nint main(){return 42;}\\n';
          function source(value){editor.value=value;editor.dispatchEvent(new Event('input',{bubbles:true}));}
          function target(value){mode.value=value;mode.dispatchEvent(new Event('change',{bubbles:true}));}
          const wait=async(pred,label)=>{for(let i=0;i<200;i++){if(pred())return;await new Promise(r=>setTimeout(r,100));}throw Error(label+': '+status.textContent);};
          source(text);const tabs=document.querySelector('#tabs').textContent;
          toggle.click();target('ir');if(!jump.disabled)throw Error('Span navigator initially enabled');
          start.click();await wait(()=>!jump.disabled&&status.className==='ok','IR8 source spans');
          if(span.options.length!==2)throw Error('Function span inventory mismatch');
          for(const [name,fragment] of [['gate','!b'],['main','42']]){
            const option=Array.from(span.options).find(x=>x.textContent.startsWith(name+' · '));
            if(!option)throw Error('Missing function span');
            const byteStart=new TextEncoder().encode(text.slice(0,text.indexOf(fragment))).length;
            if(!option.textContent.includes(String(byteStart)+'–'))throw Error('Incorrect UTF8 byte span');
            span.value=option.value;jump.click();
            if(editor.value.slice(editor.selectionStart,editor.selectionEnd)!==fragment)
              throw Error('UTF16 editor selection mismatch');
          }
          if(editor.value!==text||document.querySelector('#tabs').textContent!==tabs)throw Error('Span navigation changed source/editor tabs');
          target('arm64-linux');if(!jump.disabled||span.options.length)throw Error('Stale IR8 spans on LLVM switch');
          start.click();await wait(()=>!start.disabled&&status.className==='ok','LLVM inspection');
          if(!jump.disabled||span.options.length)throw Error('LLVM fabricated source spans');
          target('ir');start.click();await wait(()=>!jump.disabled,'IR8 navigator recovery');
          source('int main(){return unknown;}');
          if(!jump.disabled||span.options.length)throw Error('Source edit retained spans');
          start.click();await wait(()=>!start.disabled&&status.className==='error','Invalid input');
          if(!jump.disabled||span.options.length)throw Error('Invalid source fabricated spans');
          toggle.click();if(!panel.hidden||!jump.disabled)throw Error('Closed navigator still active');
        })()`);
      }
      if(hasGenesis){phase='exercise read-only typed DPM v2/v3 inventory';await smokeProjectInventory();phase='exercise read-only DPM format check';await smokeProjectFormat();phase='exercise reviewed dependency intent';await smokeDependencyIntent();phase='exercise reviewed dependency activation into new project';await smokeDependencyActivation();phase='exercise offline pinned numeric dependency resolver';await smokeDependencyResolver();phase='exercise pinned bounded external graph plan';await smokeDependencyGraph();phase='exercise pinned editable project Morph';await smokeProjectMorph();phase='exercise read-only DPM dependency plan and audit';await smokeDependencies();phase='exercise first-lock creation';await smokeCreateProjectLock();phase='exercise independent pinned verification';await smokeVerifyPinnedProject();phase='exercise Time Machine snapshots';await smokeTimeMachine();phase='exercise live diagnostics';await smokeLiveDiagnostics();phase='exercise local editor find';await smokeEditorFind();phase='exercise pinned package VM';await smokePinnedPackage();phase='exercise editor goto line and column';await smokeEditorGoto();phase='exercise lexical matching bracket navigation';await smokeBracketNav();phase='exercise editor indentation and undo';await smokeEditorIndent();phase='exercise imported Sentinel report viewer';await smokeSentinelViewer();phase='exercise local content-addressed DPM registry';await smokeRegistry();phase='exercise real Shield slots and VM limits';await smokeShieldSlots();phase='exercise Native Trinity finite differential panel';await smokeTrinity();phase='exercise Phase80 package metadata and Python project';await smokePhase80();phase='exercise explicit C++17 native project Trinity';await smokeCppTrinity();phase='exercise real two-parameter generic example';await smokeGenericTwo();phase='exercise annotated JavaScript source-only import';await smokeAnnotatedJsImport();phase='exercise real empty scalar marker example';await smokeMarkerExample();phase='exercise scalar Java source-only import';await smokeScalarJavaImport();phase='exercise real explicit static scalar trait example';await smokeStaticTraitExample();phase='exercise real two-static-method scalar trait example';await smokeTwoTraitExample();phase='exercise scalar TypeScript source-only import';await smokeScalarTsImport();phase='exercise real local Option and Result standard sums';await smokeOptionResultExample();phase='exercise pinned Go source project import';await smokeGoProjectImport();phase='exercise pinned Rust source project import';await smokeRustProjectImport();phase='exercise pinned C11 source project import';await smokeCProjectImport();phase='exercise pinned Python source project import';await smokePythonProjectImport();phase='exercise pinned TypeScript source project import';await smokeTypeScriptProjectImport();phase='exercise pinned JavaScript source project import';await smokeJavaScriptProjectImport();phase='exercise pinned C++17 source project import';await smokeCppProjectImport();phase='exercise scalar Kotlin source-only import';await smokeScalarKotlinImport();phase='exercise scalar C# source-only import';await smokeScalarCsharpImport();phase='exercise scalar Swift source-only import';await smokeScalarSwiftImport();phase='exercise scalar Zig source-only import';await smokeScalarZigImport();phase='exercise scalar C++17 source-only import';await smokeScalarCppImport();phase='exercise scalar WAT source-only import';await smokeScalarWatImport();}
      phase = 'write success marker';
      await writeSmokeResult(requireGenesis && hasGenesis ? 'ok:genesis-python-project-morph-graph-lock' : 'ok');
      console.log('DUR Studio smoke test passed:',out);app.exit(0);
  }else win.show();
}).catch(startupFailure);
app.on('window-all-closed',()=>app.quit());
