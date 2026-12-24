'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const api = {};
for (const name of ['openFile','openFolder','openEntry','saveFile','execute','morphPreview','dirty','confirmDrop','forget','refreshProject'])
  api[name] = (...args) => ipcRenderer.invoke('dur:' + name, ...args);
// DPM's project path and fixed command are main-process state only.
for (const name of ['pickTestProject','testProject'])
  api[name] = (...args) => {
    if (args.length !== 0) throw Error('Эта команда не принимает аргументы.');
    return ipcRenderer.invoke('dur:' + name);
  };
contextBridge.exposeInMainWorld('studio', Object.freeze(api));
