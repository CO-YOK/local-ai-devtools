# -*- coding: utf-8 -*-
"""生成「原地升级包」：安装包带程序更新和模拟题教程，不含模型与 Python 运行时（那 947MB 几乎不变）。
对方机器无论是哪个旧版，跑一次 更新.bat 就对齐到本版本。

产出：dist\\pattern-codegen-patch-<版本>.zip
包内：files/<相对路径>、manifest.json、update.ps1、更新.bat、VERSION.txt

跑法：ai\\py312-cuda\\Scripts\\python.exe make_patch.py [--dev]
  --dev 额外带上 test_prompt.py / tests\\ / tools\\（想在对方机器上跑回归时才加）
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile

from package_files import ROOT, CODE, WEIGHTS, extensions, output
SRC = str(ROOT)
# 每机不同、绝不被补丁覆盖：模型、运行时、后端配置（CPU/GPU）、浮窗配置（绑定文件/窗口位置）
NEVER = {"ai/runtime_config.json", "ai浮窗_config.json"}

CODE_FILES = [
    "server.py", "retrieval.py", "assembler.py", "mockup_layout.py", "box_render.py",
    "review_exercises.py", "ocr_screen.ps1",
    "ai浮窗.pyw",
    "offline_app.py", "offline_check.py", "offline_engine.py",
    "启动.bat", "启动浮窗.bat", "启动离线AI.bat", "启动后端.py", "docs/联网增强与网页定制.md",
    "README.txt", "docs/接入规范.md", "docs/使用说明.md", "docs/操作教程.md", "docs/迁移部署文档.md",
    "docs/复习题速查.txt", "VERSION.txt",
]
CODE_TREES = ["assets"]
DEV_FILES = ["test_prompt.py", "test_assist.py", "test_exam_site.py", "test_c_fixed.py"]
DEV_TREES = ["tests", "tools"]

PS1 = (ROOT / "patch_update.ps1").read_text("utf-8-sig")
BAT = r'''@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1" @@MODE@@
set "rc=%errorlevel%"
pause
exit /b %rc%
'''

GUIDE = """AI 浮窗 v1.1 原地升级包（Windows）
1. 保存作业，退出要升级的 AI 浮窗、后端和离线问答窗口。无需卸载旧版本。
2. 完整解压 pc-patch，双击 更新.bat。不要在压缩包内部运行。
3. 如果已解压到原程序目录下，自动识别其父目录。否则粘贴原安装目录的完整路径后按回车。
   选里面有 server.py、ai浮窗.pyw、ai 文件夹的目录。也支持上一级 local-ai-devtools 仓库。
4. 看到校验通过后，仍从旧目录运行 启动浮窗.bat，确认显示 v1.1。
5. 如需撤回，退出程序，在同一个补丁目录双击 回退.bat，指定同一安装目录。

仅用于已有可运行环境的版本。保留模型、Python、CUDA、配置、个人题库、知识库和历史记录。
程序源码、网页资源、说明文件可能被替换，差异文件备份在原目录 _patch_backup 下。
补丁只更新程序，不覆盖已生成的作业。旧页面需要在副本中重新生成才能使用新模板。
可选扩展目录含三个 VSIX。已安装相同或更高版本可跳过。需要时在 VS Code 扩展菜单中选择从 VSIX 安装。
VS Code 如指向其他副本，应在设置里检查 aiFloater.toolDir 和 boxEditor.toolDir。
扩展与程序分开管理，回退仅还原程序。Logo 的独立浮窗环境不在此包内。
"""

def gbk_bat(text):
    return text.replace("\n", "\r\n").encode("gbk")


def main():
    dev = "--dev" in sys.argv
    files = list(CODE_FILES) + DEV_FILES if dev else list(CODE_FILES)
    trees = list(CODE_TREES) + DEV_TREES if dev else list(CODE_TREES)

    files += [name for name in CODE if not name.startswith("ai/")]
    vsix = [ROOT / name for name in extensions()]
    logo_dir = ROOT.parent / "logo-floater" / "vscode-extension"
    if (logo_dir / "node_modules/ag-psd/dist/bundle.js").is_file():
        subprocess.run([sys.executable, "build_vsix.py"], check=True, cwd=logo_dir)
        pkg = json.loads((logo_dir / "package.json").read_text("utf8"))
        vsix.append(logo_dir / (pkg["name"] + "-" + pkg["version"] + ".vsix"))
    else:
        print("Logo 插件未构建，请单独提供 VSIX。")
    entries = []
    for f in files:
        if f in NEVER:
            continue
        p = os.path.join(SRC, f.replace("/", os.sep))
        if not os.path.isfile(p):
            raise FileNotFoundError(p)
        entries.append((f.replace("\\", "/"), p))
    for t in trees:
        for root, dirs, fs in os.walk(os.path.join(SRC, t)):
            dirs[:] = [d for d in dirs if d not in {"__pycache__", "tmp"}]
            for x in fs:
                if x.endswith(".pyc") or os.path.splitext(x)[1].lower() in WEIGHTS:
                    continue
                full = os.path.join(root, x)
                entries.append((os.path.relpath(full, SRC).replace("\\", "/"), full))

    ver = io.open(os.path.join(SRC, "VERSION.txt"), encoding="utf-8").read().splitlines()[0].strip()
    manifest = {"version": ver, "built": __import__("time").strftime("%Y-%m-%d %H:%M"),
                "files": []}
    out = output("patch")
    tmp = out + ".part"
    total = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel, full in sorted(entries):
            raw = io.open(full, "rb").read()
            z.writestr("pc-patch/files/" + rel, raw)
            manifest["files"].append({"path": rel.replace("/", "\\"),
                                      "size": len(raw),
                                      "sha256": hashlib.sha256(raw).hexdigest()})
            total += len(raw)
        raw_manifest = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
        z.writestr("pc-patch/manifest.json", raw_manifest)
        for path in vsix:
            z.write(path, "pc-patch/可选扩展/" + path.name)
        z.writestr("pc-patch/升级说明.txt", GUIDE.encode("utf-8-sig"))
        tutorial = ROOT / "docs" / "模拟题网站作业教程.md"
        z.write(tutorial, "pc-patch/使用教程/模拟题网站作业教程.md")
        z.writestr("pc-patch/VERSION.txt",
                   io.open(os.path.join(SRC, "VERSION.txt"), "rb").read())
        # update.ps1 必须带 BOM，否则 PowerShell 5.1 按 GBK 读中文会打断引号配对
        z.writestr("pc-patch/update.ps1", b"\xef\xbb\xbf" + PS1.replace("@@HASH@@", hashlib.sha256(raw_manifest).hexdigest()).encode("utf-8"))
        z.writestr("pc-patch/更新.bat", gbk_bat(BAT.replace("@@MODE@@", "")))
        z.writestr("pc-patch/回退.bat", gbk_bat(BAT.replace("@@MODE@@", "-Rollback")))
    if os.path.exists(out):
        os.remove(out)
    os.replace(tmp, out)

    print("版本:", ver)
    print("文件数:", len(manifest["files"]), "原始 %.1f MB" % (total / 1048576))
    print("补丁包:", out, "%.2f MB" % (os.path.getsize(out) / 1048576))
    print("含开发件" if dev else "未含开发件（--dev 可加）")
    # 自检：能解开、清单齐、哈希对得上
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None, "zip 有损坏项"
        names = set(z.namelist())
        for need in ("pc-patch/manifest.json", "pc-patch/update.ps1", "pc-patch/VERSION.txt"):
            assert need in names, "缺 " + need
        assert any(n.endswith("更新.bat") for n in names), "缺 更新.bat"
        m = json.loads(z.read("pc-patch/manifest.json").decode("utf-8"))
        for e in m["files"][:100000]:
            got = hashlib.sha256(z.read("pc-patch/files/" + e["path"].replace("\\", "/"))).hexdigest()
            assert got == e["sha256"], "哈希不符 " + e["path"]
    print("自检: testzip PASS / 清单 %d 条哈希全对 / 更新.bat 为 GBK+CRLF" % len(manifest["files"]))


if __name__ == "__main__":
    main()
