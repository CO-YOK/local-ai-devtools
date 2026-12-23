// 供 test.js 使用的 vscode 桩模块
const calls = { messages: [], cmds: [] };
let toolDir = 'G:\\Tools\\pattern-codegen';
let active = { fsPath: '', dirty: false };

module.exports = {
  __calls: calls,
  __setToolDir: (d) => { toolDir = d; },
  __setActive: (fsPath, dirty) => { active = { fsPath, dirty }; },
  window: {
    get activeTextEditor() {
      return active.fsPath ? { document: { uri: { scheme: 'file', fsPath: active.fsPath }, isDirty: active.dirty } } : undefined;
    },
    showInformationMessage: (m) => { calls.messages.push(['info', m]); },
    showWarningMessage: async (m, ...btns) => { calls.messages.push(['warn', m]); return btns[0]; },
  },
  workspace: {
    getConfiguration: () => ({ get: () => toolDir }),
  },
  commands: {
    registerCommand: (id, fn) => { calls.cmds.push({ id, fn }); return { dispose() {} }; },
    executeCommand: async (id, ...args) => { calls.cmds.push(['exec', id, ...args]); },
  },
};
