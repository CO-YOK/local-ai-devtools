const vscode = require('vscode');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');

const SUPPORTED = new Set(['.c', '.cpp', '.html', '.htm', '.css', '.js', '.mjs']);

async function openFloater(uri) {
  const toolDir = vscode.workspace.getConfiguration('aiFloater').get('toolDir') || '';
  const pyw = path.join(toolDir, 'ai浮窗.pyw');
  const pythonw = path.join(toolDir, 'ai', 'py312', 'pythonw.exe');
  if (!toolDir || !fs.existsSync(pyw) || !fs.existsSync(pythonw)) {
    const pick = await vscode.window.showWarningMessage(
      `AI 浮窗：在 ${toolDir || '(未设置)'} 下找不到 ai浮窗.pyw 或 ai\\py312\\pythonw.exe`, '设置工具目录');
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
  context.subscriptions.push(vscode.commands.registerCommand('aiFloater.open', openFloater));
}

function deactivate() {}

module.exports = { activate, deactivate };
