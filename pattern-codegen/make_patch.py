# -*- coding: utf-8 -*-
"""生成「覆盖式小更新包」：只装代码/文档/数据，不含模型与 Python 运行时（那 947MB 几乎不变）。
对方机器无论是哪个旧版，跑一次 更新.bat 就对齐到本版本。

产出：G:\\Tools\\pattern-codegen-patch-<版本>.zip
包内：files/<相对路径>、manifest.json、update.ps1、更新.bat、VERSION.txt

跑法：ai\\py312-cuda\\Scripts\\python.exe make_patch.py [--dev]
  --dev 额外带上 test_prompt.py / tests\\ / tools\\（想在对方机器上跑回归时才加）
"""
import hashlib
import io
import json
import os
import re
import sys
import zipfile

SRC = r"G:\Tools\pattern-codegen"
# 每机不同、绝不被补丁覆盖：模型、运行时、后端配置（CPU/GPU）、浮窗配置（绑定文件/窗口位置）
NEVER = {"ai/runtime_config.json", "ai浮窗_config.json"}

CODE_FILES = [
    "server.py", "retrieval.py", "assembler.py", "mockup_layout.py", "box_render.py",
    "review_exercises.py", "ocr_screen.ps1",
    "ai浮窗.pyw",
    "offline_app.py", "offline_check.py", "offline_engine.py",
    "启动.bat", "启动浮窗.bat", "启动离线AI.bat", "启动后端.py", "一键删除.bat",
    "README.txt", "docs/接入规范.md", "docs/使用说明.md", "docs/操作教程.md", "docs/迁移部署文档.md",
    "docs/复习题速查.txt", "VERSION.txt",
    "vscode-extension/ai-floater/ai-floater-0.6.1.vsix",
    "vscode-extension/box-editor/box-editor-0.2.0.vsix",
]
CODE_TREES = ["bank", "kb", "assets"]
DEV_FILES = ["test_prompt.py"]
DEV_TREES = ["tests", "tools"]

PS1 = r'''# pattern-codegen updater: backup then overwrite code/docs/data. Never touches ai\model,
# ai\py312, or the two per-machine config files. Keep this file ASCII-free? no - it is UTF-8 BOM.
param([string]$Target = "")
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$man = Get-Content -LiteralPath (Join-Path $here 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$ver = (Get-Content -LiteralPath (Join-Path $here 'VERSION.txt') -TotalCount 1 -Encoding UTF8).Trim()

if (-not $Target) {
    $guess = Split-Path -Parent $here
    if (Test-Path -LiteralPath (Join-Path $guess 'server.py')) { $Target = $guess }
    else {
        Write-Host "请输入 pattern-codegen 的安装目录（里面应有 server.py 和 ai 文件夹）：" -ForegroundColor Cyan
        $Target = (Read-Host).Trim('"').Trim()
    }
}
if (-not (Test-Path -LiteralPath (Join-Path $Target 'server.py'))) {
    Write-Host "停止：$Target 里没有找到 server.py，不像安装目录。" -ForegroundColor Red
    Read-Host "按回车退出"; exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $Target 'ai\model'))) {
    Write-Host "停止：$Target 里没有 ai\model，装的是残缺版，先用完整便携包安装。" -ForegroundColor Red
    Read-Host "按回车退出"; exit 1
}
$old = "无版本记录"
$oldPath = Join-Path $Target 'VERSION.txt'
if (Test-Path -LiteralPath $oldPath) { $old = (Get-Content -LiteralPath $oldPath -TotalCount 1 -Encoding UTF8).Trim() }
Write-Host ("安装目录: " + $Target)
Write-Host ("版本: " + $old + "  ->  " + $ver)
Write-Host "--- 本次更新内容 ---" -ForegroundColor Cyan
foreach ($l in (Get-Content -LiteralPath (Join-Path $here 'VERSION.txt') -Encoding UTF8)) {
    if ($l.Trim()) { Write-Host ("  " + $l.Trim()) }
}

# 1) stop the running backend / floater so nothing holds the files
$killed = @()
foreach ($p in (Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'")) {
    if ($p.CommandLine -and ($p.CommandLine -like '*server.py*' -or $p.CommandLine -like '*ai*pyw*')) {
        if ($p.CommandLine -like ('*' + $Target + '*')) {
            try { Stop-Process -Id $p.ProcessId -Force; $killed += $p.ProcessId } catch {}
        }
    }
}
if ($killed.Count -gt 0) { Write-Host ("已停止进程: " + ($killed -join ', ')) ; Start-Sleep -Seconds 2 }
else { Write-Host "没有在跑的本工具进程" }

# 2) backup every file we are about to overwrite
$ts = Get-Date -Format 'yyyyMMdd-HHmmss'
$bdir = Join-Path $Target ('_patch_backup\' + $ts)
$nBackup = 0
$nSame = 0
$changed = @()
foreach ($e in $man.files) {
    $dst = Join-Path $Target $e.path
    if (Test-Path -LiteralPath $dst) {
        # 已经跟新版一致的就不必备份了：重复打补丁时备份目录才不会塞满 243 份副本
        if ((Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLower() -eq $e.sha256) {
            $nSame++; continue
        }
        $changed += $e
        $bk = Join-Path $bdir $e.path
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $bk) | Out-Null
        Copy-Item -LiteralPath $dst -Destination $bk -Force
        $nBackup++
    } else {
        $changed += $e
    }
}
Write-Host ("已备份 " + $nBackup + " 个旧文件到 _patch_backup\" + $ts + "（另有 " + $nSame + " 个已是最新，不重复备份）")

# 3) overwrite
foreach ($e in $changed) {
    $srcf = Join-Path $here ('files\' + $e.path)
    $dst = Join-Path $Target $e.path
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    Copy-Item -LiteralPath $srcf -Destination $dst -Force
}

# 4) verify by hash
$bad = @()
foreach ($e in $man.files) {
    $dst = Join-Path $Target $e.path
    if (-not (Test-Path -LiteralPath $dst)) { $bad += ($e.path + ' 缺失'); continue }
    $h = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLower()
    if ($h -ne $e.sha256) { $bad += ($e.path + ' 哈希不符') }
}

$log = Join-Path $Target ('_patch_backup\' + $ts + '_更新日志.txt')
$lines = @((Get-Date -Format 'yyyy-MM-dd HH:mm:ss'),
           "from=$old to=$ver",
           "files=" + $man.files.Count + " updated=" + $changed.Count + " backedup=$nBackup same=$nSame killed=" + ($killed -join '/'),
           "verify=" + $(if ($bad.Count -eq 0) { "PASS" } else { ($bad -join '; ') }))
Set-Content -LiteralPath $log -Value $lines -Encoding UTF8

if ($bad.Count -gt 0) {
    Write-Host ("校验失败 " + $bad.Count + " 项：" + (($bad | Select-Object -First 5) -join '; ')) -ForegroundColor Red
    Write-Host ("旧文件都在 _patch_backup\" + $ts + " 里，可以手工还原。") -ForegroundColor Yellow
} elseif ($changed.Count -eq 0) {
    Write-Host ("已是最新，没有文件需要更新（" + $nSame + " 个文件哈希一致）。") -ForegroundColor Green
} else {
    Write-Host ("更新完成：实际替换 " + $changed.Count + " 个文件，共 " + $man.files.Count + " 个，校验全部通过。") -ForegroundColor Green
    Write-Host ("模型与运行时未改动；配置（绑定文件、CPU/GPU）也未改动。")
}
Write-Host ("日志: " + $log)
Read-Host "按回车退出"
'''

BAT = '''@echo off
rem pattern-codegen 补丁更新：覆盖代码/文档/数据，旧文件自动备份到 _patch_backup\\
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1"
'''


def gbk_bat(text):
    return text.replace("\n", "\r\n").encode("gbk")


def main():
    dev = "--dev" in sys.argv
    files = list(CODE_FILES) + DEV_FILES if dev else list(CODE_FILES)
    trees = list(CODE_TREES) + DEV_TREES if dev else list(CODE_TREES)

    entries = []
    for f in files:
        if f in NEVER:
            continue
        p = os.path.join(SRC, f.replace("/", os.sep))
        if not os.path.isfile(p):
            print("跳过（不存在）:", f)
            continue
        entries.append((f.replace("\\", "/"), p))
    for t in trees:
        for root, dirs, fs in os.walk(os.path.join(SRC, t)):
            dirs[:] = [d for d in dirs if d not in {"__pycache__", "tmp"}]
            for x in fs:
                if x.endswith(".pyc"):
                    continue
                full = os.path.join(root, x)
                entries.append((os.path.relpath(full, SRC).replace("\\", "/"), full))

    ver = io.open(os.path.join(SRC, "VERSION.txt"), encoding="utf-8").read().splitlines()[0].strip()
    manifest = {"version": ver, "built": __import__("time").strftime("%Y-%m-%d %H:%M"),
                "files": []}
    out = os.path.join(os.path.dirname(SRC), "pattern-codegen-patch-%s.zip" % ver)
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
        z.writestr("pc-patch/manifest.json",
                   json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
        z.writestr("pc-patch/VERSION.txt",
                   io.open(os.path.join(SRC, "VERSION.txt"), "rb").read())
        # update.ps1 必须带 BOM，否则 PowerShell 5.1 按 GBK 读中文会打断引号配对
        z.writestr("pc-patch/update.ps1", b"\xef\xbb\xbf" + PS1.encode("utf-8"))
        z.writestr("pc-patch/更新.bat", gbk_bat(BAT))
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
