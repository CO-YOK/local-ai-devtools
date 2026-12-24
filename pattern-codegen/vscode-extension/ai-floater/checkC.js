const {execFile} = require('child_process');
const path = require('path');

function explain(msg) {
  const rules = [
    [/expected ';'/,'缺少分号，检查上一条语句的末尾。'],
    [/assignment used as truth/,'条件里用了赋值 =。如果要比较是否相等，请用 ==。'],
    [/expects argument of type .*\*/,'参数需要指针。scanf 读入普通变量时要传地址，例如 &x。字符数组读入 %s 时通常直接传数组名。'],
    [/format .*expects|too many arguments for format|matching .* argument/,'检查格式符与参数的数量、类型和顺序。'],
    [/undeclared/,'检查变量名拼写、声明位置和作用域。'],
    [/implicit declaration/,'调用前需要声明函数，请检查头文件和函数名。'],
    [/expected .* at end of input/,'检查文件末尾是否缺少右花括号。'],
    [/division by zero/,'除数不能为零。'],
    [/empty body/,'检查条件或循环后是否多写了分号。'],
    [/unused variable/,'变量声明后未使用。'],
    [/incompatible pointer/,'指针类型不匹配，请检查参数和取地址符。'],
    [/without a cast/,'检查指针与整数是否混用。'],
    [/misleading-indentation/,'缩进与实际控制范围不一致，请检查花括号。'],
    [/return.*no value|no return statement/,'检查函数返回值。'],
    [/missing terminating/,'检查引号是否成对。'],
    [/expected/,'语法错误，请检查附近的括号、运算符和标点。']
  ];
  return (rules.find(([r])=>r.test(msg))?.[1] || '请检查此处代码。')+'\n'+msg;
}

function parse(source, stderr, bytes=true) {
  const lines=source.split(/\r?\n/), issues=[];
  function pos(row,col) {
    const line=lines[row-1];
    if(line===undefined) return;
    const offset=bytes ? Buffer.from(line).subarray(0,Math.max(0,col-1)).toString().length : col-1;
    return {line:row-1,character:Math.max(0,Math.min(offset,line.length))};
  }
  let current;
  for(const s of stderr.split(/\r?\n/)) {
    const m=s.match(/^<stdin>:(\d+):(\d+): (fatal error|error|warning): (.*)$/);
    if(m) {
      const start=pos(+m[1],+m[2]);
      current=start && {start,warning:m[3]==='warning',message:explain(m[4]),fixes:[]};
      if(current) issues.push(current);
      continue;
    }
    const f=s.match(/^fix-it:"<stdin>":\{(\d+):(\d+)-(\d+):(\d+)\}:"(.*)"$/);
    if(f && current) {
      const a=pos(+f[1],+f[2]), b=pos(+f[3],+f[4]);
      if(a && b && /^[\w .,;(){}*+%=&<>\[\]\-]+$/.test(f[5]))
        current.fixes.push({a,b,text:f[5]});
    } else if(s && !s.startsWith(' ')) current=undefined;
  }
  for(const i of issues) {
    if(i.fixes.length || !bytes) continue;
    const n=i.start.line, line=lines[n], col=i.start.character;
    const insert=(character,text)=>i.fixes.push({a:{line:n,character},b:{line:n,character},text});
    if(i.message.includes('assignment used as truth')) {
      for(const m of line.matchAll(/\b(?:if|while)\s*\(\s*\w+\s*=(?!=)/g)) {
        if(m.index<=col && col<m.index+m[0].length) insert(m.index+m[0].length,'=');
      }
    }
    if(/expects argument of type 'int \*', but argument 2 has type 'int'/.test(i.message)) {
      for(const m of line.matchAll(/\bscanf\s*\(\s*"%d"\s*,\s*([a-zA-Z_]\w*)\s*\)/g)) {
        if(m.index<=col && col<m.index+m[0].length) insert(m.index+m[0].lastIndexOf(m[1]),'&');
      }
    }
  }
  return issues;
}

function run(bin,dir,source,bytes=true) {
  const args=['-x','c','-std=gnu17','-Wall','-Wextra','-Wformat=2','-Wshadow','-fsyntax-only',
    '-fdiagnostics-color=never','-fno-diagnostics-show-caret','-fdiagnostics-parseable-fixits',
    ...(bytes?['-fdiagnostics-column-unit=byte']:[]),'-iquote',dir,'-'];
  return new Promise((resolve,reject)=>{
    const child=execFile(bin,args,{windowsHide:true,timeout:15000,env:{...process.env,LC_ALL:'C',LANGUAGE:'C'}},(err,out,stderr)=>{
      if(bytes && /unrecognized .*column-unit/.test(stderr)) return resolve(run(bin,dir,source,false));
      const items=parse(source,stderr,bytes);
      const external=stderr.split(/\r?\n/).find(s=>!s.startsWith('<stdin>:') && /: (fatal )?error:/.test(s));
      if(err && (err.killed || !items.some(i=>!i.warning) || external))
        return reject(new Error(err.code==='ENOENT'?'找不到 GCC，请设置 aiFloater.gccPath':external || stderr.slice(0,300) || err.message));
      resolve(items);
    });
    child.stdin.on('error',()=>{});
    child.stdin.end(source);
  });
}

module.exports=function activate(context) {
  const v=require('vscode'), sub=context.subscriptions;
  const diagnostics=v.languages.createDiagnosticCollection('aiFloaterC');
  const fixes=new WeakMap(), pending=new Map();
  function clear(doc) {
    pending.delete(doc);
    diagnostics.delete(doc.uri);
  }
  async function check(doc,manual) {
    if(!doc || doc.languageId!=='c' || doc.uri.scheme!=='file')
      return v.window.showInformationMessage('请先打开本地 C 文件。');
    if(!v.workspace.isTrusted) {
      if(manual) v.window.showWarningMessage('请在受信任的工作区中使用 C 改错。');
      return;
    }
    clear(doc);
    const token=Symbol(), version=doc.version;
    pending.set(doc,token);
    const valid=()=>pending.get(doc)===token && doc.version===version && !doc.isClosed;
    try {
      const items=await run(v.workspace.getConfiguration('aiFloater').get('gccPath','gcc'),path.dirname(doc.fileName),doc.getText());
      if(!valid()) return;
      const list=items.map(i=>{
        const p=new v.Position(i.start.line,i.start.character);
        const range=doc.getWordRangeAtPosition(p) || new v.Range(p,doc.validatePosition(p.translate(0,1)));
        const d=new v.Diagnostic(range,i.message,i.warning?v.DiagnosticSeverity.Warning:v.DiagnosticSeverity.Error);
        d.source='AI 浮窗 · GCC';
        if(i.fixes.length) fixes.set(d,i.fixes);
        return d;
      });
      diagnostics.set(doc.uri,list);
      if(manual) {
        const errors=items.filter(i=>!i.warning).length;
        v.window.showInformationMessage('C 改错完成，'+errors+' 个错误，'+(list.length-errors)+' 个警告。');
        if(list.length) v.commands.executeCommand('workbench.actions.view.problems');
      }
    } catch(e) {
      if(valid()) v.window.showWarningMessage('C 检查未完成，'+e.message);
    } finally { if(pending.get(doc)===token) pending.delete(doc); }
  }
  sub.push(diagnostics,
    v.commands.registerCommand('aiFloater.checkC',()=>check(v.window.activeTextEditor?.document,true)),
    v.workspace.onDidSaveTextDocument(doc=>{
      if(doc.languageId==='c' && /\.c$/i.test(doc.fileName) && v.workspace.getConfiguration('aiFloater',doc.uri).get('checkOnSave',true)) check(doc,false);
    }),
    v.workspace.onDidChangeTextDocument(e=>{if(e.contentChanges.length) clear(e.document);}),
    v.workspace.onDidCloseTextDocument(clear),
    v.languages.registerCodeActionsProvider('c',{
      provideCodeActions(doc,range) {
        return (diagnostics.get(doc.uri)||[]).filter(d=>fixes.has(d)&&d.range.intersection(range)).map(d=>{
          const edits=fixes.get(d);
          const action=new v.CodeAction('尝试修复，插入或替换为「'+edits.map(e=>e.text).join('、')+'」',v.CodeActionKind.QuickFix);
          action.diagnostics=[d];
          action.edit=new v.WorkspaceEdit();
          for(const {a,b,text} of edits) action.edit.replace(doc.uri,new v.Range(a.line,a.character,b.line,b.character),text);
          return action;
        });
      }
    },{providedCodeActionKinds:[v.CodeActionKind.QuickFix]})
  );
};
module.exports.run=run;
