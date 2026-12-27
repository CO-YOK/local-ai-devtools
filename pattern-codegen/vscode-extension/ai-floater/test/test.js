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
const { EventEmitter } = require('events');
const { PassThrough } = require('stream');
cp.spawn = (cmd, args, opts) => {
  const child = Object.assign(new EventEmitter(), {
    unref() {}, stdin: new PassThrough(), stdout: new PassThrough(), stderr: new PassThrough()
  });
  spawned = { cmd, args, opts, child };
  return child;
};

const TOOL = 'G:\\Tools\\pattern-codegen';
const ext = require(path.join(__dirname, '..', 'extension.js'));
let cmdFn;
ext.activate({ subscriptions: [{ dispose() {} }] });
// registerCommand 被 stub 记录在 __calls.cmds。0.6.0 起注册顺序是 checkC → repairC → open，
// 所以按 id 取，别按下标。
assert.deepStrictEqual(
  vscode.__calls.cmds.map((c) => c.id).sort(),
  ['aiFloater.checkC', 'aiFloater.open', 'aiFloater.repairC'],
  '0.6.0 应注册这三条命令');
const openCmd = vscode.__calls.cmds.find((c) => c.id === 'aiFloater.open');
cmdFn = openCmd.fn;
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

  const repair = vscode.__calls.cmds.find(c => c.id === 'aiFloater.repairC').fn;
  const original = Object.getOwnPropertyDescriptor(vscode.window, 'activeTextEditor');
  const info = vscode.window.showInformationMessage;
  const doc = { languageId: 'c', uri: uri('test.c'), fileName: 'test.c', version: 1,
    getText: () => 'old', positionAt: offset => offset };
  const selection = { isEmpty: false };
  const editor = { document: doc, selection };
  Object.defineProperty(vscode.window, 'activeTextEditor', {value: editor, configurable: true});
  const edits = [];
  vscode.workspace.applyEdit = async edit => { edits.push(...edit.edits); return true; };
  vscode.window.showInformationMessage = async (_, yes) => yes;
  async function finish(result, change = () => {}) {
    repair();
    const child = spawned.child;
    assert.strictEqual(child.stdin.read().toString(), 'old');
    if (result) child.stdout.write('log\nREPAIR_RESULT ' + JSON.stringify(result) + '\n');
    change();
    child.emit('close', 0);
    await new Promise(resolve => setImmediate(resolve));
  }
  await finish(null);
  await finish('new', () => doc.version++);
  assert.strictEqual(edits.length, 0);
  await finish('修正\n代码', () => editor.selection = {isEmpty: true});
  assert.deepStrictEqual(edits.pop(), [doc.uri, selection, '修正\n代码']);
  await finish('new');
  assert.deepStrictEqual(edits.pop(), [doc.uri, new vscode.Range(0, 3), 'new']);
  Object.defineProperty(vscode.window, 'activeTextEditor', original);
  vscode.window.showInformationMessage = info;
  ok('repair returns reviewed code to original range only when document is unchanged');

  // 6. 工具目录哪儿都找不到 -> 警告 + 打开设置
  // 0.6.0 的 resolveToolDir 会依次回退内置候选路径（含 G:\Tools\pattern-codegen），
  // 只把 aiFloater.toolDir 设成不存在的目录并不会报错，而是改用回退值。
  // 所以这里临时把 fs.existsSync 全判 false，测的是「连回退候选都不存在」这条分支。
  const fs = require('fs');
  const realExistsSync = fs.existsSync;
  fs.existsSync = () => false;
  spawned = null;
  vscode.__calls.messages.length = 0;
  vscode.__calls.cmds.length = 0;
  vscode.__setToolDir('D:\\nope');
  await cmdFn(uri('G:\\x\\t.c'));
  fs.existsSync = realExistsSync;
  assert.strictEqual(spawned, null);
  assert.ok(vscode.__calls.messages.some(([k, m]) => k === 'warn' && m.includes('D:\\nope')));
  assert.ok(vscode.__calls.cmds.some(c => Array.isArray(c) && c[1] === 'workbench.action.openSettings' && c[2] === 'aiFloater.toolDir'));
  ok('missing toolDir -> warning + open settings');

  console.log(`\nALL ${n} PASS`);
})().catch((e) => { console.error('FAIL', e); process.exit(1); });
