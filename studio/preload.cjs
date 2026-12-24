'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const api = {};
for (const name of ['openFile','openFolder','openEntry','saveFile','execute','morphPreview','dirty','confirmDrop','forget','refreshProject'])
  api[name] = (...args) => ipcRenderer.invoke('dur:' + name, ...args);
contextBridge.exposeInMainWorld('studio', Object.freeze(api));
