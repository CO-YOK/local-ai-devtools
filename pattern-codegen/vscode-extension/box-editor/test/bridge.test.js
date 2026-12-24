'use strict';
/**
 * 桥接实测：把页面按扩展的方式拼好（假 acquireVsCodeApi + 真桥接脚本），
 * 用无头 Edge 真跑一遍保存/AI/导出 JSON/回传规格，断言页面与扩展端两侧都通。
 * 跑法：node test/bridge.test.js
 */
const assert = require('assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const host = require('../host');

const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const ROOT = path.join(__dirname, '..');
const DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'box_bridge_'));

const FAKE_API = `
window.__sent = [];
window.__nativeFetch = window.fetch.bind(window);
window.acquireVsCodeApi = function () {
    return {
        postMessage: function (m) {
            window.__sent.push(m);
            window.__nativeFetch('/__msg', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(m)
            }).then(function (r) { return r.json(); }).then(function (j) {
                (j.deliver || []).forEach(function (d) { window.postMessage(d, '*'); });
            }).catch(function () {});
        }
    };
};
`;

const DRIVER = `
(async function () {
    const out = { steps: [], errors: [] };
    const wait = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
    const M = function () { return document.getElementById('msg').textContent; };
    const rec = function (k, v) { out.steps.push({ k: k, v: v }); };
    try {
        rec('initDir', document.getElementById('dir').value);
        document.getElementById('btnAdd').click();
        await wait(40);
        if (!S.sel) { S.sel = S.boxes[0]; render(); syncForm(); }
        rec('boxesAfterAdd', S.boxes.length);
        rec('selName', S.sel && S.sel.name);
        document.getElementById('btnSave').click();
        await wait(250);
        rec('saveMsg', M());

        const dirEl = document.getElementById('dir');
        const good = dirEl.value;
        dirEl.value = good + '_没有这个目录';
        document.getElementById('btnSave').click();
        await wait(250);
        rec('badDirMsg', M());
        dirEl.value = good;

        S.sel.type = '列表';
        render();
        syncForm();
        document.getElementById('aiReq').value = '写 3 条校园新闻';
        document.getElementById('btnAi').click();
        await wait(350);
        rec('aiMsg', M());
        rec('aiOut', document.getElementById('aiOut').textContent);
        document.getElementById('btnAiUse').click();
        await wait(60);
        rec('aiAfterUse', S.sel.ai ? JSON.stringify(S.sel.ai) : '');
        rec('useMsg', M());

        document.getElementById('btnExport').click();
        await wait(250);
        rec('exportMsg', M());

        document.getElementById('btnSave').click();
        await wait(250);
        rec('saveMsg2', M());
        rec('sentKinds', window.__sent.map(function (m) { return m.type; }).join(','));
    } catch (e) {
        out.errors.push(String((e && e.stack) || e));
    }
    var pre = document.createElement('pre');
    pre.id = '__result';
    pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
})();
`;

function unescapeHtml(s) {
    return s.replace(/&quot;/g, '"').replace(/&#39;/g, "'")
        .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
}

/** 异步起 Edge：同步 spawn 会堵死本进程的 HTTP 服务，页面就永远加载不出来 */
function runEdge(args, timeoutMs) {
    return new Promise((resolve, reject) => {
        const child = spawn(EDGE, args, { windowsHide: true });
        let out = '';
        child.stdout.on('data', d => { out += d; });
        child.stderr.on('data', () => {});
        const timer = setTimeout(() => {
            child.kill('SIGKILL');
            reject(new Error('Edge 超时 ' + Math.round(timeoutMs / 1000) + ' 秒'));
        }, timeoutMs);
        child.on('error', e => {
            clearTimeout(timer);
            reject(e);
        });
        child.on('close', () => {
            clearTimeout(timer);
            resolve(out);
        });
    });
}

async function main() {
    const html = fs.readFileSync(path.join(ROOT, 'media', 'box_editor.html'), 'utf8');
    const bridge = fs.readFileSync(path.join(ROOT, 'webview_bridge.js'), 'utf8');
    const nonce = 'BRIDGE123';
    const built = host.buildHtml({
        html: html,
        bridge: FAKE_API + '\n' + bridge,
        nonce: nonce,
        cspSource: 'vscode-resource:',
        connectSrc: "'self'",
        init: { dir: DIR }
    }).replace('</body>', '<script nonce="' + nonce + '">' + DRIVER + '</script></body>');

    const rec = { saves: [], blobs: [], specs: [], ai: [] };
    const outbox = [];
    let asked = false;

    const server = http.createServer((req, res) => {
        if (req.method === 'GET' && req.url === '/') {
            res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
            return res.end(built);
        }
        if (req.method === 'POST' && req.url === '/__msg') {
            let body = '';
            req.on('data', c => { body += c; });
            return req.on('end', () => {
                const m = JSON.parse(body);
                const deliver = outbox.splice(0);
                if (m.type === 'fetch') {
                    const route = String(m.url).split('?')[0];
                    if (route === '/api/box_ai') {
                        const r = JSON.parse(m.body);
                        rec.ai.push(r);
                        if (!asked) {
                            asked = true;
                            outbox.push({ type: 'requestSpec', reqId: 7 });
                        }
                        deliver.push({
                            type: 'fetchResult', id: m.id,
                            data: { ok: true, type: r.box.type, ai: { items: ['校园要闻', '社团活动', '通知公告'] } }
                        });
                    } else {
                        const data = host.handleApi(m.url, m.method, m.body);
                        if (m.method === 'POST' && data.ok) rec.saves.push(JSON.parse(m.body));
                        deliver.push({ type: 'fetchResult', id: m.id, data: data });
                    }
                } else if (m.type === 'specResult') {
                    rec.specs.push(m);
                } else if (m.type === 'blob') {
                    rec.blobs.push(m);
                }
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ deliver: deliver }));
            });
        }
        res.writeHead(404);
        res.end();
    });
    await new Promise(r => server.listen(0, '127.0.0.1', r));
    const url = 'http://127.0.0.1:' + server.address().port + '/';

    const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'box_edge_'));
    let dom = '';
    try {
        let chromium;
        try { ({chromium} = require('playwright-core')); } catch {}
        if (!chromium) {
            dom = await runEdge([
                '--headless=new', '--disable-gpu', '--no-first-run', '--dump-dom',
                '--virtual-time-budget=25000', '--user-data-dir=' + profile, url
            ], 120000);
        } else {
            const browser = await chromium.launch({channel:'msedge'});
            try {
                const page = await browser.newPage();
                await page.goto(url);
                await page.waitForSelector('#__result',{state:'attached',timeout:30000});
                dom = await page.content();
            } finally { await browser.close(); }
        }
    } finally {
        server.close();
    }

    const mm = dom.match(/<pre id="__result">([\s\S]*?)<\/pre>/);
    assert.ok(mm, '页面没跑完，dump 里没有结果块：' + dom.slice(-600));
    const out = JSON.parse(unescapeHtml(mm[1]));
    const step = k => (out.steps.find(s => s.k === k) || {}).v;

    const checks = [];
    const add = (name, cond, extra) => checks.push({ name: name, pass: !!cond, extra: extra || '' });

    add('页面无异常', out.errors.length === 0, out.errors.join(' | '));
    add('初始目录注进输入框', step('initDir') === DIR, String(step('initDir')));
    add('新增了一个盒模型', step('boxesAfterAdd') === 1);
    add('保存走扩展端落盘', /已保存 1 个盒模型/.test(String(step('saveMsg'))), String(step('saveMsg')));
    add('目录不存在时页面收到原因', /目录不存在/.test(String(step('badDirMsg'))), String(step('badDirMsg')));
    add('AI 结果停在待采用区', /出好了/.test(String(step('aiMsg'))) && /校园要闻/.test(String(step('aiOut'))),
        String(step('aiMsg')) + ' / ' + String(step('aiOut')));
    add('采用后写进盒模型', /校园要闻/.test(String(step('aiAfterUse'))), String(step('aiAfterUse')));
    add('导出 JSON 交给扩展端', rec.blobs.length === 1 && rec.blobs[0].name === 'boxes.json', JSON.stringify(rec.blobs));
    add('导出的 JSON 带 ai 字段', (() => {
        if (!rec.blobs.length) return false;
        const j = JSON.parse(rec.blobs[0].text);
        return Array.isArray(j.boxes) && j.boxes[0].ai && j.boxes[0].ai.items.length === 3;
    })());
    add('第二次保存带上 ai', rec.saves.length === 2
        && rec.saves[1].spec.boxes[0].ai && rec.saves[1].spec.boxes[0].ai.items.length === 3,
        JSON.stringify(rec.saves.map(s => s.spec.boxes[0].ai || null)));
    add('落盘文件与页面一致', (() => {
        const j = host.loadBoxspec(DIR);
        return j.ok && j.spec.boxes.length === 1 && j.spec.boxes[0].type === '列表'
            && j.spec.boxes[0].ai && j.spec.boxes[0].ai.items.length === 3;
    })());
    add('扩展端要规格时页面回传', rec.specs.length === 1 && rec.specs[0].reqId === 7
        && rec.specs[0].spec && rec.specs[0].spec.boxes.length === 1 && rec.specs[0].dir === DIR,
        JSON.stringify(rec.specs));
    add('AI 请求带上了盒模型与指令', rec.ai.length === 1 && rec.ai[0].box.type === '列表'
        && rec.ai[0].instruction === '写 3 条校园新闻', JSON.stringify(rec.ai));
    const kinds = String(step('sentKinds')).split(',');
    add('页面只发 fetch/blob/specResult', kinds.every(k => ['fetch', 'blob', 'specResult'].indexOf(k) >= 0)
        && kinds.indexOf('fetch') >= 0 && kinds.indexOf('blob') >= 0 && kinds.indexOf('specResult') >= 0,
        String(step('sentKinds')));

    const bad = checks.filter(c => !c.pass);
    for (const c of checks) console.log((c.pass ? 'PASS ' : 'FAIL ') + c.name + (c.pass ? '' : '  ' + c.extra));
    console.log('合计 ' + checks.length + ' 项，失败 ' + bad.length + ' 项');
    process.exit(bad.length ? 1 : 0);
}

main().catch(e => {
    console.error('测试崩了：', e);
    process.exit(2);
});
