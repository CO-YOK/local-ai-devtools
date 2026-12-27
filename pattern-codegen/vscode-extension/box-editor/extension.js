'use strict';
const vscode = require('vscode');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const host = require('./host');

const VIEW_TYPE = 'boxEditor.panel';
let panel = null;
let seq = 0;
const specWaiters = new Map();

function cfg() {
    return vscode.workspace.getConfiguration('boxEditor');
}

function toolDir() {
    return String(cfg().get('toolDir') || process.env.AI_FLOATER_TOOL_DIR || path.resolve(__dirname, '../..'));
}

function aiServer() {
    return String(cfg().get('aiServer') || 'http://127.0.0.1:9431');
}

function activeSiteDir() {
    const editor = vscode.window.activeTextEditor;
    const uri = editor && editor.document.uri;
    if (uri && uri.scheme === 'file' && /(?:\.html?|[\\/]boxes\.json)$/i.test(uri.fsPath))
        return path.dirname(uri.fsPath);
    const roots = vscode.workspace.workspaceFolders || [];
    if (roots.length === 1 && roots[0].uri.scheme === 'file' &&
        fs.existsSync(path.join(roots[0].uri.fsPath, 'index.html'))) return roots[0].uri.fsPath;
    return '';
}

function makeNonce() {
    const chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
    let s = '';
    for (let i = 0; i < 32; i++) s += chars[Math.floor(Math.random() * chars.length)];
    return s;
}

function dirFromUri(uri) {
    if (!uri || !uri.fsPath) return '';
    try {
        return fs.statSync(uri.fsPath).isDirectory() ? uri.fsPath : path.dirname(uri.fsPath);
    } catch (e) {
        return path.dirname(uri.fsPath);
    }
}

function openPanel(dir) {
    if (panel) {
        panel.reveal(vscode.ViewColumn.Active);
        if (dir) {
            panel.webview.postMessage({ type: 'setDir', dir: dir, checkLayout: true });
        }
        return;
    }
    const p = vscode.window.createWebviewPanel(VIEW_TYPE, '盒模型编辑器', vscode.ViewColumn.Active, {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [vscode.Uri.file(path.join(__dirname, 'media'))]
    });
    const webview = p.webview;
    const html = fs.readFileSync(path.join(__dirname, 'media', 'box_editor.html'), 'utf8');
    const bridge = fs.readFileSync(path.join(__dirname, 'webview_bridge.js'), 'utf8');
    webview.html = host.buildHtml({
        html: html,
        bridge: bridge,
        nonce: makeNonce(),
        cspSource: webview.cspSource,
        init: { dir: dir || '' }
    });
    webview.onDidReceiveMessage(m => onMessage(m, p));
    p.onDidDispose(() => {
        if (panel !== p) return;
        panel = null;
        for (const finish of specWaiters.values()) finish(null);
        specWaiters.clear();
    });
    panel = p;
}

async function onMessage(m, owner) {
    if (!m || typeof m !== 'object' || panel !== owner) return;
    if (m.type === 'designLogo') {
        try { await vscode.commands.executeCommand('logoFloater.design', String(m.brand || '').slice(0,32)); }
        catch { vscode.window.showErrorMessage('请安装 Logo 浮窗 0.2.0 或更高版本'); }
        return;
    }
    if (m.type === 'fetch') {
        try {
            const route = String(m.url || '').split('?')[0];
            let data;
            if (route === '/api/box_ai') {
                data = await callAi(JSON.parse(m.body || '{}'));
            } else {
                data = host.handleApi(m.url, m.method, m.body);
                if (route === '/api/boxspec' && m.method === 'POST' && data.ok) {
                    vscode.window.showInformationMessage('已保存 ' + data.count + ' 个区域到 ' + data.path);
                }
            }
            if (panel !== owner) return;
            owner.webview.postMessage({ type: 'fetchResult', id: m.id, data: data });
        } catch (e) {
            if (panel !== owner) return;
            owner.webview.postMessage({
                type: 'fetchResult', id: m.id, error: String((e && e.message) || e)
            });
        }
        return;
    }
    if (m.type === 'specResult') {
        const w = specWaiters.get(m.reqId);
        if (w) {
            specWaiters.delete(m.reqId);
            w(m);
        }
        return;
    }
    if (m.type === 'blob') {
        await saveBlob(m);
    }
}

function requestSpec() {
    return new Promise(resolve => {
        if (!panel) return resolve(null);
        const reqId = ++seq;
        const timer = setTimeout(() => {
            specWaiters.delete(reqId);
            resolve(null);
        }, 8000);
        specWaiters.set(reqId, m => {
            clearTimeout(timer);
            resolve(m);
        });
        panel.webview.postMessage({ type: 'requestSpec', reqId: reqId });
    });
}

function startBackend() {
    const dir = toolDir();
    const launcher = path.join(dir, '启动后端.py');
    const py = host.pickPython(dir);
    if (!fs.existsSync(launcher) || (py !== 'python' && !fs.existsSync(py))) return false;
    spawn(py, [launcher], {
        cwd: dir, detached: true, stdio: 'ignore', windowsHide: true
    }).unref();
    return true;
}

async function callAi(req) {
    const server = aiServer();
    if (!(await host.health(server))) {
        if (!cfg().get('autoStartBackend')) {
            return { ok: false, reason: 'AI 后端没开（' + server + '）：先运行 pattern-codegen 的 启动.bat' };
        }
        if (!startBackend()) {
            return { ok: false, reason: '找不到 AI 后端：检查设置 boxEditor.toolDir' };
        }
        const up = await host.waitHealth(server, 120000);
        if (!up) {
            return { ok: false, reason: 'AI 后端没起来（' + server + '）：手动运行 pattern-codegen 的 启动.bat 再试' };
        }
    }
    return host.callBoxAi(server, req);
}

async function saveBlob(m) {
    const dir = activeSiteDir();
    const base = dir || (vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders[0]
        ? vscode.workspace.workspaceFolders[0].uri.fsPath : os.tmpdir());
    const target = await vscode.window.showSaveDialog({
        defaultUri: vscode.Uri.file(path.join(base, m.name || 'boxes.json')),
        filters: { 'JSON': ['json'] }
    });
    if (!target) return;
    try {
        fs.writeFileSync(target.fsPath, String(m.text || ''), 'utf8');
    } catch (e) {
        vscode.window.showErrorMessage('导出失败：' + e.message);
        return;
    }
    vscode.window.showInformationMessage('已导出 ' + target.fsPath);
}

async function pickDir() {
    const picked = await vscode.window.showOpenDialog({
        canSelectFolders: true,
        canSelectFiles: false,
        canSelectMany: false,
        openLabel: '选这个目录'
    });
    if (!picked || !picked.length) return '';
    const dir = picked[0].fsPath;
    if (panel) panel.webview.postMessage({ type: 'setDir', dir: dir });
    return dir;
}

async function currentSpec() {
    if (panel) {
        const r = await requestSpec();
        if (!r) {
            vscode.window.showErrorMessage('编辑器没回话：面板可能正在加载，稍后再试');
            return null;
        }
        if (r.error) {
            vscode.window.showErrorMessage('导出已取消：' + r.error);
            return null;
        }
        return { spec: r.spec, dir: r.dir || activeSiteDir() };
    }
    const dir = activeSiteDir() || await pickDir();
    if (!dir) return null;
    const j = host.loadBoxspec(dir);
    if (!j.ok) {
        vscode.window.showErrorMessage('读不到盒模型：' + j.reason);
        return null;
    }
    if (j.empty) {
        vscode.window.showErrorMessage(dir + ' 里还没有 boxes.json：先在编辑器里保存一次');
        return null;
    }
    return { spec: j.spec, dir: dir };
}

async function exportHtml() {
    const got = await currentSpec();
    if (!got) return;
    if (!got.spec || !Array.isArray(got.spec.boxes)) {
        vscode.window.showErrorMessage('盒模型内容格式不对');
        return;
    }
    const pick = got.spec.source ? {value:"html"} : await vscode.window.showQuickPick([
        { label: 'HTML', value: 'html', description: '单文件网页' },
        { label: 'Vue', value: 'vue', description: 'Vue 2 写法，会带上运行库文件' }
    ], { placeHolder: '导出成哪种' });
    if (!pick) return;
    const topic = String(got.spec.requirement || '').slice(0,8000);
    const dir = got.dir || activeSiteDir() || '';
    const target = await vscode.window.showSaveDialog({
        defaultUri: vscode.Uri.file(path.join(dir || (vscode.workspace.workspaceFolders
            && vscode.workspace.workspaceFolders[0] ? vscode.workspace.workspaceFolders[0].uri.fsPath : ''),
            pick.value === 'vue' ? 'export_vue.html' : 'export.html')),
        filters: { '网页': ['html', 'htm'] }
    });
    if (!target) return;
    const r = await vscode.window.withProgress({
        location: vscode.ProgressLocation.Notification,
        title: '正在导出网页…'
    }, () => host.renderToFile({
        toolDir: toolDir(),
        spec: got.spec, topic,
        stack: pick.value,
        out: target.fsPath
    }));
    if (!r.ok) {
        vscode.window.showErrorMessage('导出失败：' + r.reason);
        return;
    }
    const copied = [];
    for (const f of (r.files || [])) {
        const src = path.join(toolDir(), f);
        const dst = path.join(path.dirname(target.fsPath), f);
        try {
            if (fs.existsSync(src) && !fs.existsSync(dst)) {
                fs.mkdirSync(path.dirname(dst), { recursive: true });
                fs.copyFileSync(src, dst);
                copied.push(f);
            }
        } catch (e) { /* 引用文件拷不过去只提示，不影响主文件 */ }
    }
    const doc = await vscode.workspace.openTextDocument(target);
    await vscode.window.showTextDocument(doc);
    vscode.window.showInformationMessage('已导出 ' + target.fsPath
        + (got.spec.source ? ' · 原页回填' : '') + ' · 参考 ' + (r.refs || []).length + ' 项'
        + (copied.length ? '；另拷了 ' + copied.join('、') : ''));
}

async function startBackendCommand() {
    const server = aiServer();
    if (await host.health(server)) {
        vscode.window.showInformationMessage('AI 后端已经在跑（' + server + '）');
        return;
    }
    if (!startBackend()) {
        vscode.window.showErrorMessage('找不到 AI 后端：检查设置 boxEditor.toolDir（'
            + (toolDir() || '未设置') + '）');
        return;
    }
    const up = await vscode.window.withProgress({
        location: vscode.ProgressLocation.Notification,
        title: '正在启动 AI 后端…'
    }, () => host.waitHealth(server, 120000));
    if (up) vscode.window.showInformationMessage('AI 后端已就绪（' + server + '）');
    else vscode.window.showErrorMessage('AI 后端没起来：手动运行 pattern-codegen 的 启动.bat');
}

async function openCommand(uri) {
    let dir = dirFromUri(uri) || activeSiteDir();
    if (!dir && panel) return openPanel("");
    if (!dir) dir = await pickDir();
    if (dir) openPanel(dir);
}

function activate(context) {
    context.subscriptions.push(
        vscode.commands.registerCommand('boxEditor.open', openCommand),
        vscode.commands.registerCommand('boxEditor.pickDir', async () => {
            const dir = await pickDir();
            if (dir && !panel) openPanel(dir);
        }),
        vscode.commands.registerCommand('boxEditor.exportHtml', exportHtml),
        vscode.commands.registerCommand('boxEditor.startBackend', startBackendCommand)
    );
}

function deactivate() {}

module.exports = { activate: activate, deactivate: deactivate };
