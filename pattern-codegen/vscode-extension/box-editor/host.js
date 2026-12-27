'use strict';
/**
 * 扩展端逻辑：盒模型文件读写与校验、AI 后端转发、渲染成网页。
 * 这里不 require('vscode')，所以能直接在 Node 里跑测试。
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const https = require('https');
const { spawn } = require('child_process');

const BOXSPEC_NAME = 'boxes.json';
const BOXSPEC_MAX = 200000;
const MAX_BOXES = 300;

function boxspecPath(dir) {
    const d = String(dir || '').trim().replace(/^["']|["']$/g, '');
    if (!d) return '';
    let abs;
    try { abs = path.resolve(d); } catch (e) { return ''; }
    try {
        if (!fs.statSync(abs).isDirectory()) return '';
    } catch (e) {
        return '';
    }
    return path.join(abs, BOXSPEC_NAME);
}

function loadBoxspec(dir) {
    const fp = boxspecPath(dir);
    if (!fp) return { ok: false, reason: '目录不存在' };
    if (!fs.existsSync(fp)) return { ok: true, empty: true };
    let raw;
    try {
        raw = fs.readFileSync(fp, 'utf8');
    } catch (e) {
        return { ok: false, reason: '盒模型文件读不出来' };
    }
    if (raw.length > BOXSPEC_MAX) return { ok: false, reason: '盒模型文件太大' };
    let spec;
    try {
        spec = JSON.parse(raw.replace(/^\uFEFF/, ''));
    } catch (e) {
        return { ok: false, reason: '盒模型文件读不出来' };
    }
    if (!spec || typeof spec !== 'object' || Array.isArray(spec)) {
        return { ok: false, reason: '盒模型文件格式不对' };
    }
    const validation = validateSpec(spec);
    if (!validation.ok) return validation;
    return { ok: true, spec: spec, path: fp };
}

function checkBoxes(boxes, depth, prefix) {
    depth = depth || 1;
    prefix = prefix || '';
    if (!Array.isArray(boxes)) return ['盒模型内容格式不对', 0];
    let total = 0;
    for (let i = 0; i < boxes.length; i++) {
        const b = boxes[i];
        const where = prefix + '第 ' + (i + 1) + ' 个';
        if (!b || typeof b !== 'object' || Array.isArray(b)) return [where + '不是盒模型对象', 0];
        total += 1;
        const kids = b.children;
        if (kids === undefined || kids === null) continue;
        if (!Array.isArray(kids)) {
            return [where + '「' + (b.name || '') + '」的 children 不是数组', 0];
        }
        if (depth >= 2 && kids.length) {
            return [where + '「' + (b.name || '') + '」的子级还有子级：目前只支持两层', 0];
        }
        const r = checkBoxes(kids, depth + 1, where + '的子级');
        if (r[0]) return [r[0], 0];
        total += r[1];
    }
    return [null, total];
}

function validateSpec(spec) {
    if (!spec || typeof spec !== 'object' || Array.isArray(spec) || !Array.isArray(spec.boxes)) {
        return { ok: false, reason: '盒模型内容格式不对' };
    }
    const r = checkBoxes(spec.boxes);
    if (r[0]) return { ok: false, reason: r[0] };
    if (r[1] > MAX_BOXES) {
        return { ok: false, reason: '盒模型太多（上限 ' + MAX_BOXES + '，含子级）' };
    }
    return { ok: true, count: r[1] };
}

function saveBoxspec(dir, spec) {
    const fp = boxspecPath(dir);
    if (!fp) return { ok: false, reason: '目录不存在' };
    const validation = validateSpec(spec);
    if (!validation.ok) return validation;
    const body = JSON.stringify(spec, null, 1);
    if (body.length > BOXSPEC_MAX) return { ok: false, reason: '盒模型内容太大' };
    const tmp = fp + '.' + require('crypto').randomUUID() + '.tmp';
    try {
        fs.writeFileSync(tmp, body, { encoding: 'utf8', flag: 'wx' });
        fs.renameSync(tmp, fp);
    } catch (e) {
        try { fs.unlinkSync(tmp); } catch {}
        return { ok: false, reason: '写不进去：' + e.message };
    }
    return { ok: true, path: fp, count: validation.count };
}

/** 页面发来的 /api/boxspec 请求；/api/box_ai 由 extension.js 单独处理（要等后端） */
function handleApi(url, method, bodyText) {
    const u = String(url || '');
    const route = u.split('?')[0];
    if (route !== '/api/boxspec') {
        return { ok: false, reason: '这个扩展不提供 ' + (route || '空地址') };
    }
    if (String(method || 'GET').toUpperCase() === 'GET') {
        const q = u.indexOf('?') >= 0 ? new URLSearchParams(u.slice(u.indexOf('?') + 1)) : new URLSearchParams('');
        return loadBoxspec(q.get('dir') || '');
    }
    let req;
    try {
        req = JSON.parse(bodyText || '{}');
    } catch (e) {
        return { ok: false, reason: '请求格式错误' };
    }
    if (!req || typeof req !== 'object') return { ok: false, reason: '请求格式错误' };
    return saveBoxspec(req.dir, req.spec);
}

function request(urlStr, opts) {
    opts = opts || {};
    const method = opts.method || 'GET';
    const timeout = opts.timeout || 180000;
    return new Promise((resolve, reject) => {
        let u;
        try {
            u = new URL(urlStr);
        } catch (e) {
            return reject(new Error('地址不对：' + urlStr));
        }
        const mod = u.protocol === 'https:' ? https : http;
        const data = opts.body === undefined || opts.body === null
            ? null : Buffer.from(JSON.stringify(opts.body), 'utf8');
        const req = mod.request({
            hostname: u.hostname,
            port: u.port || (u.protocol === 'https:' ? 443 : 80),
            path: u.pathname + (u.search || ''),
            method: method,
            headers: data ? { 'Content-Type': 'application/json', 'Content-Length': data.length } : {}
        }, res => {
            const chunks = [];
            res.on('data', c => chunks.push(c));
            res.on('end', () => {
                const text = Buffer.concat(chunks).toString('utf8');
                let json = null;
                try { json = JSON.parse(text); } catch (e) { json = null; }
                resolve({ status: res.statusCode, text: text, json: json });
            });
        });
        req.setTimeout(timeout, () => {
            req.destroy(new Error('超时 ' + Math.round(timeout / 1000) + ' 秒'));
        });
        req.on('error', reject);
        if (data) req.write(data);
        req.end();
    });
}

function base(serverUrl) {
    return String(serverUrl || '').replace(/\/+$/, '');
}

async function health(serverUrl, timeout) {
    try {
        const r = await request(base(serverUrl) + '/api/health', { timeout: timeout || 3000 });
        return r.json && r.json.ok ? r.json : null;
    } catch (e) {
        return null;
    }
}

async function waitHealth(serverUrl, totalMs, stepMs) {
    const deadline = Date.now() + (totalMs || 90000);
    const step = stepMs || 1500;
    for (;;) {
        const h = await health(serverUrl);
        if (h) return h;
        if (Date.now() >= deadline) return null;
        await new Promise(r => setTimeout(r, step));
    }
}

async function callBoxAi(serverUrl, req, timeout) {
    const url = base(serverUrl) + '/api/box_ai';
    let r;
    try {
        r = await request(url, { method: 'POST', body: req, timeout: timeout || 180000 });
    } catch (e) {
        return { ok: false, reason: 'AI 后端没开（' + base(serverUrl) + '）：先运行 pattern-codegen 的 启动.bat' };
    }
    if (r.json && typeof r.json === 'object' && !Array.isArray(r.json)) return r.json;
    if (r.status === 404) {
        return { ok: false, reason: 'AI 后端没有 /api/box_ai：那个后端是旧版本，重启一次 pattern-codegen 的后端' };
    }
    return { ok: false, reason: 'AI 后端返回 ' + r.status };
}

/** 渲染用哪个 python：跟后端一样先看 ai/runtime_config.json，再退回 py312 */
function pickPython(toolDir) {
    const dir = String(toolDir || '');
    try {
        const cfg = JSON.parse(fs.readFileSync(path.join(dir, 'ai', 'runtime_config.json'), 'utf8'));
        const p = String(cfg.python || '').replace(/\//g, path.sep);
        if (p) {
            const full = path.isAbsolute(p) ? p : path.join(dir, p);
            if (fs.existsSync(full)) return full;
        }
    } catch (e) { /* 没有配置就用后备 */ }
    const fallback = path.join(dir, 'ai', 'py312', 'python.exe');
    return fs.existsSync(fallback) ? fallback : 'python';
}

/** 现场规格 → 网页文件；规格不成立/渲染失败都返回 {ok:false, reason} */
function renderToFile(o) {
    return new Promise(resolve => {
        const toolDir = String(o.toolDir || '');
        const out = path.resolve(String(o.out || ''));
        const tmp = path.join(os.tmpdir(), 'box_editor_spec_' + process.pid + '_' + Date.now() + '.json');
        const done = (v) => {
            try { fs.unlinkSync(tmp); } catch (e) { /* 临时文件删不掉不影响结果 */ }
            resolve(v);
        };
        try {
            fs.writeFileSync(tmp, JSON.stringify(o.spec, null, 1), 'utf8');
        } catch (e) {
            return done({ ok: false, reason: '写临时规格失败：' + e.message });
        }
        const py = o.python || pickPython(toolDir);
        const args = [path.join(__dirname, 'render_cli.py'), '--tool', toolDir, '--spec', tmp,
            '--stack', o.stack === 'vue' ? 'vue' : 'html', '--out', out];
        if (o.topic) args.push('--topic', o.topic);
        const child = spawn(py, args, {
            cwd: toolDir,
            env: Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8' }),
            windowsHide: true
        });
        let so = '';
        let se = '';
        child.stdout.on('data', d => { so += d; });
        child.stderr.on('data', d => { se += d; });
        child.on('error', e => done({ ok: false, reason: '跑不起渲染器（' + py + '）：' + e.message }));
        child.on('close', code => {
            if (code !== 0) {
                return done({ ok: false, reason: '渲染器退出码 ' + code + '：' + (se || so).trim().slice(-400) });
            }
            const line = so.trim().split('\n').pop() || '';
            try {
                return done(JSON.parse(line));
            } catch (e) {
                return done({ ok: true, out: out, files: [], raw: so.trim() });
            }
        });
    });
}

/** 把页面塞进 webview：CSP 用 nonce，桥接脚本插在页面脚本之前 */
function buildHtml(o) {
    const nonce = String(o.nonce || '');
    const cspSource = String(o.cspSource || '');
    const connect = o.connectSrc || "'none'";
    const csp = '<meta http-equiv="Content-Security-Policy" content="'
        + "default-src 'none'; "
        + 'img-src ' + cspSource + ' data: blob:; '
        + "style-src 'nonce-" + nonce + "'; style-src-attr 'unsafe-inline'; "
        + "script-src 'nonce-" + nonce + "'; "
        + 'font-src ' + cspSource + ' data:; '
        + 'connect-src ' + connect + ';">';
    const init = JSON.stringify(o.init || {}).replace(/</g, '\\u003c');
    let html = String(o.html || '');
    if (html.indexOf('<head>') < 0) throw new Error('页面里没有 <head>');
    if (html.indexOf('<style>') < 0) throw new Error('页面里没有 <style>');
    if (html.indexOf('<script>') < 0) throw new Error('页面里没有 <script>');
    if (String(o.bridge || '').indexOf('</script') >= 0) throw new Error('桥接脚本里不能有 </script');
    html = html.replace('<head>', '<head>\n' + csp);
    html = html.replace('<style>', '<style nonce="' + nonce + '">');
    html = html.replace('<script>',
        '<script nonce="' + nonce + '">window.__boxEditorInit = ' + init + ';</script>\n'
        + '<script nonce="' + nonce + '">\n' + o.bridge + '\n</script>\n'
        + '<script nonce="' + nonce + '">');
    return html;
}

module.exports = {
    BOXSPEC_NAME: BOXSPEC_NAME,
    BOXSPEC_MAX: BOXSPEC_MAX,
    MAX_BOXES: MAX_BOXES,
    boxspecPath: boxspecPath,
    loadBoxspec: loadBoxspec,
    checkBoxes: checkBoxes,
    saveBoxspec: saveBoxspec,
    handleApi: handleApi,
    health: health,
    waitHealth: waitHealth,
    callBoxAi: callBoxAi,
    pickPython: pickPython,
    renderToFile: renderToFile,
    buildHtml: buildHtml
};
