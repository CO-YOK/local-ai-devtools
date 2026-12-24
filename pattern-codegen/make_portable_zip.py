# -*- coding: utf-8 -*-
"""打包纯净便携 zip: 白名单制, 只含运行必需文件 + 说明文档"""
import os, sys, io, zipfile, time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
SRC = r"G:\Tools\pattern-codegen"
OUT = r"G:\Tools\pattern-codegen-portable-20261220.zip"

ROOT_FILES = [
    # 后端与拼装（server.py 会 import retrieval/assembler；box_render 是扩展导出网页要用的）
    "server.py", "retrieval.py", "assembler.py", "mockup_layout.py", "box_render.py",
    "review_exercises.py", "ocr_screen.ps1",
    # 前端入口：浮窗 + 离线助手
    "ai浮窗.pyw", "ai浮窗_config.json",
    "offline_app.py", "offline_check.py", "offline_engine.py", "启动离线AI.bat",
    "启动.bat", "启动浮窗.bat", "启动后端.py",
    # 应用端文档
    "README.txt", "docs/接入规范.md", "docs/使用说明.md", "docs/操作教程.md", "docs/迁移部署文档.md", "docs/复习题速查.txt",
    "VERSION.txt",            # 版本戳：小更新包靠它判断该不该打、打完有没有生效
    # VS Code 扩展：只带打好的 .vsix；源码与 test\ 属于开发件不进包
    "vscode-extension/ai-floater/ai-floater-0.6.0.vsix",
    "vscode-extension/box-editor/box-editor-0.2.0.vsix",
    "一键删除.bat",           # 旧版本被进程占住删不掉时给收件人用（bat 一律转 GBK+CRLF）
    "ai/runtime_config.json",   # 模型目录/设备/显示名；新机器上没装 CUDA 就保持 cpu
]
TREE_DIRS = [
    os.path.join(SRC, "ai", "model"),   # 模型权重
    os.path.join(SRC, "ai", "py312"),   # Python 运行时(torch/transformers/tkinter)
    os.path.join(SRC, "kb"),            # 知识库条目（问答检索）
    os.path.join(SRC, "bank"),          # 题库 bank.jsonl（出码检索）
    os.path.join(SRC, "assets"),        # Vue 离线运行库（vue-2.7.16.min.js / vue3.js）
]
SKIP_DIRS = {"tmp", "hf-cache", "__pycache__", "Scripts"}


def bat_bytes(path):
    # cmd 按 ANSI(GBK) 解析 .bat: UTF-8 中文会让它吞掉换行、把注释当命令执行
    raw = open(path, "rb").read()
    if raw[:3] == b"\xef\xbb\xbf":
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("gbk")
    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return text.encode("gbk")


def cfg_bytes(path):
    """随包的浮窗配置只留通用项：watch_file 是本机路径，到新机器上是个不存在的绑定，清掉"""
    import json
    d = json.load(open(path, encoding="utf-8"))
    d["watch_file"] = ""
    return json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8")


def runtime_bytes(path):
    """随包的后端配置一律给 CPU 默认：包里没带 py312-cuda，写 cuda 会让新机器读到不存在的解释器"""
    import json
    d = json.load(open(path, encoding="utf-8"))
    d["device"] = "cpu"
    d["python"] = "ai/py312/python.exe"
    return json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8")


n = 0
total = 0
t0 = time.time()
# 先写 .part，全部成功并自检通过后再改名：进程被系统干掉时不会留下一个冒充成品的半截 zip
# （2026-12-02 就崩过一次，产出 126MB 的"包"，打开报 BadZipFile）
TMP = OUT + ".part"
if os.path.exists(TMP):
    os.remove(TMP)
if os.path.exists(OUT + ".bad"):
    os.remove(OUT + ".bad")
with zipfile.ZipFile(TMP, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for f in ROOT_FILES:
        full = os.path.join(SRC, f)
        if not os.path.isfile(full):
            print("缺文件:", f)
            continue
        if f.endswith(".bat"):
            z.writestr("pattern-codegen/" + f, bat_bytes(full),
                       compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        elif f == "ai浮窗_config.json":
            z.writestr("pattern-codegen/" + f, cfg_bytes(full),
                       compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        elif f == "ai/runtime_config.json":
            z.writestr("pattern-codegen/" + f, runtime_bytes(full),
                       compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        else:
            z.write(full, "pattern-codegen/" + f.replace("\\", "/"))
        n += 1
        total += os.path.getsize(full)
    for base in TREE_DIRS:
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                if f.endswith(".pyc"):
                    continue
                full = os.path.join(root, f)
                rel = os.path.relpath(full, SRC)
                z.write(full, "pattern-codegen/" + rel.replace("\\", "/"))
                n += 1
                total += os.path.getsize(full)
# ---- 自检通过才认这个包：坏包一律留成 .bad 让人看见，不冒充成品 ----
need = ["pattern-codegen/server.py", "pattern-codegen/retrieval.py", "pattern-codegen/assembler.py",
        "pattern-codegen/box_render.py", "pattern-codegen/mockup_layout.py",
        "pattern-codegen/ai浮窗.pyw", "pattern-codegen/README.txt", "pattern-codegen/接入规范.md",
        "pattern-codegen/bank/bank.jsonl", "pattern-codegen/assets/vue-2.7.16.min.js",
        "pattern-codegen/vscode-extension/ai-floater/ai-floater-0.6.0.vsix",
        "pattern-codegen/vscode-extension/box-editor/box-editor-0.2.0.vsix"]
with zipfile.ZipFile(TMP) as z:
    bad = z.testzip()
    names = set(z.namelist())
missing = [p for p in need if p not in names] if bad is None else ["testzip FAIL: " + str(bad)]
for d in ("pattern-codegen/kb/", "pattern-codegen/ai/model/", "pattern-codegen/ai/py312/"):
    if not any(x.startswith(d) for x in names):
        missing.append(d + " 整目录缺失")
if missing:
    os.replace(TMP, OUT + ".bad")
    print("打包未完成，坏件留在:", OUT + ".bad")
    print("问题:", "、".join(missing))
    sys.exit(1)
os.replace(TMP, OUT)
print(f"files={n} raw={total/1048576:.0f}MB zip={os.path.getsize(OUT)/1048576:.0f}MB "
      f"time={time.time()-t0:.0f}s testzip=PASS 必需文件齐全")
