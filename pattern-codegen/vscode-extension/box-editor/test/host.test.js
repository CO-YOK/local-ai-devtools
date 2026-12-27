'use strict';
/** host.js 的实测：读写校验、AI 转发、渲染、webview 页面拼装。跑法：node test/host.test.js */
const assert = require('assert');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');
const host = require('../host');

const TOOL = process.env.PCG_TOOL_DIR || path.resolve(__dirname, '../../..');
const results = [];

function ok(name, cond, extra) {
    results.push({ name: name, pass: !!cond, extra: extra || '' });
}

function tmpdir(tag) {
    return fs.mkdtempSync(path.join(os.tmpdir(), 'box_editor_test_' + tag + '_'));
}

function box(name, extra) {
    return Object.assign({ name: name, type: '文字', x: 0, y: 0, w: 100, h: 50, pos: 'static' }, extra || {});
}

async function main() {
    // ---- 路径与读取 ----
    const d1 = tmpdir('read');
    ok('空目录读不到文件', host.loadBoxspec(d1).empty === true);
    ok('不存在的目录被拒', host.loadBoxspec(d1 + '_没有').ok === false);
    fs.writeFileSync(path.join(d1, 'boxes.json'), 'not json', 'utf8');
    ok('坏 JSON 被拒', host.loadBoxspec(d1).reason === '盒模型文件读不出来');
    fs.writeFileSync(path.join(d1, 'boxes.json'), '[1,2]', 'utf8');
    ok('数组规格被拒', host.loadBoxspec(d1).reason === '盒模型文件格式不对');
    ok('文件当目录被拒', host.boxspecPath(path.join(d1, 'boxes.json')) === '');

    // ---- 保存与两层/300 ----
    const d2 = tmpdir('save');
    const spec = { page: { w: 1024, h: 800 }, boxes: [box('一'), box('二', { children: [box('二-子')] })] };
    const s1 = host.saveBoxspec(d2, spec);
    ok('保存成功并数含子级', s1.ok === true && s1.count === 3, JSON.stringify(s1));
    const back = host.loadBoxspec(d2);
    ok('读回来一致', back.ok && back.spec.boxes.length === 2 && back.spec.boxes[1].children.length === 1);

    const three = { boxes: [box('一', { children: [box('子', { children: [box('孙')] })] })] };
    fs.writeFileSync(path.join(d1, 'boxes.json'), JSON.stringify(three));
    ok('读取也拒绝三层布局', !host.loadBoxspec(d1).ok);
    const rename = fs.renameSync;
    try {
        fs.renameSync = () => { throw Error('模拟文件被占用'); };
        ok('替换失败保留原布局', !host.saveBoxspec(d2, {boxes: []}).ok &&
            host.loadBoxspec(d2).spec.boxes.length === 2);
    } finally { fs.renameSync = rename; }
    const s2 = host.saveBoxspec(d2, three);
    ok('三层被拒且不落盘', s2.ok === false && /只支持两层/.test(s2.reason) && host.loadBoxspec(d2).spec.boxes.length === 2,
        JSON.stringify(s2));

    const many = { boxes: [] };
    for (let i = 0; i < 301; i++) many.boxes.push(box('b' + i));
    const s3 = host.saveBoxspec(d2, many);
    ok('超过 300 被拒', s3.ok === false && /上限 300/.test(s3.reason), JSON.stringify(s3));

    ok('null 盒模型被拒', host.saveBoxspec(d2, { boxes: [null] }).ok === false);
    ok('children 非数组被拒', host.saveBoxspec(d2, { boxes: [box('一', { children: 'x' })] }).ok === false);
    ok('boxes 非数组被拒', host.saveBoxspec(d2, { boxes: {} }).reason === '盒模型内容格式不对');
    ok('目录不存在时保存被拒', host.saveBoxspec(d2 + '_没有', { boxes: [] }).reason === '目录不存在');
    ok('保存后文件没被坏规格覆盖', host.loadBoxspec(d2).spec.boxes.length === 2);

    // ---- 页面发来的请求 ----
    const d3 = tmpdir('api');
    const g1 = host.handleApi('/api/boxspec?dir=' + encodeURIComponent(d3), 'GET', '');
    ok('GET 空目录返回 empty', g1.ok === true && g1.empty === true);
    const p1 = host.handleApi('/api/boxspec', 'POST', JSON.stringify({ dir: d3, spec: { boxes: [box('一')] } }));
    ok('POST 落盘', p1.ok === true && p1.count === 1, JSON.stringify(p1));
    const g2 = host.handleApi('/api/boxspec?dir=' + encodeURIComponent(d3), 'GET', '');
    ok('GET 读到刚存的', g2.ok && g2.spec.boxes[0].name === '一');
    ok('未知路由被拒', host.handleApi('/api/别的', 'GET', '').ok === false);
    ok('坏请求体被拒', host.handleApi('/api/boxspec', 'POST', '{').reason === '请求格式错误');

    // ---- AI 转发：桩后端 ----
    let mode = 'ok';
    const stub = http.createServer((req, res) => {
        if (req.url === '/api/health') {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            return res.end(JSON.stringify({ ok: true, ai: { state: 'ready' } }));
        }
        if (req.url === '/api/box_ai') {
            if (mode === 'old') {
                res.writeHead(404, { 'Content-Type': 'text/html' });
                return res.end('<html>404</html>');
            }
            let body = '';
            req.on('data', c => { body += c; });
            return req.on('end', () => {
                const j = JSON.parse(body);
                res.writeHead(200, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ ok: true, type: j.box.type, ai: { items: ['甲', '乙'] } }));
            });
        }
        res.writeHead(404);
        res.end();
    });
    await new Promise(r => stub.listen(0, '127.0.0.1', r));
    const url = 'http://127.0.0.1:' + stub.address().port;

    ok('health 探到桩后端', (await host.health(url)) !== null);
    const ai1 = await host.callBoxAi(url, { box: { type: '列表' }, instruction: '写 2 条' });
    ok('box_ai 转发拿到内容', ai1.ok === true && ai1.ai.items.length === 2, JSON.stringify(ai1));
    mode = 'old';
    const ai2 = await host.callBoxAi(url, { box: { type: '列表' }, instruction: 'x' });
    ok('旧后端给出重启提示', ai2.ok === false && /旧版本/.test(ai2.reason), JSON.stringify(ai2));
    const ai3 = await host.callBoxAi('http://127.0.0.1:1', { box: {}, instruction: 'x' });
    ok('后端没开时明说', ai3.ok === false && /没开/.test(ai3.reason), JSON.stringify(ai3));
    ok('waitHealth 等得到', (await host.waitHealth(url, 3000)) !== null);
    stub.close();

    // ---- 渲染成网页 ----
    const spec2 = {
        page: { w: 1024, h: 800 },
        boxes: [
            { name: '顶部导航', type: '导航', x: 20, y: 20, w: 760, h: 56, pos: 'static',
              ai: { nav: ['校园要闻', '社团活动', '通知公告'] } },
            { name: '新闻列表', type: '列表', x: 20, y: 92, w: 760, h: 200, pos: 'static' }
        ]
    };
    const d4 = tmpdir('render');
    // 目录里放一份「上一题残留」的 内容.json：导出不该读它（网页版三级回退留下的坑）
    fs.writeFileSync(path.join(d4, '内容.json'), JSON.stringify({
        brand: '上一题残留的公司', title: '上一题残留的标题', news: '上一题残留的新闻'
    }, null, 1), 'utf8');
    const outH = path.join(d4, 'export.html');
    const r1 = await host.renderToFile({ toolDir: TOOL, spec: spec2, stack: 'html', out: outH });
    ok('html 渲染成功', r1.ok === true && fs.existsSync(outH) && fs.readFileSync(outH, 'utf8').indexOf('<div class="page"') > 0,
        JSON.stringify(r1));
    const t1 = fs.existsSync(outH) ? fs.readFileSync(outH, 'utf8') : '';
    ok('AI 内容进了导出', t1.indexOf('校园要闻') > 0 && t1.indexOf('社团活动') > 0);
    ok('目录里的 内容.json 不渗进导出', t1.indexOf('上一题残留') < 0 && t1.indexOf('<title>') > 0,
        (t1.match(/<title>.*?<\/title>/) || [''])[0]);
    const outV = path.join(d4, 'export_vue.html');
    const r2 = await host.renderToFile({ toolDir: TOOL, spec: spec2, stack: 'vue', out: outV });
    ok('vue 渲染成功并报运行库', r2.ok === true && (r2.files || []).some(f => /vue-2\.7\.16\.min\.js$/.test(f)),
        JSON.stringify(r2));
    const r3 = await host.renderToFile({ toolDir: TOOL, spec: { boxes: 'x' }, stack: 'html', out: path.join(d4, '坏.html') });
    ok('坏规格不生成文件', r3.ok === false && !fs.existsSync(path.join(d4, '坏.html')), JSON.stringify(r3));
    ok('pickPython 找到解释器', fs.existsSync(host.pickPython(TOOL)), host.pickPython(TOOL));

    // ---- webview 页面拼装 ----
    const html = fs.readFileSync(path.join(__dirname, '..', 'media', 'box_editor.html'), 'utf8');
    const bridge = fs.readFileSync(path.join(__dirname, '..', 'webview_bridge.js'), 'utf8');
    const built = host.buildHtml({ html: html, bridge: bridge, nonce: 'NONCE123', cspSource: 'vscode-resource:', init: { dir: 'D:\\盒模型' } });
    ok('CSP 用 nonce 且默认拒绝', built.indexOf("default-src 'none'") > 0 && built.indexOf("script-src 'nonce-NONCE123'") > 0);
    ok('桥接脚本在页面脚本之前', built.indexOf('acquireVsCodeApi') > 0
        && built.indexOf('acquireVsCodeApi') < built.indexOf('function spec()'));
    ok('初始目录注进页面', built.indexOf('window.__boxEditorInit = {"dir":"D:\\\\盒模型"}') > 0, built.slice(0, 400));
    ok('页面脚本与样式都带 nonce', (built.match(/<script nonce="NONCE123">/g) || []).length === 3
        && built.indexOf('<style nonce="NONCE123">') > 0);
    let threw = false;
    try { host.buildHtml({ html: '<html></html>', bridge: '', nonce: 'n', cspSource: '' }); } catch (e) { threw = true; }
    ok('缺 head 的页面被拒', threw === true);

    const bad = results.filter(r => !r.pass);
    for (const r of results) console.log((r.pass ? 'PASS ' : 'FAIL ') + r.name + (r.extra && !r.pass ? '  ' + r.extra : ''));
    console.log('合计 ' + results.length + ' 项，失败 ' + bad.length + ' 项');
    process.exit(bad.length ? 1 : 0);
}

main().catch(e => {
    console.error('测试崩了：', e);
    process.exit(2);
});
