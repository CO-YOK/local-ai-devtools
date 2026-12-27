# -*- coding: utf-8 -*-
"""一键跑全套测试，原始输出与汇总落到 testlogs/<版本戳>/。

跑法（用哪个解释器就用哪个，别用系统 python）：
    "<TOOL>\\ai\\py312\\python.exe" run_tests.py
    "<TOOL>\\ai\\py312\\python.exe" run_tests.py --only prompt,assist
    "<TOOL>\\ai\\py312\\python.exe" run_tests.py --out testlogs/v1.0-rc1
    "<TOOL>\\ai\\py312\\python.exe" run_tests.py --list

设计上的三条约束：
1. 不启后端、不加载模型、不抢 9431。部分套件会调用本机 MSVC、Node 或浏览器。
2. 判定只看退出码，不看输出里有没有 PASS 字样——避免把「脚本自己没跑起来」读成通过。
3. 每个套件的 stdout+stderr 原样存文件，汇总里记命令、耗时、退出码。
   任何套件被跳过都会在 SUMMARY.md 里标 NOT RUN / SKIP，不会静默算过。
"""
import argparse, io, os, platform, shutil, subprocess, sys, time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.abspath(__file__))
VERSION = ""


def read_version():
    try:
        with io.open(os.path.join(ROOT, "VERSION.txt"), encoding="utf-8-sig") as fh:
            return fh.readline().strip() or "unknown"
    except Exception:
        return "unknown"


def py(*args):
    return [sys.executable] + list(args)


def suites():
    """(键, 说明, 命令, 需要的可执行文件)"""
    node = shutil.which("node")
    out = [
        ("core", "配置、文件、注册表和替代模型", py("test_core.py"), sys.executable),
        ("prompt", "后端规则回归（提示词/验收/题型，含真调 cl 的几条）",
         py("test_prompt.py"), sys.executable),
        ("exam_site", "企业站题面与素材回归", py("test_exam_site.py"), sys.executable),
        ("c_fixed", "C 固定输出与直角三角形（无 MSVC 时跳过真编译用例）",
         py("test_c_fixed.py"), sys.executable),
        ("assist", "浮窗离线辅助逻辑单测（assist.py / retrieval.py）",
         py("-m", "unittest", "-v", "test_assist.py"), sys.executable),
        ("dot_position", "轮播圆点位置识别与调整回归", py("test_dot_position.py"),
         sys.executable),
        ("site_customize", "网页换 LOGO/轮播图/改参数回归", py("test_site_customize.py"),
         sys.executable),
        ("qa_memory", "问答历史、截图副本与用量统计回归", py("test_qa_memory.py"),
         sys.executable),
        ("online_enhance", "联网增强（假接口）流式/视觉/错误处理回归", py("test_online_enhance.py"),
         sys.executable),
    ]
    if sys.platform == "win32":
        out.append(("floater_startup", "浮窗启动、文件绑定及题库参考开关",
                    py("test_floater_startup.py"), sys.executable))
    for flag in ("--testtopic", "--testwrite", "--testrefs", "--testdev", "--testscaffold"):
        out.append(("floater" + flag, "ai浮窗.pyw " + flag,
                    py("ai浮窗.pyw", flag), sys.executable))
    out.append(("ext-ai-floater", "VS Code ai-floater 扩展测试",
                [node, os.path.join("vscode-extension", "ai-floater", "test", "test.js")],
                node))
    for f in ("host.test.js", "bridge.test.js", "extension.test.js"):
        out.append(("ext-box-" + f.split(".")[0], "VS Code box-editor " + f,
                    [node, os.path.join("vscode-extension", "box-editor", "test", f)],
                    node))
    return out


def env_snapshot():
    lines = ["# 环境快照 %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
             "os      : %s %s" % (platform.system(), platform.release()),
             "python  : %s" % sys.version.split()[0],
             "argv[0] : %s" % sys.executable,
             "node    : %s" % (shutil.which("node") or "未找到")]
    try:
        import importlib.metadata as m
        for p in ("torch", "transformers", "tokenizers", "safetensors", "numpy", "Pillow"):
            try:
                lines.append("%-8s: %s" % (p, m.version(p)))
            except Exception:
                lines.append("%-8s: 未安装" % p)
        try:
            import torch
            lines.append("cuda    : available=%s version=%s" % (torch.cuda.is_available(), torch.version.cuda))
        except Exception:
            pass
    except Exception as e:
        lines.append("依赖读取失败: %r" % e)
    vs = [p for p in (r"C:\Program Files (x86)\Microsoft Visual Studio\2019",
                      r"C:\Program Files\Microsoft Visual Studio\2019",
                      r"C:\Program Files (x86)\Microsoft Visual Studio\2022",
                      r"C:\Program Files\Microsoft Visual Studio\2022") if os.path.isdir(p)]
    lines.append("VS      : %s" % (vs[0] if vs else "未装（test_prompt 里真编译那几条会失败）"))
    lines.append("VERSION : %s" % VERSION)
    return "\n".join(lines) + "\n"


def main():
    global VERSION
    ap = argparse.ArgumentParser(description="跑全套测试并把原始输出存进 testlogs/<版本戳>/")
    ap.add_argument("--only", help="逗号分隔的套件键，默认全部")
    ap.add_argument("--out", help="输出目录，默认 testlogs/<VERSION.txt 首行>")
    ap.add_argument("--list", action="store_true", help="只列套件")
    args = ap.parse_args()

    VERSION = read_version()
    all_suites = suites()
    if args.list:
        for k, desc, cmd, need in all_suites:
            print("%-22s %s%s" % (k, desc, "" if need else "   [依赖缺失]"))
        return 0

    if args.only is not None:
        prefixes = tuple(x.strip() for x in args.only.split(","))
        for prefix in prefixes:
            if not prefix or not any(row[0].startswith(prefix) for row in all_suites):
                ap.error("无效的套件名或前缀 %r，请用 --list 查看" % prefix)
        all_suites = [row for row in all_suites if row[0].startswith(prefixes)]
    outdir = os.path.join(ROOT, args.out) if args.out else os.path.join(ROOT, "testlogs", VERSION)
    os.makedirs(outdir, exist_ok=True)

    rows, failed = [], []
    for key, desc, cmd, need in all_suites:
        if not need:
            rows.append((key, desc + "（缺 node，跳过）", "SKIP", "-", "-", ""))
            print("%-22s %-6s %s" % (key, "SKIP", desc + " —— 没找到 node"))
            continue
        name = key.replace("/", "_")
        t0 = time.perf_counter()
        try:
            p = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               encoding="utf-8", errors="replace", timeout=900,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            code, text = p.returncode, p.stdout or ""
        except subprocess.TimeoutExpired:
            code, text = 124, "TIMEOUT after 900s\n"
        except Exception as e:
            code, text = 125, "启动失败: %r\n" % (e,)
        dur = time.perf_counter() - t0
        with io.open(os.path.join(outdir, name + ".txt"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("$ %s\n$ cwd=%s\n$ exit=%d  %.1fs\n\n" % (" ".join(cmd), ROOT, code, dur))
            fh.write(text)
        state = "PASS" if code == 0 else "FAIL"
        if code != 0:
            failed.append(key)
        tail = next((l.strip() for l in reversed(text.strip().split("\n")) if l.strip()), "")
        rows.append((key, desc, state, code, "%.1fs" % dur, tail[:60]))
        print("%-22s %-6s exit=%-4s %5.1fs  %s" % (key, state, code, dur, desc))

    with io.open(os.path.join(outdir, "env.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(env_snapshot())

    passed = sum(1 for r in rows if r[2] == "PASS")
    skipped = sum(1 for r in rows if r[2] == "SKIP")
    lines = ["# 测试汇总 %s" % VERSION, "",
             "跑法：`\"<TOOL>\\ai\\py312\\python.exe\" run_tests.py`（解释器：%s）" % sys.executable,
             "",
             "| 套件 | 说明 | 结果 | 退出码 | 耗时 | 脚本自报的末行 |",
             "| --- | --- | --- | --- | --- | --- |"]
    for k, d, s, c, t, tl in rows:
        mark = {"PASS": "通过", "FAIL": "**失败**", "SKIP": "跳过"}[s]
        lines.append("| `%s` | %s | %s | %s | %s | %s |" % (k, d, mark, c, t, tl.replace("|", "\\|")))
    lines += ["", "**通过 %d / 失败 %d / 跳过 %d**" % (passed, len(failed), skipped), "",
              "环境快照见 `env.txt`，各套件原始输出见同名 `.txt`。", ""]
    if failed:
        lines.append("失败套件：%s —— 打开对应 .txt 看断言行，别只看结论。" % ", ".join("`%s`" % f for f in failed))
    else:
        lines.append("本轮没有失败套件。")
    with io.open(os.path.join(outdir, "SUMMARY.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n汇总 -> %s" % os.path.join(outdir, "SUMMARY.md"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
