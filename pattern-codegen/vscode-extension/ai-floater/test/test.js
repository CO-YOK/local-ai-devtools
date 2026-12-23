const Module = require('module');
const path = require('path');
const assert = require('assert');
const origResolve = Module._resolveFilename;
Module._resolveFilename = function (request, ...rest) {
  if (request === 'vscode') return path.join(__dirname, 'vscode_stub.js');
  return origResolve.call(this, request, ...rest);
};

const vscode = require('./vscode_stub.js');
const cp = require('child_process');
let spawned = null;
cp.spawn = (cmd, args, opts) => { spawned = { cmd, args, opts }; return { unref() {} }; };

const TOOL = 'G:\\Tools\\pattern-codegen';
const ext = require(path.join(__dirname, '..', 'extension.js'));
let cmdFn;
ext.activate({ subscriptions: [{ dispose() {} }] });
// registerCommand 被 stub 记录在 __calls.cmds
cmdFn = vscode.__calls.cmds[0].fn;
assert.strictEqual(vscode.__calls.cmds[0].id, 'aiFloater.open');
assert.strictEqual(spawned, null, 'activate 不应启动任何进程');

const uri = (p) => ({ scheme: 'file', fsPath: p });
let n = 0;
function ok(name) { n++; console.log('  ok', n, name); }

(async () => {
  // 1. 右键编辑器：传入 .c 的 Uri
  await cmdFn(uri('G:\\讨论\\浮窗测试\\t1.c'));
  assert.strictEqual(spawned.cmd, path.join(TOOL, 'ai', 'py312', 'pythonw.exe'));
  assert.deepStrictEqual(spawned.args, [path.join(TOOL, 'ai浮窗.pyw'), 'G:\\讨论\\浮窗测试\\t1.c']);
  assert.strictEqual(spawned.opts.detached, true);
  assert.strictEqual(spawned.opts.stdio, 'ignore');
  ok('editor/context .c -> spawn pythonw ai浮窗.pyw <file>, detached');

  // 2. 无 Uri（命令面板/快捷键）：回退到当前编辑器文件；且当前文件有未保存修改 -> 提示
  spawned = null;
  vscode.__setActive('G:\\讨论\\浮窗测试\\demo_web.html', true);
  vscode.__calls.messages.length = 0;
  await cmdFn(undefined);
  assert.ok(spawned && spawned.args[1] === 'G:\\讨论\\浮窗测试\\demo_web.html');
  assert.ok(vscode.__calls.messages.some(([k, m]) => k === 'info' && m.includes('未保存')));
  ok('palette/keybinding -> falls back to active editor, dirty hint shown');

  // 3. 资源管理器右键 .cpp
  spawned = null;
  vscode.__calls.messages.length = 0;
  vscode.__setActive('', false);
  await cmdFn(uri('C:\\Users\\lenovo\\source\\repos\\Project14444444\\源.cpp'));
  assert.ok(spawned && spawned.args[1].endsWith('源.cpp'));
  assert.strictEqual(vscode.__calls.messages.length, 0);
  ok('view/item/context .cpp -> spawn, no dirty hint');

  // 3b. 样式表与脚本也支持（分次生成）
  for (const f of ['G:\\x\\style.css', 'G:\\x\\app.js']) {
    spawned = null;
    vscode.__calls.messages.length = 0;
    await cmdFn(uri(f));
    assert.ok(spawned && spawned.args[1] === f, f + ' 应该被接受');
    assert.strictEqual(vscode.__calls.messages.length, 0);
  }
  ok('.css / .js -> spawn, no message');

  // 4. 不支持的类型
  spawned = null;
  vscode.__calls.messages.length = 0;
  await cmdFn(uri('G:\\x\\t.py'));
  assert.strictEqual(spawned, null);
  assert.ok(vscode.__calls.messages.some(([k, m]) => m.includes('.py')));
  ok('.py -> refused with info message');

  // 5. 未保存的 untitled
  spawned = null;
  await cmdFn({ scheme: 'untitled', fsPath: 'Untitled-1' });
  assert.strictEqual(spawned, null);
  ok('untitled -> refused');

  // 6. 工具目录不存在 -> 警告 + 打开设置
  spawned = null;
  vscode.__calls.messages.length = 0;
  vscode.__calls.cmds.length = 0;
  vscode.__setToolDir('D:\\nope');
  await cmdFn(uri('G:\\x\\t.c'));
  assert.strictEqual(spawned, null);
  assert.ok(vscode.__calls.messages.some(([k, m]) => k === 'warn' && m.includes('D:\\nope')));
  assert.ok(vscode.__calls.cmds.some(c => Array.isArray(c) && c[1] === 'workbench.action.openSettings' && c[2] === 'aiFloater.toolDir'));
  ok('missing toolDir -> warning + open settings');

  console.log(`\nALL ${n} PASS`);
})().catch((e) => { console.error('FAIL', e); process.exit(1); });
