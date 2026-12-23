import tkinter as t, threading,queue,os,shutil,filecmp
from tkinter import ttk,filedialog
from tkinter.scrolledtext import ScrolledText
import offline_engine as ai
from offline_check import check
from review_exercises import REVIEW_EXERCISES, lookup_drill
r=t.Tk()
r.title("简码  /  离线编程助手")
r.geometry("1000x720")
r.minsize(840,580)
bg="#edf2fa"
r.config(bg=bg)
r.option_add("*Font","{Microsoft YaHei UI} 10")
def row(parent,side="top",fill="x",expand=False):
    f=t.Frame(parent,bg=bg)
    f.pack(side=side,fill=fill,expand=expand,padx=10,pady=7)
    return f
top=row(r)
t.Label(top,text="简码   /   本地 AI",bg=bg,fg="#163050",font=("Microsoft YaHei UI",15,"bold")).pack(side="left")
lang=ttk.Combobox(top,values=["C 语言","网页 HTML","Vue 2 离线页","CSS","JavaScript"],state="readonly",width=15)
lang.current(0)
lang.pack(side="left",padx=20)
def mode():return ["c","web","vue","css","js"][lang.current()]
status=t.StringVar(value="正在加载模型…")
t.Label(top,textvariable=status,bg=bg,fg="#096951").pack(side="right")
exercise=t.StringVar(value="选择复习题…")
exercise_box=ttk.Combobox(top,textvariable=exercise,values=list(REVIEW_EXERCISES),
                          state="readonly",width=20)
exercise_box.pack(side="left",padx=8)
left=row(r,"left","y")
right=row(r,"left","both",True)
def box(parent,w,h,expand=False,dark=False):
    b=ScrolledText(parent,width=w,height=h,undo=True,wrap="word",relief="flat",padx=10,pady=9,
        font=("Consolas" if dark else "Microsoft YaHei UI",11),bg="#142239" if dark else "white",
        fg="#dbecff" if dark else "#243854",insertbackground="#26a895")
    b.pack(fill="both",expand=expand,pady=4)
    return b
def put(b,s):
    b.delete("1.0","end")
    b.insert("1.0",s)
def get(b):return b.get("1.0","end-1c")
def load_exercise(event=None):
    name=exercise.get()
    if name not in REVIEW_EXERCISES:
        return
    if busy:
        put(out,"当前生成尚未结束，请稍后再选题。")
        return
    lang.current(2 if "·Vue2" in name else (1 if name.startswith("网页·") else 0))
    put(ask,REVIEW_EXERCISES[name])
    ask.focus_set()
    log("已载入复习题 · "+name+"。点击发送生成答案，也可以先补充要求。")
hist=box(left,26,5,True)
ask=box(left,26,5)
buttons=row(left)
bar=row(right)
code=box(right,35,10,True,True)
out=box(right,35,6)
def log(s):
    hist.config(state="normal")
    hist.insert("end",s+"\n\n")
    hist.see("end")
    hist.config(state="disabled")
log("在下方输入需求，或把代码粘贴到右侧检查。\n继续发送会参考当前代码。")
put(out,"基础检查无法判断所有逻辑错误。")
exercise_box.bind("<<ComboboxSelected>>",load_exercise)
q=queue.Queue()
ready=busy=False
versions=[]
def inspect():
    try:msg=check(mode(),get(code)) if get(code).strip() else "请先粘贴代码"
    except Exception as e:msg="检查失败 "+str(e)
    put(out,msg or "基础检查未发现问题，请核对运行效果。")
    return msg
def worker(m=None,p=None):
    try:
        if m:
            engine_mode = "web" if m == "vue" else m
            if m == "vue":
                p += """
按Vue 2离线页面模式实现题目本身，不要改变题意。页面内容、标题和数据必须来自用户题目，不要加入固定公司、日期、电话、价格或示例事实。使用本地 ./assets/vue-2.7.16.min.js，禁止CDN和网络资源；在#app内用new Vue初始化。按用户题目演示要求的双大括号、v-bind、v-on、v-if、v-show，不要无故添加额外功能。输出完整HTML和必要中文注释。
"""
            q.put(("done",ai.generate(engine_mode,p,lambda s:q.put(("piece",s)) or True)))
        else:
            ai.load()
            q.put(("ready",None))
    except Exception as e:q.put(("error",str(e)))
def start(fix=False):
    global busy
    if busy:return
    if not fix:
        answer=lookup_drill(get(ask))
        if answer:
            put(out,answer)
            log("本地题库 · "+get(ask).strip()+"\n"+answer)
            return
    if not ready:return
    old=get(code)
    text=get(ask).strip()
    if fix:
        if not old.strip():return put(out,"请先粘贴代码")
        text="请结合本机检查器的诊断修复代码，保持原功能和题目要求。只输出完整修复代码。\n用户补充："+text+"\n诊断：\n"+(inspect() or "基础语法检查未发现问题，请审查逻辑和题意。")[:2200]
    if not text:return
    p=text+"\n严格按要求输出完整代码，不添加无关输入或功能。代码语言："+["C","HTML","Vue 2 HTML","CSS","JavaScript"][lang.current()]
    if old.strip():p+="\n待修改代码：\n"+old
    if len(p)>6000:return put(out,"内容过长，请缩短到 6000 字符以内。")
    versions.append((lang.current(),old))
    log("你  ·  "+text[:220])
    put(ask,"")
    put(code,"")
    put(out,"生成后自动检查…")
    busy=True
    lang.config(state="disabled")
    code.config(state="disabled")
    status.set("正在本机生成…")
    threading.Thread(target=worker,args=(mode(),p),daemon=True).start()
def poll():
    global ready,busy
    while not q.empty():
        k,v=q.get()
        if k=="ready":ready=True
        elif k=="piece":
            code.config(state="normal")
            code.insert("end",v)
            code.see("end")
            code.config(state="disabled")
            continue
        elif not busy:
            status.set("加载失败")
            put(out,v)
            continue
        else:
            busy=False
            lang.config(state="readonly")
            code.config(state="normal")
            if k=="error" or not v.get("code") or v.get("cancelled"):
                if get(code).strip(): versions[-1]=(versions[-1][0],get(code))
                put(code,versions.pop()[1])
                put(out,v if k=="error" else v.get("reason","已停止，已恢复原代码"))
            else:
                if v["code"] and get(code).strip():
                    put(code,v["code"])
                log("简码  ·  "+("请查看诊断" if inspect() else "已更新代码，基础检查通过"))
                if v.get("truncated"):out.insert("1.0","结果可能不完整\n")
        status.set("离线就绪  ·  Qwen Coder 0.5B")
    r.after(60,poll)
def restore():
    if versions and not busy:
        i,s=versions.pop()
        lang.current(i)
        put(code,s)
        inspect()
def clear():
    if busy:return
    versions.append((lang.current(),get(code)))
    for b in (code,ask,out):put(b,"")
    hist.config(state="normal")
    put(hist,"")
    log("新对话")
def save():
    ext=".html" if mode() in ("web","vue") else "."+mode()
    path=filedialog.asksaveasfilename(defaultextension=ext,initialfile="main"+ext)
    if path:
        try:
            if mode()=="vue":
                source=os.path.join(os.path.dirname(os.path.abspath(__file__)),"assets")
                target=os.path.join(os.path.dirname(path),"assets")
                os.makedirs(target,exist_ok=True)
                runtime="vue-2.7.16.min.js"
                src=os.path.join(source,runtime)
                dst=os.path.join(target,runtime)
                if os.path.exists(dst) and not filecmp.cmp(src,dst,shallow=False):
                    raise OSError("保存位置已有不同版本的 Vue 文件，请换一个保存文件夹。")
                if not os.path.exists(dst): shutil.copy2(src,dst)
                license_src=os.path.join(source,"VUE-LICENSE.txt")
                license_dst=os.path.join(target,"VUE-LICENSE.txt")
                if os.path.exists(license_src) and not os.path.exists(license_dst):
                    shutil.copy2(license_src,license_dst)
            with open(path,"w",encoding="utf8") as f:f.write(get(code))
        except OSError as e:put(out,str(e))
def button(f,label,fn,blue=False):
    t.Button(f,text=label,command=fn,relief="flat",padx=9,pady=5,bg="#245bd6" if blue else "#dce6f4",fg="white" if blue else "#193352").pack(side="left",padx=2)
button(buttons,"发送",start,True)
button(buttons,"停止",lambda:ai.server.CANCEL.update(on=True))
button(buttons,"新对话",clear)
button(bar,"检查代码",lambda:None if busy else inspect(),True)
button(bar,"AI 修复",lambda:start(True))
button(bar,"恢复上一版",restore)
button(bar,"复制",lambda:(r.clipboard_clear(),r.clipboard_append(get(code))))
button(bar,"另存为",save)
ask.bind("<Control-Return>",lambda e:start() or "break")
threading.Thread(target=worker,daemon=True).start()
poll()
if __name__=="__main__":r.mainloop()
