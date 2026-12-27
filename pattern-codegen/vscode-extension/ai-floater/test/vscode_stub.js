// 供 test.js 使用的 vscode 桩模块
const calls = { messages: [], cmds: [] };
let toolDir = require('path').resolve(__dirname, '../../..');
let active = { fsPath: '', dirty: false };

// 0.6.0 起 extension.js / checkC.js 还要用诊断、代码操作和文档事件，桩里给最小可用实现
class CodeAction { constructor(title, kind) { this.title = title; this.kind = kind; } }
class Diagnostic { constructor(range, message, severity) { this.range = range; this.message = message; this.severity = severity; } }
class Position { constructor(line, character) { this.line = line; this.character = character; } }
class Range { constructor(start, end) { this.start = start; this.end = end; } }
class WorkspaceEdit { constructor() { this.edits = []; } replace(uri, range, newText) { this.edits.push([uri, range, newText]); } }

const disposable = { dispose() {} };

module.exports = {
  __calls: calls,
  __setToolDir: (d) => { toolDir = d; },
  __setActive: (fsPath, dirty) => { active = { fsPath, dirty }; },
  CodeAction,
  CodeActionKind: { QuickFix: { value: 'quickfix' } },
  Diagnostic,
  DiagnosticSeverity: { Error: 0, Warning: 1, Information: 2, Hint: 3 },
  Position,
  Range,
  WorkspaceEdit,
  window: {
    get activeTextEditor() {
      return active.fsPath ? { document: { uri: { scheme: 'file', fsPath: active.fsPath }, fileName: active.fsPath, isDirty: active.dirty, getText: () => '' } } : undefined;
    },
    showInformationMessage: (m) => { calls.messages.push(['info', m]); },
    showWarningMessage: async (m, ...btns) => { calls.messages.push(['warn', m]); return btns[0]; },
    showErrorMessage: (m) => { calls.messages.push(['error', m]); },
  },
  workspace: {
    getConfiguration: () => ({ get: () => toolDir }),
    isTrusted: true,
    workspaceFolders: [{ uri: { fsPath: toolDir } }],
    applyEdit: async () => true,
    onDidChangeTextDocument: () => disposable,
    onDidSaveTextDocument: () => disposable,
    onDidCloseTextDocument: () => disposable,
  },
  languages: {
    createDiagnosticCollection: () => ({ set() {}, delete() {}, clear() {}, dispose() {} }),
    registerCodeActionsProvider: () => disposable,
  },
  commands: {
    registerCommand: (id, fn) => { calls.cmds.push({ id, fn }); return disposable; },
    executeCommand: async (id, ...args) => { calls.cmds.push(['exec', id, ...args]); },
  },
};
