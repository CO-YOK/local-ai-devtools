# -*- coding: utf-8 -*-
"""打包「测试包」：合并副本 G:\\Tools\\pattern-codegen-merged 除模型权重外的全部内容。

产出：G:\\Tools\\pattern-codegen-test-20261223.zip（包内顶层目录 pattern-codegen/）
排除：ai\\model 权重（该目录只留 README.md 放置说明）、__pycache__、*.pyc、
      ai\\tmp、ai浮窗_backup、日志（*.log / ai浮窗_log.txt）、临时截图 ai浮窗_shot.png、
      打包脚本自身。合并副本里本来就没有权重与 Python 运行时。
改写：.bat 一律转 GBK+CRLF；ai浮窗_config.json 清掉 watch_file（本机绑定路径）；
      ai/runtime_config.json 改 cpu 默认（包里不带运行时，收件人按自己的解释器/权重改）。
"""
import io, json, os, sys, time, zipfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
SRC = r"G:\Tools\pattern-codegen-merged"
OUT = r"G:\Tools\pattern-codegen-test-20261223.zip"
TOP = "pattern-codegen"

SKIP_DIRS = {"__pycache__"}                     # 任何层级都跳
SKIP_RELS = {"ai\\tmp", "ai浮窗_backup"}        # 整目录跳（相对 SRC）
SKIP_FILES = {"ai浮窗_log.txt", "ai浮窗_shot.png", "make_test_zip.py"}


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
    """随包的浮窗配置只留通用项：watch_file 是本机路径，到别人机器上是无效绑定"""
    d = json.load(open(path, encoding="utf-8"))
    d["watch_file"] = ""
    return json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8")


def runtime_bytes(path):
    """随包的后端配置一律给 CPU 默认：包里没带运行时与权重，写 cuda 会指到不存在的解释器"""
    d = json.load(open(path, encoding="utf-8"))
    d["device"] = "cpu"
    d["python"] = "ai/py312/python.exe"
    return json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8")


def skip(rel_dir, name):
    rel = os.path.join(rel_dir, name) if rel_dir else name
    if name in SKIP_DIRS or rel in SKIP_RELS or rel in SKIP_FILES:
        return True
    return False


n = 0
total = 0
t0 = time.time()
TMP = OUT + ".part"
if os.path.exists(TMP):
    os.remove(TMP)
with zipfile.ZipFile(TMP, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for root, dirs, files in os.walk(SRC, topdown=True):
        rel_dir = os.path.relpath(root, SRC)
        if rel_dir == ".":
            rel_dir = ""
        dirs[:] = [d for d in dirs if not skip(rel_dir, d)]
        for f in sorted(files):
            if f.endswith(".pyc") or f.endswith(".log") or skip(rel_dir, f):
                continue
            full = os.path.join(root, f)
            rel = os.path.normpath(os.path.join(rel_dir, f)).replace("\\", "/")
            arc = TOP + "/" + rel
            if f.endswith(".bat"):
                z.writestr(arc, bat_bytes(full), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            elif rel == "ai浮窗_config.json":
                z.writestr(arc, cfg_bytes(full), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            elif rel == "ai/runtime_config.json":
                z.writestr(arc, runtime_bytes(full), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
            else:
                z.write(full, arc)
            n += 1
            total += os.path.getsize(full)

# ---- 自检通过才认这个包：坏包一律留成 .bad 让人看见 ----
need = [TOP + "/" + x for x in (
    "server.py", "retrieval.py", "assembler.py", "mockup_layout.py", "box_render.py",
    "review_exercises.py", "industry_templates.py", "site_template.py", "vue3_template.py",
    "c_repair.py", "offline_app.py", "offline_check.py", "offline_engine.py", "ocr_screen.ps1",
    "ai浮窗.pyw", "README.txt", "VERSION.txt", "test_prompt.py", "make_patch.py",
    "启动.bat", "启动浮窗.bat", "启动离线AI.bat", "启动后端.py", "一键删除.bat",
    "bank/bank.jsonl", "assets/vue-2.7.16.min.js", "assets/vue3.js", "docs/设计文档.md",
    "vscode-extension/ai-floater/ai-floater-0.6.1.vsix", "demo_exam/t1-fill.c",
    "examples/offline-demo/index.html", "ai/model/README.md", "ai/runtime_config.json",
)]
with zipfile.ZipFile(TMP) as z:
    bad = z.testzip()
    names = set(z.namelist())
missing = [p for p in need if p not in names] if bad is None else ["testzip FAIL: " + str(bad)]
for prefix, least in ((TOP + "/kb/", 1), (TOP + "/tests/fixtures/", 1), (TOP + "/testlogs/", 1),
                      (TOP + "/tools/", 1), (TOP + "/vscode-extension/box-editor/", 1)):
    cnt = sum(1 for x in names if x.startswith(prefix))
    if cnt < least:
        missing.append(prefix + " 整目录缺失")
forbidden = [x for x in names
             if "__pycache__" in x or x.endswith(".pyc") or x.endswith(".log")
             or x.endswith("ai浮窗_shot.png") or x.endswith("ai浮窗_log.txt")]
if forbidden:
    missing.append("混入排除项: " + "、".join(forbidden[:5]))
model_extra = [x for x in names if x.startswith(TOP + "/ai/model/") and x != TOP + "/ai/model/README.md"]
if model_extra:
    missing.append("ai/model 混入非 README 文件: " + "、".join(model_extra[:5]))
if not missing:
    with zipfile.ZipFile(TMP) as z:
        bat = z.read(TOP + "/启动.bat")
        try:
            bat.decode("gbk")
            gbk_ok = b"\r\n" in bat
        except UnicodeDecodeError:
            gbk_ok = False
        cfg = json.loads(z.read(TOP + "/ai浮窗_config.json").decode("utf-8"))
        rc = json.loads(z.read(TOP + "/ai/runtime_config.json").decode("utf-8"))
        if not gbk_ok:
            missing.append("启动.bat 不是 GBK+CRLF")
        if cfg.get("watch_file") != "":
            missing.append("ai浮窗_config.json 仍带 watch_file")
        if rc.get("device") != "cpu":
            missing.append("ai/runtime_config.json 不是 cpu 默认")
if missing:
    os.replace(TMP, OUT + ".bad")
    print("打包未完成，坏件留在:", OUT + ".bad")
    print("问题:", "、".join(missing))
    sys.exit(1)
os.replace(TMP, OUT)
print(f"files={n} raw={total/1048576:.1f}MB zip={os.path.getsize(OUT)/1048576:.1f}MB "
      f"time={time.time()-t0:.0f}s testzip=PASS 必需文件齐全 bat=GBK+CRLF 配置已中性化")
