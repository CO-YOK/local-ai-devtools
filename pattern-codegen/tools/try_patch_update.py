# -*- coding: utf-8 -*-
"""补丁更新器的落地实测：造一个假的「旧版安装目录」，跑 update.ps1，验证
覆盖 / 备份 / 校验 / 配置不被碰 / 幂等 六件事。跑完把结论打出来。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\try_patch_update.py"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import zipfile

TMP = r"C:\Users\lenovo\AppData\Local\Temp"
OLD = os.path.join(TMP, "old_install")
PATCH = os.path.join(TMP, "patch_extract")
SRC = r"G:\Tools\pattern-codegen"
import glob
import re
_cands = sorted(glob.glob(os.path.join(os.path.dirname(SRC), "pattern-codegen-patch-*.zip")),
                key=lambda p: re.findall(r"\d+", os.path.basename(p)))
ZIP = _cands[-1] if _cands else None


def sha(p):
    return hashlib.sha256(io.open(p, "rb").read()).hexdigest()


def reset_old():
    if os.path.isdir(OLD):
        shutil.rmtree(OLD)
    os.makedirs(os.path.join(OLD, "ai", "model"))
    os.makedirs(os.path.join(OLD, "bank"))
    io.open(os.path.join(OLD, "server.py"), "w", encoding="utf-8").write("# 旧版\nx = 1\n")
    io.open(os.path.join(OLD, "bank", "bank.jsonl"), "w", encoding="utf-8").write('{"id":"old"}\n')
    io.open(os.path.join(OLD, "VERSION.txt"), "w", encoding="utf-8").write("2026-12-18.1\n旧版说明\n")
    # 两个每机配置：补丁绝不能碰
    io.open(os.path.join(OLD, "ai浮窗_config.json"), "w", encoding="utf-8").write(
        json.dumps({"watch_file": "D:\\我的\\题.c", "alpha": 0.9}, ensure_ascii=False))
    io.open(os.path.join(OLD, "ai", "runtime_config.json"), "w", encoding="utf-8").write(
        json.dumps({"device": "cuda", "python": "ai\\py312-cuda\\Scripts\\python.exe"}))


def run_update(patch_dir):
    # PowerShell 控制台输出是 GBK(936)，按 utf-8 解码会把中文糊成乱码、断言全假
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", os.path.join(patch_dir, "update.ps1"), "-Target", OLD],
                       capture_output=True, text=True, encoding="gbk", errors="replace",
                       input="\n")
    return r


def main():
    reset_old()
    if os.path.isdir(PATCH):
        shutil.rmtree(PATCH)
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(PATCH)
    patch_dir = os.path.join(PATCH, "pc-patch")

    cfg_before = sha(os.path.join(OLD, "ai浮窗_config.json"))
    rt_before = sha(os.path.join(OLD, "ai", "runtime_config.json"))
    r = run_update(patch_dir)
    print("--- 第一次运行输出 ---")
    print((r.stdout or "").strip()[:900])
    if r.returncode:
        print("stderr:", (r.stderr or "")[:400])

    man = json.loads(io.open(os.path.join(patch_dir, "manifest.json"), encoding="utf-8").read())

    def want(name):
        return next(e for e in man["files"] if e["path"].replace("\\", "/") == name)["sha256"]

    new_server = want("server.py")
    new_bank = want("bank/bank.jsonl")
    backups = [d for d in os.listdir(os.path.join(OLD, "_patch_backup")) if d != "更新日志.txt"
               and not d.endswith("_更新日志.txt")] if os.path.isdir(os.path.join(OLD, "_patch_backup")) else []
    bk = os.path.join(OLD, "_patch_backup", backups[0]) if backups else ""

    checks = [
        ("server.py 被覆盖成新版", sha(os.path.join(OLD, "server.py")) == new_server),
        ("bank.jsonl 被覆盖成新版", sha(os.path.join(OLD, "bank", "bank.jsonl")) == new_bank),
        ("VERSION.txt 升到包内清单声明的版本",
         io.open(os.path.join(OLD, "VERSION.txt"), encoding="utf-8").read().splitlines()[0].strip()
         == man["version"]),
        ("旧 server.py 有备份且内容还是旧的",
         bool(bk) and os.path.isfile(os.path.join(bk, "server.py"))
         and io.open(os.path.join(bk, "server.py"), encoding="utf-8").read().startswith("# 旧版")),
        ("旧 bank.jsonl 也有备份", bool(bk) and os.path.isfile(os.path.join(bk, "bank", "bank.jsonl"))),
        ("浮窗配置（绑定文件/透明度）未被改动",
         sha(os.path.join(OLD, "ai浮窗_config.json")) == cfg_before),
        ("后端配置（CPU/GPU 选择）未被改动",
         sha(os.path.join(OLD, "ai", "runtime_config.json")) == rt_before),
        ("写了更新日志", any(f.endswith("_更新日志.txt")
                     for f in os.listdir(os.path.join(OLD, "_patch_backup")))),
        ("退出码 0", r.returncode == 0),
    ]
    # 幂等：再跑一次，全部文件仍与清单一致，且不会把新文件当旧文件丢备份
    r2 = run_update(patch_dir)
    backups2 = sorted(d for d in os.listdir(os.path.join(OLD, "_patch_backup"))
                      if not d.endswith("_更新日志.txt"))
    checks.append(("第二次运行仍校验通过", "校验失败" not in (r2.stdout or "")))
    checks.append(("重复打补丁不破坏文件", sha(os.path.join(OLD, "server.py")) == new_server))
    checks.append(("第二次识别为「已是最新」且不再塞备份",
                   "已是最新" in (r2.stdout or "") and len(backups2) == len(backups)))

    print("\n--- 断言 ---")
    bad = 0
    for name, ok in checks:
        print(("PASS " if ok else "FAIL ") + name)
        bad += 0 if ok else 1
    print("\n结论:", "全部通过" if not bad else "%d 条失败" % bad)


if __name__ == "__main__":
    main()
