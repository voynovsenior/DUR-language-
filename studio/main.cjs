'use strict';
const { app, BrowserWindow, dialog, ipcMain, session, Menu } = require('electron');
const fs = require('node:fs/promises');
const path = require('node:path');
const { fileURLToPath, pathToFileURL } = require('node:url');
const os = require('node:os');
const { randomUUID } = require('node:crypto');
const { validateText, execute, morphPreview, indexProject, load } = require('./core.cjs');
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
let win, root = null, busy = false, morphBusy = false, dirty = false;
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
handle('dirty', value => { dirty = value === true; });
handle('confirmDrop', discarded);
handle('forget', id => { if(typeof id==='string') docs.delete(id); });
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
handle('execute', async (mode, content) => {
  if(busy)throw Error('Компилятор уже запущен.');
  busy=true;try{return await execute(bin,mode,content);}finally{busy=false;}
});
handle('morphPreview', async (target, content) => {
  if (morphBusy) throw Error('Morph уже работает.');
  morphBusy = true;
  try {
    // Older Studio packages contain only the historical bytecode CLI.
    if (!(await fs.stat(genesisBin).catch(() => null))?.isFile())
      return {ok:false, stdout:'', stderr:'DUR Genesis не установлен в этой сборке Studio.', elapsed:0};
    return await morphPreview(genesisBin,target,content);
  } finally { morphBusy=false; }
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
          editor.value='int main(){return unknown;}';
          editor.dispatchEvent(new Event('input',{bubbles:true}));
          for(let i=0;i<160&&status.className!=='error';i++)await new Promise(resolve=>setTimeout(resolve,100));
          if(status.className!=='error'||code.textContent)throw Error('Morph invalid source did not clear output');
          toggle.click();
          if(!document.querySelector('#morphPanel').hidden)throw Error('Morph panel did not close');
        })()`);
      }
      phase = 'write success marker';
      await writeSmokeResult(requireGenesis && hasGenesis ? 'ok:genesis-bool' : 'ok');
      console.log('DUR Studio smoke test passed:',out);app.exit(0);
  }else win.show();
}).catch(startupFailure);
app.on('window-all-closed',()=>app.quit());
