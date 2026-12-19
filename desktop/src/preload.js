"use strict";
// The only bridge between the app's windows and the app. Windows get these few calls, nothing else.

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("redflagged", {
  onView: (callback) => ipcRenderer.on("view", (_event, view) => callback(view)),
  closePopup: () => ipcRenderer.send("popup:close"),
  openEvidence: () => ipcRenderer.send("popup:evidence"),
  getSettings: () => ipcRenderer.invoke("settings:get"),
  saveSettings: (changes) => ipcRenderer.invoke("settings:save", changes),
  checkCopied: () => ipcRenderer.send("check:clipboard"),
});
