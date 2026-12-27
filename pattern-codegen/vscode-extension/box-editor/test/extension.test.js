'use strict';
/**
 * extension.js 的集成实测：注入假 vscode 模块，把「打开面板 → 存取 → AI → 导出网页」整条链路跑一遍。
 * 跑法：node test/extension.test.js
 */
const assert = require('assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const Module = require('module');

const TOOL = require('path').resolve(__dirname, '../../..');
const DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'box_ext_'));
const OUT = path.join(DIR, '导出.html');
const BLOB = path.join(DIR, '导出_boxes.json');

const cfgMap = {
    toolDir: TOOL,
    dir: '',
    aiServer: '',
    autoStartBackend: false
};
let openDialog = null;
let saveDialog = null;
let quickPick = null;
const infos = [];
const errors = [];
const shown = [];
const panels = [];

class FakePanel {
    constructor() {
        const self = this;
        this.revealed = 0;
        this._onMsg = null;
        this._onDispose = null;
        this.webview = {
            cspSource: 'vscode-webview://fake',
            html: '',
            messages: [],
            postMessage(m) { this.messages.push(m); return Promise.resolve(true); },
            onDidReceiveMessage(fn) { self._onMsg = fn; return { dispose() {} }; }
        };
    }
    reveal() { this.revealed++; }
    onDidDispose(fn) { this._onDispose = fn; return { dispose() {} }; }
    dispose() { if (this._onDispose) this._onDispose(); }
}

const stub = {
    ViewColumn: { Active: 1 },
    ProgressLocation: { Notification: 15 },
    ConfigurationTarget: { Global: 1 },
    Uri: { file: p => ({ scheme: 'file', fsPath: p, path: p }) },
    commands: {
        registered: {},
        registerCommand(name, fn) { this.registered[name] = fn; return { dispose() {} }; }
    },
    window: {
        createWebviewPanel() {
            const p = new FakePanel();
            panels.push(p);
            return p;
        },
        showOpenDialog: async () => openDialog,
        showSaveDialog: async () => saveDialog,
        showQuickPick: async () => quickPick,
        showInformationMessage: m => { infos.push(m); },
        showErrorMessage: m => { errors.push(m); },
        showTextDocument: async doc => { shown.push(doc); },
        withProgress: async (o, task) => task()
    },
    workspace: {
        getConfiguration: () => ({
            get: k => cfgMap[k],
            update: async (k, v) => { cfgMap[k] = v; }
        }),
        openTextDocument: async uri => ({ uri: uri, fsPath: uri.fsPath }),
        workspaceFolders: undefined
    }
};

const origLoad = Module._load;
Module._load = function (request) {
    if (request === 'vscode') return stub;
    return origLoad.apply(this, arguments);
};
const ext = require('../extension');
Module._load = origLoad;

const checks = [];
function add(name, cond, extra) {
    checks.push({ name: name, pass: !!cond, extra: extra ? String(extra) : '' });
}

const tick = () => new Promise(r => setTimeout(r, 30));

async function lastResult(panel, id) {
    for (let i = 0; i < 40; i++) {
        const m = panel.webview.messages.find(x => x.type === 'fetchResult' && x.id === id);
        if (m) return m;
        await tick();
    }
    return null;
}

async function main() {
    // 假 AI 后端
    const ai = http.createServer((req, res) => {
        if (req.url === '/api/health') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            return res.end(JSON.stringify({ ok: true, ai: { state: 'ready' } }));
        }
        let body = '';
        req.on('data', c => { body += c; });
        req.on('end', () => {
            const j = JSON.parse(body);
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ ok: true, type: j.box.type, ai: { nav: ['首页', '新闻', '关于'] } }));
        });
    });
    await new Promise(r => ai.listen(0, '127.0.0.1', r));
    const server = 'http://127.0.0.1:' + ai.address().port;
    cfgMap.aiServer = server;

    const context = { subscriptions: [] };
    ext.activate(context);
    const cmds = stub.commands.registered;
    add('注册了 4 个命令', Object.keys(cmds).length === 4, Object.keys(cmds).join(','));

    // 打开面板：没目录时弹选择框
    openDialog = [{ fsPath: DIR }];
    await cmds['boxEditor.open'](undefined);
    const panel = panels[0];
    add('建了面板并写进页面', !!panel && /Content-Security-Policy/.test(panel.webview.html)
        && /acquireVsCodeApi/.test(panel.webview.html) && panel.webview.html.indexOf(DIR.replace(/\\/g, '\\\\')) > 0);
    add('不再写全局目录设置', cfgMap.dir === '', cfgMap.dir);

    // 页面发来的读取
    await panel._onMsg({ type: 'fetch', id: 1, url: '/api/boxspec?dir=' + encodeURIComponent(DIR), method: 'GET', body: '' });
    const r1 = await lastResult(panel, 1);
    add('读取空目录回 empty', r1 && r1.data.ok === true && r1.data.empty === true, JSON.stringify(r1 && r1.data));

    // 页面发来的保存
    const spec = { page: { w: 1024, h: 800 }, boxes: [{ name: '导航栏', type: '导航', x: 0, y: 0, w: 1024, h: 60, pos: 'static' }] };
    await panel._onMsg({ type: 'fetch', id: 2, url: '/api/boxspec', method: 'POST', body: JSON.stringify({ dir: DIR, spec: spec }) });
    const r2 = await lastResult(panel, 2);
    add('保存落盘', r2 && r2.data.ok === true && r2.data.count === 1 && fs.existsSync(path.join(DIR, 'boxes.json')),
        JSON.stringify(r2 && r2.data));

    // 页面发来的三层规格：拒绝且不落盘
    const deep = { boxes: [{ name: 'a', type: '文字', children: [{ name: 'b', type: '文字', children: [{ name: 'c', type: '文字' }] }] }] };
    await panel._onMsg({ type: 'fetch', id: 3, url: '/api/boxspec', method: 'POST', body: JSON.stringify({ dir: DIR, spec: deep }) });
    const r3 = await lastResult(panel, 3);
    add('三层被拒', r3 && r3.data.ok === false && /只支持两层/.test(r3.data.reason), JSON.stringify(r3 && r3.data));

    // AI
    await panel._onMsg({
        type: 'fetch', id: 4, url: '/api/box_ai', method: 'POST',
        body: JSON.stringify({ box: { name: '导航栏', type: '导航', w: 1024, h: 60 }, instruction: '写 3 个栏目' })
    });
    const r4 = await lastResult(panel, 4);
    add('AI 走扩展端转发', r4 && r4.data.ok === true && r4.data.ai.nav.length === 3, JSON.stringify(r4 && r4.data));

    // AI 后端没开、且不许自动拉起
    cfgMap.aiServer = 'http://127.0.0.1:1';
    await panel._onMsg({ type: 'fetch', id: 5, url: '/api/box_ai', method: 'POST', body: JSON.stringify({ box: { type: '导航' }, instruction: 'x' }) });
    const r5 = await lastResult(panel, 5);
    add('后端没开时明说', r5 && r5.data.ok === false && /没开/.test(r5.data.reason), JSON.stringify(r5 && r5.data));
    cfgMap.aiServer = server;

    // 导出网页：扩展向页面要现场规格，页面回传后渲染成文件
    quickPick = { label: 'HTML', value: 'html' };
    saveDialog = { fsPath: OUT };
    const exporting = cmds['boxEditor.exportHtml']();
    let ask = null;
    for (let i = 0; i < 60 && !ask; i++) {
        ask = panel.webview.messages.find(m => m.type === 'requestSpec');
        await tick();
    }
    add('导出前向页面要规格', !!ask, JSON.stringify(panel.webview.messages.map(m => m.type)));
    if (ask) {
        await panel._onMsg({
            type: 'specResult', reqId: ask.reqId, error: '', dir: DIR,
            spec: { page: { w: 1024, h: 800 }, boxes: spec.boxes }
        });
    }
    await exporting;
    add('导出写出了网页文件', fs.existsSync(OUT) && fs.readFileSync(OUT, 'utf8').indexOf('<div class="page"') > 0,
        errors.join(' | '));
    add('导出后在编辑器里打开', shown.length === 1 && shown[0].fsPath === OUT, JSON.stringify(shown.map(d => d.fsPath)));

    // 页面导出 JSON 交给扩展存文件
    saveDialog = { fsPath: BLOB };
    await panel._onMsg({ type: 'blob', name: 'boxes.json', text: JSON.stringify(spec, null, 1) });
    await tick();
    add('导出 JSON 存成文件', fs.existsSync(BLOB) && JSON.parse(fs.readFileSync(BLOB, 'utf8')).boxes.length === 1);

    // 再次打开：复用同一个面板
    await cmds['boxEditor.open']({ fsPath: DIR });
    add('重复打开复用面板', panels.length === 1 && panel.revealed === 1, 'panels=' + panels.length);
    const relaid = panel.webview.messages.filter(m => m.type === 'setDir' && m.checkLayout === true);
    add('复用面板时带回目录并要求查布局', relaid.length === 1 && relaid[0].dir === DIR, JSON.stringify(relaid));

    // 目录来源改成活动编辑器：不再读全局 dir 设置，也不弹选择框
    stub.window.activeTextEditor = { document: { uri: { scheme: 'file', fsPath: path.join(DIR, 'index.html') } } };
    openDialog = null;
    await cmds['boxEditor.open'](undefined);
    const fromEditor = panel.webview.messages.filter(m => m.type === 'setDir' && m.dir === DIR);
    add('活动页面所在目录直接复用', fromEditor.length === 2, JSON.stringify(fromEditor.map(m => m.dir)));
    stub.window.activeTextEditor = undefined;

    // 启动后端命令：已经在跑就只提示
    await cmds['boxEditor.startBackend']();
    add('后端已在跑时只提示', infos.some(m => /已经在跑/.test(m)), infos.join(' | '));

    // 关掉面板后再开：新建
    panel.dispose();
    await cmds['boxEditor.open']({ fsPath: DIR });
    add('关掉后重开是新面板', panels.length === 2);

    ai.close();
    const bad = checks.filter(c => !c.pass);
    for (const c of checks) console.log((c.pass ? 'PASS ' : 'FAIL ') + c.name + (c.pass ? '' : '  ' + c.extra));
    console.log('合计 ' + checks.length + ' 项，失败 ' + bad.length + ' 项');
    process.exit(bad.length ? 1 : 0);
}

main().catch(e => {
    console.error('测试崩了：', e);
    process.exit(2);
});
