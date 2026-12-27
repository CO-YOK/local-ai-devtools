(function () {
    'use strict';
    // 页面被塞进 VS Code 面板后没有服务器可 fetch：把页面原有的两个接口转给扩展端，
    // 其余行为（画布、填充、框选、排列、AI 面板）一个字都不改。
    const vscode = acquireVsCodeApi();
    window.sendBrand = brand => vscode.postMessage({type:'designLogo',brand});
    const init = window.__boxEditorInit || {};
    let seq = 0;
    const pending = new Map();
    const blobMap = new Map();
    let initDir = typeof init.dir === 'string' ? init.dir : '';

    window.fetch = function (url, opts) {
        return new Promise(function (resolve, reject) {
            const id = ++seq;
            pending.set(id, { resolve: resolve, reject: reject });
            vscode.postMessage({
                type: 'fetch',
                id: id,
                url: String(url),
                method: (opts && opts.method) || 'GET',
                body: (opts && opts.body) || ''
            });
        });
    };

    function applyDir(dir) {
        const el = document.getElementById('dir');
        if (el) el.value = dir || '';
    }

    function currentDir() {
        const el = document.getElementById('dir');
        return el ? el.value.trim() : '';
    }

    function takeSpec() {
        let spec = null;
        let error = '';
        try {
            error = window.commitInputs() || '';
            if (!error) spec = window.spec();
        } catch (e) {
            error = String((e && e.message) || e);
        }
        return { type: 'specResult', spec: spec, error: error, dir: currentDir() };
    }

    window.addEventListener('message', function (ev) {
        const m = ev.data;
        if (!m || typeof m !== 'object') return;
        if (m.type === 'fetchResult') {
            const p = pending.get(m.id);
            if (!p) return;
            pending.delete(m.id);
            if (m.error) {
                p.reject(new Error(m.error));
            } else {
                p.resolve({
                    ok: true,
                    status: 200,
                    json: function () { return Promise.resolve(m.data); }
                });
            }
        } else if (m.type === 'setDir') {
            if (m.checkLayout && currentDir() && currentDir() !== m.dir && takeSpec().spec?.boxes?.length) {
                window.msg('仍在编辑 ' + currentDir() + ' 的布局。请先保存，再选择目录并读取 ' + m.dir, true);
                return;
            }
            initDir = m.dir || '';
            applyDir(initDir);
        } else if (m.type === 'requestSpec') {
            const r = takeSpec();
            r.reqId = m.reqId;
            vscode.postMessage(r);
        }
    });

    // 页面里的「导出 JSON」是 blob 下载，webview 里下不下来：改成让扩展端存文件
    const origCreate = URL.createObjectURL.bind(URL);
    const origRevoke = URL.revokeObjectURL.bind(URL);
    const origClick = HTMLAnchorElement.prototype.click;
    URL.createObjectURL = function (blob) {
        const u = origCreate(blob);
        blobMap.set(u, blob);
        return u;
    };
    URL.revokeObjectURL = function (u) {
        blobMap.delete(u);
        return origRevoke(u);
    };
    HTMLAnchorElement.prototype.click = function () {
        const blob = blobMap.get(this.href);
        if (blob) {
            const name = this.download || 'boxes.json';
            blob.text().then(function (t) {
                vscode.postMessage({ type: 'blob', name: name, text: t });
            });
            return;
        }
        return origClick.apply(this, arguments);
    };

    if (initDir) {
        if (document.getElementById('dir')) {
            applyDir(initDir);
        } else {
            document.addEventListener('DOMContentLoaded', function () { applyDir(initDir); });
        }
    }
})();
