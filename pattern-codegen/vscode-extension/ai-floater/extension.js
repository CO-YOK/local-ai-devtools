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
    const source=doc?.languageId==='c'?doc.getText(editor.selection.isEmpty?undefined:editor.selection):'';
    if(doc?.languageId==='c' && !editor.selection.isEmpty) {
      const edit=new vscode.WorkspaceEdit();

    }
    const folder=doc?.uri.scheme==='file'?path.dirname(doc.fileName):dir;
    const child=spawn(path.join(dir,'ai','py312','python.exe'),[path.join(__dirname,'c_repair.py'),dir,folder,cfg.get('gccPath','gcc')],{cwd:dir,windowsHide:true});
    let err='';
    child.stderr.on('data',b=>err+=b);
    child.on('error',()=>vscode.window.showErrorMessage('请检查 aiFloater.toolDir 和 Python 路径'));
    child.on('exit',code=>{if(code>0)vscode.window.showErrorMessage('改错窗口启动失败 '+err.slice(-250));});
    child.on('close',()=>{
      if(source && doc && !doc.isClosed) {
        const yes='确认替换选中代码', cancel='保留原代码';
        vscode.window.showInformationMessage('修正版已打开。核对右侧结果后，可选择替换当前选区。',yes,cancel).then(async choice=>{
          if(choice!==yes) return;
          const ed=new vscode.WorkspaceEdit();
          ed.replace(doc.uri,editor.selection,source);
          await vscode.workspace.applyEdit(ed);
          await doc.save();
        });
      }
    });
    child.stdin.on('error',()=>{});
    child.stdin.end(source);
  }));
  context.subscriptions.push(vscode.commands.registerCommand('aiFloater.open', openFloater));
}

function deactivate() {}

module.exports = { activate, deactivate };
