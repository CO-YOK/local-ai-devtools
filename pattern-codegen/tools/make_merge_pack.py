# -*- coding: utf-8 -*-
"""打「合并包」：主机 A（本机）全量工程文件 + 基线快照 + 给另一台主机的三方合并工具。

和 make_patch.py（覆盖式补丁）的区别：另一台主机有自己的进度更新，不能覆盖，所以带基线做三方合并。
包内容（pc-merge/ 下）：
  VERSION.txt / META.json / 合并说明.md / merge_tool.py / manifest.json
  ours/files/<rel>   本机全部工程文件（不含 ai/model、ai/py312*、缓存/日志/备份、每机配置）
  base/files/<rel>   基线 2026-12-20.6 文件树（取自 pattern-codegen-portable-20261220.zip，同样剔除）
产出到项目父目录的 pattern-codegen-merge-<版本>.zip，可通过 PCG_BASE_ZIP 指定基线包。

跑法：ai\\py312\\python.exe tools\\make_merge_pack.py
"""
import datetime
import hashlib
import io
import json
import os
import sys
import zipfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORTABLE = os.environ.get("PCG_BASE_ZIP", os.path.join(os.path.dirname(SRC),"pattern-codegen-portable-20261220.zip"))
BASE_SOURCE = "pattern-codegen-portable-20261220.zip"
TOOLS = os.path.join(SRC, "tools")
MERGE_TOOL = os.path.join(TOOLS, "pc_merge_tool.py")
GUIDE = os.path.join(TOOLS, "pc_merge_guide.md")

# 与 pc_merge_tool.py 保持同一套排除规则
NEVER = ("ai/runtime_config.json", "ai浮窗_config.json")
SKIP_DIR_NAMES = {"__pycache__", "ai浮窗_backup", "_patch_backup", "_merge_backup",
                  ".git", ".vs", "node_modules", "hf-cache"}
SKIP_PREFIXES = ("ai/model/", "ai/py312/", "ai/py312-cuda/", "ai/tmp/")
SKIP_FILES = {"ai浮窗_log.txt", "ai浮窗_ocr.json", "ai浮窗_shot.png", "ai/try_exam_forms.log"}


def skip(rel):
    if rel in NEVER or rel in SKIP_FILES or rel.startswith(SKIP_PREFIXES):
        return True
    if rel.endswith((".pyc", ".pyo")):
        return True
    return any(p in SKIP_DIR_NAMES for p in rel.split("/")[:-1])


def scan_ours():
    out = {}
    for dp, dn, fn in os.walk(SRC):
        rd = os.path.relpath(dp, SRC).replace("\\", "/")
        if rd == ".":
            rd = ""
        dn[:] = [d for d in dn if d not in SKIP_DIR_NAMES
                 and not ((rd + "/" + d if rd else d) + "/").startswith(SKIP_PREFIXES)]
        for f in fn:
            rel = (rd + "/" + f) if rd else f
            if skip(rel):
                continue
            out[rel] = os.path.join(dp, f)
    return out


def load_base():
    z = zipfile.ZipFile(PORTABLE)
    prefix = "pattern-codegen/"
    files = {}
    base_ver = ""
    for n in z.namelist():
        if not n.startswith(prefix) or n.endswith("/"):
            continue
        rel = n[len(prefix):]
        if rel == "VERSION.txt":
            base_ver = z.read(n).decode("utf-8").splitlines()[0].strip()
        if skip(rel):
            continue
        files[rel] = z.read(n)
    return files, base_ver


def sha(b):
    return hashlib.sha256(b).hexdigest()


def norm_eol(b):
    if b"\x00" in b[:8192]:
        return b
    return b.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def main():
    ours = scan_ours()
    base, base_ver = load_base()
    with open(os.path.join(SRC, "VERSION.txt"), "rb") as fh:
        ver_raw = fh.read()
    ver = ver_raw.decode("utf-8").splitlines()[0].strip()
    tool_src = open(MERGE_TOOL, "rb").read()
    guide_src = open(GUIDE, "rb").read()

    # ours 必须把合并工具/说明/打包脚本自己带上（它们在 tools\ 里）
    for need in ("tools/pc_merge_tool.py", "tools/pc_merge_guide.md", "tools/make_merge_pack.py",
                 "server.py", "ai浮窗.pyw", "VERSION.txt", "test_prompt.py",
                 "bank/bank.jsonl", "kb/README.md", "assets/vue-2.7.16.min.js"):
        if need not in ours:
            print("缺少必需文件:", need)
            return 1
    if not base_ver:
        print("基线 zip 里读不到 VERSION.txt")
        return 1

    ours_sha = {}
    base_sha = {}
    zpath = os.path.join(os.path.dirname(SRC), "pattern-codegen-merge-%s.zip" % ver)
    tmp = zpath + ".part"
    if os.path.exists(tmp):
        os.remove(tmp)

    delta_mod, delta_add, delta_del = [], [], []
    for rel in sorted(set(ours) | set(base)):
        if rel in ours:
            data = open(ours[rel], "rb").read()
            ours_sha[rel] = sha(data)
            if rel not in base:
                delta_add.append(rel)
            elif base[rel] != data and norm_eol(base[rel]) != norm_eol(data):
                delta_mod.append(rel)
        if rel in base:
            base_sha[rel] = sha(base[rel])
            if rel not in ours:
                delta_del.append(rel)

    meta = {
        "version": ver,
        "base_version": base_ver,
        "base_source": BASE_SOURCE,
        "built": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "files_ours": len(ours_sha),
        "files_base": len(base_sha),
        "our_delta_vs_base": {"modified": delta_mod, "added": delta_add, "deleted": delta_del},
        "never_merged": list(NEVER),
        "excluded": ["ai/model/（模型权重）", "ai/py312/、ai/py312-cuda/（Python 运行时）",
                     "ai/tmp/、__pycache__/、ai浮窗_backup/、_patch_backup/、_merge_backup/",
                     "ai浮窗_log.txt、ai浮窗_ocr.json、ai浮窗_shot.png、ai/try_exam_forms.log",
                     "ai/runtime_config.json、ai浮窗_config.json（每机配置，永不合并）"],
    }

    total = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        def put(arc, data):
            nonlocal total
            z.writestr("pc-merge/" + arc, data)
            total += len(data)
            return data

        put("VERSION.txt", ver_raw)
        put("META.json", json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8"))
        put("合并说明.md", guide_src)
        put("merge_tool.py", tool_src)
        put("manifest.json", json.dumps({"version": ver, "base_version": base_ver,
                                         "ours": ours_sha, "base": base_sha},
                                        ensure_ascii=False, indent=1).encode("utf-8"))
        for rel in sorted(ours_sha):
            put("ours/files/" + rel, open(ours[rel], "rb").read())
        for rel in sorted(base_sha):
            put("base/files/" + rel, base[rel])

    os.replace(tmp, zpath)

    # ---- 自检 ----
    with zipfile.ZipFile(zpath) as z:
        assert z.testzip() is None, "zip 损坏"
        names = z.namelist()
        assert "pc-merge/merge_tool.py" in names and "pc-merge/合并说明.md" in names
        assert "pc-merge/META.json" in names and "pc-merge/manifest.json" in names
        assert not any("/ai/model/" in n or "/ai/py312" in n for n in names), "混进了模型/运行时"
        assert not any(n.endswith(("/ai/runtime_config.json", "/ai浮窗_config.json")) for n in names), "混进了每机配置"
        m = json.loads(z.read("pc-merge/manifest.json").decode("utf-8"))
        for rel, h in m["ours"].items():
            got = hashlib.sha256(z.read("pc-merge/ours/files/" + rel)).hexdigest()
            assert got == h, "ours 哈希不符 " + rel
        for rel, h in m["base"].items():
            got = hashlib.sha256(z.read("pc-merge/base/files/" + rel)).hexdigest()
            assert got == h, "base 哈希不符 " + rel
        assert z.read("pc-merge/merge_tool.py") == tool_src

    print("版本: %s（基线 %s）" % (ver, base_ver))
    print("ours 文件数: %d   base 文件数: %d   原始合计 %.1f MB" % (len(ours_sha), len(base_sha), total / 1048576))
    print("主机A 相对基线: 修改 %d / 新增 %d / 删除 %d" % (len(delta_mod), len(delta_add), len(delta_del)))
    print("  修改:", ", ".join(delta_mod))
    print("  删除:", ", ".join(delta_del) or "无")
    print("合并包:", zpath, "%.2f MB" % (os.path.getsize(zpath) / 1048576))
    print("自检: testzip PASS / manifest 哈希全对 / 无模型与运行时 / 无每机配置")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace") \
        if not hasattr(sys.stdout, "reconfigure") else sys.stdout
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
