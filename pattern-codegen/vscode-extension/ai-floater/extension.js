const vscode = require('vscode');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn } = require('child_process');

const SUPPORTED = new Set(['.c', '.cpp', '.html', '.htm', '.css', '.js', '.mjs']);

function looksLikeToolDir(dir) {
  if (!dir) return false;
  try {
    return fs.existsSync(path.join(dir, 'ai浮窗.pyw'))
      && fs.existsSync(path.join(dir, 'ai', 'py312', 'pythonw.exe'));
  } catch (e) {
    return false;
  }
}

function resolveToolDir() {
  const cfg = vscode.workspace.getConfiguration('aiFloater');
  const configured = cfg.get('toolDir') || '';
  const candidates = [];
  if (configured) candidates.push(configured);
  if (process.env.AI_FLOATER_TOOL_DIR) candidates.push(process.env.AI_FLOATER_TOOL_DIR);
  for (const folder of vscode.workspace.workspaceFolders || []) {
    const root = folder.uri.fsPath;
    candidates.push(root);
    candidates.push(path.join(root, 'pattern-codegen'));
  }
  candidates.push("D:\\AIC语言\\pattern-codegen-portable-20261202\\pattern-codegen");
  candidates.push("G:\\Tools\\pattern-codegen");
  const home = os.homedir();
  candidates.push(path.join(home, 'pattern-codegen'));
  candidates.push(path.join(home, 'Desktop', 'pattern-codegen'));
  candidates.push(path.join(home, 'Documents', 'pattern-codegen'));
  for (const dir of candidates) {
    if (looksLikeToolDir(dir)) return dir;
  }
  return configured;
}

async function openFloater(uri) {
  const toolDir = resolveToolDir();
  const pyw = path.join(toolDir, 'ai浮窗.pyw');
  const pythonw = path.join(toolDir, 'ai', 'py312', 'pythonw.exe');
  if (!toolDir || !fs.existsSync(pyw) || !fs.existsSync(pythonw)) {
    const pick = await vscode.window.showWarningMessage(
      `AI 浮窗：在 ${toolDir || '(未设置)'} 下找不到 ai浮窗.pyw 或 ai\\py312\\pythonw.exe；请设置 aiFloater.toolDir 或环境变量 AI_FLOATER_TOOL_DIR`, '设置工具目录');
    if (pick) await vscode.commands.executeCommand('workbench.action.openSettings', 'aiFloater.toolDir');
    return;
  }
  const editor = vscode.window.activeTextEditor;
  const active = editor && editor.document.uri.scheme === 'file' ? editor.document.uri.fsPath : '';
  const file = uri && uri.scheme === 'file' ? uri.fsPath : active;
  if (!file) {
    vscode.window.showInformationMessage('AI 浮窗：请先把文件保存到磁盘（浮窗读取的是磁盘上的文件）');
    return;
  }
  const ext = path.extname(file).toLowerCase();
  if (!SUPPORTED.has(ext)) {
    vscode.window.showInformationMessage(
      `AI 浮窗支持 .c/.cpp/.html/.css/.js 文件，当前是 ${ext || '无扩展名'}`);
    return;
  }
  spawn(pythonw, [pyw, file], { detached: true, stdio: 'ignore', windowsHide: true }).unref();
  if (file === active && editor.document.isDirty) {
    vscode.window.showInformationMessage('AI 浮窗已打开。文件有未保存的修改：保存后浮窗会自动识别新题面');
  }
}

function activate(context) {
  require('./checkC')(context);
  context.subscriptions.push(vscode.commands.registerCommand('aiFloater.repairC',()=>{
    if(!vscode.workspace.isTrusted) return vscode.window.showWarningMessage('请在受信任的工作区中使用改错。');
    const cfg=vscode.workspace.getConfiguration('aiFloater');
    const dir=resolveToolDir();
    const editor=vscode.window.activeTextEditor;
    const doc=editor?.document;
    const selection = editor?.selection;
    const source = doc?.languageId === 'c' ? doc.getText(selection.isEmpty ? undefined : selection) : '';
    const version = doc?.version;
    const range = source && (selection.isEmpty
      ? new vscode.Range(doc.positionAt(0), doc.positionAt(source.length)) : selection);
    const folder = doc?.uri.scheme === 'file' ? path.dirname(doc.fileName) : dir;
    const args = [path.join(__dirname, 'c_repair.py'), dir, folder, cfg.get('gccPath', 'gcc'), '--vscode'];
    const child = spawn(path.join(dir, 'ai', 'py312', 'python.exe'), args, {cwd: dir, windowsHide: true});
    let output = '', err = '';
    child.stdout.setEncoding('utf8').on('data', chunk => output += chunk);
    child.stderr.on('data', chunk => err = (err + chunk).slice(-250));
    child.on('error', () => vscode.window.showErrorMessage('请检查 aiFloater.toolDir 和 Python 路径'));
    child.on('close', async code => {
      if (code > 0) return vscode.window.showErrorMessage('改错窗口启动失败 ' + err);
      if (code !== 0 || !source || doc.isClosed) return;
      const line = output.split(/\r?\n/).find(s => s.startsWith('REPAIR_RESULT '));
      if (!line) return;
      let result;
      try {
        result = JSON.parse(line.slice('REPAIR_RESULT '.length));
      } catch {
        return vscode.window.showErrorMessage('无法读取修正版，已保留原代码');
      }
      if (typeof result !== 'string' || !result.trim() || result === source) return;
      const yes = selection.isEmpty ? '确认替换全文' : '确认替换选中代码';
      const choice = await vscode.window.showInformationMessage(
        '将修正版写入 ' + path.basename(doc.fileName) + '？修改后请手动保存。', yes, '保留原代码');
      if (choice !== yes) return;
      if (doc.isClosed || doc.version !== version) {
        return vscode.window.showWarningMessage('文档已关闭或修改，已取消替换。');
      }
      const edit = new vscode.WorkspaceEdit();
      edit.replace(doc.uri, range, result);
      if (!await vscode.workspace.applyEdit(edit)) {
        vscode.window.showErrorMessage('未能写入修正版，请检查文档状态。');
      }
    });
    child.stdin.on('error',()=>{});
    child.stdin.end(source);
  }));
  context.subscriptions.push(vscode.commands.registerCommand('aiFloater.open', openFloater));
}

function deactivate() {}

module.exports = { activate, deactivate };
