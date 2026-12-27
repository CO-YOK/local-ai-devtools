const vscode = require('vscode');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');

async function openFloater() {
  const toolDir = vscode.workspace.getConfiguration('logoFloater').get('toolDir') || '';
  const pyw = path.join(toolDir, 'logo浮窗.pyw');
  const pythonw = path.join(toolDir, 'venv', 'Scripts', 'pythonw.exe');
  const html = path.join(toolDir, 'logo-studio.html');
  if (!toolDir || !fs.existsSync(pyw) || !fs.existsSync(pythonw) || !fs.existsSync(html)) {
    const pick = await vscode.window.showWarningMessage(
      `Logo 浮窗：在 ${toolDir || '(未设置)'} 下找不到 logo浮窗.pyw / venv\\Scripts\\pythonw.exe / logo-studio.html`, '设置工具目录');
    if (pick) await vscode.commands.executeCommand('workbench.action.openSettings', 'logoFloater.toolDir');
    return;
  }
  const child = spawn(pythonw, [pyw], { detached: true, stdio: 'ignore', windowsHide: true });
  child.on('error', err => vscode.window.showErrorMessage('Logo 浮窗启动失败，' + err.message));
  child.on('exit', code => {
    if (code) vscode.window.showErrorMessage('Logo 浮窗退出异常，请检查 Python 依赖和 WebView2。');
  });
  child.unref();
}

function activate(context) {
  context.subscriptions.push(vscode.commands.registerCommand('logoFloater.design', require('./studio').open));
  context.subscriptions.push(vscode.commands.registerCommand('logoFloater.open', openFloater));
}

function deactivate() {}

module.exports = { activate, deactivate };
