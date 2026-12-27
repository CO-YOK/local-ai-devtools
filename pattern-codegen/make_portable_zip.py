# -*- coding: utf-8 -*-
"""打包纯净便携 zip: 白名单制, 只含运行必需文件 + 说明文档"""
import os, sys, io, zipfile, time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from package_files import ROOT, APP_FILES, INSTALL_FILES, bat_bytes, WEIGHTS, extensions, output
SRC = str(ROOT)
include_local = "--include-local-runtime" in sys.argv
OUT = output("offline-local" if include_local else "portable")
packages = extensions()
ROOT_FILES = [
    *APP_FILES, *INSTALL_FILES,
    "一键删除.bat",           # 旧版本被进程占住删不掉时给收件人用（bat 一律转 GBK+CRLF）
    "requirements-cpu.txt", "requirements-cuda.txt", *packages,
]
TREE_DIRS = [
    os.path.join(SRC, "kb"),            # 知识库条目（问答检索）
    os.path.join(SRC, "bank"),          # 题库 bank.jsonl（出码检索）
    os.path.join(SRC, "assets"),        # Vue 离线运行库（vue-2.7.16.min.js / vue3.js）
]
if include_local:
    if not all((ROOT / f).is_file() for f in ("ai/model/model.safetensors", "ai/py312/python.exe")):
        raise SystemExit("本地完整包需要模型和 CPU Python 环境")
    TREE_DIRS.extend([str(ROOT/"ai/model"), str(ROOT/"ai/py312")])
SKIP_DIRS = {"tmp", "hf-cache", "__pycache__", "Scripts"}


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
            raise FileNotFoundError(full)
        if f.endswith(".bat"):
            z.writestr("pattern-codegen/" + f, bat_bytes(full),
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
                if rel.replace(os.sep, "/") == "ai/model/README.md":
                    continue
                if not include_local and os.path.splitext(full)[1].lower() in WEIGHTS:
                    continue
                z.write(full, "pattern-codegen/" + rel.replace("\\", "/"))
                n += 1
                total += os.path.getsize(full)
# ---- 自检通过才认这个包：坏包一律留成 .bad 让人看见，不冒充成品 ----
need = ["pattern-codegen/" + f for f in
        [*ROOT_FILES, "bank/bank.jsonl", "assets/vue-2.7.16.min.js"]]
with zipfile.ZipFile(TMP) as z:
    bad = z.testzip()
    names = set(z.namelist())
missing = [p for p in need if p not in names] if bad is None else ["testzip FAIL: " + str(bad)]
for d in ["pattern-codegen/kb/", "pattern-codegen/ai/model/"] + (["pattern-codegen/ai/py312/"] if include_local else []):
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
