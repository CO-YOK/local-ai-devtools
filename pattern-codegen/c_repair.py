import os, sys, re, subprocess, threading, runpy, time, queue, tkinter as tk
from pathlib import Path
from tkinter.scrolledtext import ScrolledText

def check(src, folder, gcc):
    cmd=[gcc,'-x','c','-std=gnu17','-Wall','-Wextra','-Wformat=2','-fsyntax-only',
         '-fdiagnostics-column-unit=byte','-fdiagnostics-parseable-fixits',
         '-fno-diagnostics-show-caret','-fdiagnostics-color=never','-iquote',folder,'-']
    p=subprocess.run(cmd,input=src.encode(),capture_output=True,timeout=18,
        creationflags=subprocess.CREATE_NO_WINDOW,env=dict(os.environ,LC_ALL='C',LANGUAGE='C'))
    err=p.stderr.decode('utf8','replace')
    if p.returncode and 'error:' not in err: raise RuntimeError(err[:300] or 'GCC 检查失败')
    return p.returncode,err

def patch(src,err):
    rows=src.split('\n')
    edits=set()
    for r,c,x,y,val in re.findall(r'^fix-it:"<stdin>":\{(\d+):(\d+)-(\d+):(\d+)\}:"([;,)}\]])"',err,re.M):
        if (r,c)==(x,y): edits.add((int(r)-1,int(c)-1,val))
    for r,c,msg in re.findall(r'^<stdin>:(\d+):(\d+): warning: (.*)',err,re.M):
        n=int(r)-1
        if not 0<=n<len(rows): continue
        line=rows[n].encode()
        col=int(c)-1
        if 'assignment used as truth' in msg:
            for m in re.finditer(rb'\b(?:if|while)\s*\(\s*\w+\s*=(?!=)\s*[-+]?\w+\s*\)',line):
                if m.start()<=col<m.end(): edits.add((n,line.index(b'=',m.start()),'='))
        if 'expects argument of type' in msg and 'but argument 2 has type' in msg:
            for m in re.finditer(rb'\bscanf\s*\(\s*"%(d|i|u|ld|lld|f|lf|c)"\s*,\s*(\w+)\s*\)',line):
                if m.start()<=col<m.end() and '*' in msg.split('but argument')[0] and '*' not in msg.split('but argument')[1]:
                    edits.add((n,m.start(2),'&'))
    for n,col,val in sorted(edits,reverse=True):
        if 0<=n<len(rows):
            b=rows[n].encode()
            if 0<=col<=len(b): rows[n]=(b[:col]+val.encode()+b[col:]).decode()
    return '\n'.join(rows)

def repair(src,goal,folder,gcc,api,report,cancelled=None):
    was_cancelled=lambda: bool(cancelled and cancelled())
    src=src.replace('\r\n','\n')
    cur=src
    rc,err=check(cur,folder,gcc)
    for _ in range(5):
        if was_cancelled(): break
        new=patch(cur,err)
        if cur==new: break
        nr,ne=check(new,folder,gcc)
        if (bool(nr),ne.count('error:'),ne.count('warning:')) >= (bool(rc),err.count('error:'),err.count('warning:')): break
        cur,rc,err=new,nr,ne
    note='已自动修复' if cur!=src else '未修改'
    if was_cancelled():
        status='仍有编译错误' if rc else '语法检查通过，%d 个警告'%err.count('warning:')
        return cur,status+' · 已取消代码改错，保留当前代码',err
    report('本地 AI 正在检查并改写 C 代码，请稍候…')
    try:
        if was_cancelled(): raise InterruptedError('用户取消')
        ready,state=api['server_up']()
        if not ready:
            if state=='off' and not api['try_start_server'](): raise RuntimeError('无法启动后端')
            for _ in range(90):
                if was_cancelled(): raise InterruptedError('用户取消')
                time.sleep(1)
                if api['server_up']()[0]: break
            else: raise RuntimeError('后端启动超时')
        prompt='修复以下标准 C17 代码。保留原有功能、函数和输入输出格式，尽量少改。使用 GCC 可编译的标准 C 函数，禁止 scanf_s、conio.h 等编译器专用接口。仅输出完整可编译的 C 源码。\n预期行为：'+(goal or '按原程序意图')+'\n诊断：'+err[:900]+'\n原代码：\n'+cur
        candidate,_,cut,*_=api['call_generate'](prompt,'c')
        if was_cancelled(): raise InterruptedError('用户取消')
        candidate=re.sub(r'\A```c?\s*|\s*```\Z','',candidate.strip(),flags=re.I)
        if cut or not candidate or ('main' in cur and not re.search(r'\bmain\s*\(',candidate)): raise ValueError('模型输出不完整')
        if re.search(r'\b(?:scanf_s|gets_s|strcpy_s|strcat_s|sprintf_s|fopen_s|_getch|_kbhit)\s*\(',candidate) or re.search(r'^\s*#\s*include\s*[<"]conio\.h[>"]',candidate,re.M|re.I):
            raise ValueError('AI 结果含非标准 C 接口，已保留 GCC 自动修正版')
        nr,ne=check(candidate,folder,gcc)
        if nr or ne.count('warning:')>err.count('warning:'): raise ValueError('AI 结果未通过 GCC 复查')
        if candidate!=cur: note='AI 修正版，请核对程序逻辑'
        cur,rc,err=candidate,nr,ne
    except Exception as e:
        if was_cancelled(): note='已取消代码改错，保留 GCC 自动修正版'
        else: note+='，AI 未采用 '+str(e)[:110]
    status='仍有编译错误' if rc else '语法检查通过，%d 个警告'%err.count('warning:')
    return cur,status+' · '+note,err

def show(root,initial,folder,api,gcc='gcc',send=None):
    win=tk.Toplevel(root)
    win.title('AI 浮窗  |  C 语言直接改错')
    win.geometry('960x610')
    win.attributes('-topmost',True)
    win.configure(bg='#142032')
    bar=tk.Frame(win,bg='#142032')
    bar.pack(fill='x',padx=12,pady=10)
    def label(parent,text):
        return tk.Label(parent,text=text,bg='#142032',fg='#dbeafe',font=('Microsoft YaHei',10))
    label(bar,'预期结果（可选）').pack(side='left')
    goal=tk.Entry(bar,font=('Microsoft YaHei',10))
    goal.pack(side='left',fill='x',expand=True,padx=8)
    body=tk.Frame(win,bg='#142032')
    body.pack(fill='both',expand=True,padx=10)
    body.rowconfigure(1,weight=1)
    boxes=[]
    for i,title in enumerate(['原代码 · 在这里粘贴','修正版 · 请核对后复制']):
        body.columnconfigure(i,weight=1,uniform='code')
        label(body,title).grid(row=0,column=i,sticky='w')
        box=ScrolledText(body,width=1,height=5,bg='#0b1321',fg='#e6edf5',insertbackground='white',font=('Consolas',11),undo=True,wrap='none')
        box.grid(row=1,column=i,sticky='nsew',padx=3,pady=6)
        boxes.append(box)
    left,right=boxes
    left.insert('1.0',initial)
    status=label(win,'点击「直接改正」生成修正版。程序只做编译检查，不运行你的代码。')
    status.pack(anchor='w',padx=12)
    log=ScrolledText(win,height=4,font=('Consolas',10))
    log.pack(fill='x',padx=12,pady=8)
    q=queue.Queue()
    def copy():
        win.clipboard_clear()
        win.clipboard_append(right.get('1.0','end-1c'))
        status.config(text='已复制修正版')
    def send_result():
        code = right.get('1.0', 'end-1c')
        if code.strip():
            send(code)
            root.destroy()

    def start():
        src=left.get('1.0','end-1c')
        target=goal.get().strip()
        if not src.strip(): return status.config(text='请先粘贴 C 代码')
        for widget in (go,*actions,left,goal): widget.config(state='disabled')
        for widget in (right,log): widget.delete('1.0','end')
        status.config(text='正在检查并修复…')
        def worker():
            try: q.put(repair(src,target,folder,gcc,api,q.put))
            except Exception as e: q.put(('', '检查失败，请确认 GCC 可用',str(e)))
        threading.Thread(target=worker,daemon=True).start()
        win.after(100,poll)
    def poll():
        try: item=q.get_nowait()
        except queue.Empty: return win.after(100,poll)
        if isinstance(item,str):
            status.config(text=item)
            return win.after(100,poll)
        code,msg,errors=item
        right.insert('1.0',code)
        status.config(text=msg)
        log.insert('1.0',errors)
        for widget in (go,left,goal): widget.config(state='normal')
        if code:
            for button in actions: button.config(state='normal')
    go=tk.Button(bar,text='直接改正',command=start,bg='#087960',fg='white',relief='flat',padx=12)
    go.pack(side='left')
    cp=tk.Button(bar,text='复制修正版',command=copy,state='disabled')
    cp.pack(side='left',padx=6)
    actions = [cp]
    if send and initial:
        button = tk.Button(bar, text='发回 VS Code', command=send_result, state='disabled')
        button.pack(side='left')
        actions.append(button)
    left.focus_set()
    return win

if __name__=='__main__':
    api=runpy.run_path(str(Path(sys.argv[1])/'ai浮窗.pyw'))
    root=tk.Tk()
    root.withdraw()
    def send_to_editor(code):
        import json
        print("REPAIR_RESULT " + json.dumps(code), flush=True)

    send = send_to_editor if "--vscode" in sys.argv[4:] else None
    win=show(root,sys.stdin.buffer.read().decode(),sys.argv[2],api,sys.argv[3],send)
    win.protocol('WM_DELETE_WINDOW',root.destroy)
    root.mainloop()
