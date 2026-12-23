# -*- coding: utf-8 -*-
"""端到端实测：用本机的 Qwen2.5-Coder-0.5B 把复习题的填空/改错/常规各生成一次，
看题型判定、末尾说明注释、编译与运行验收是不是真的按考试要求落地。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\try_exam_forms.py"""
import io
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

FX = os.path.join(ROOT, "tests", "fixtures", "exam-forms")
CASES = [
    ("复习题一 填空", "t1-fill", True),
    ("复习题二 改错", "t2-fix", True),
    ("复习题四 应用（常规对照）", "t4-app", False),
]


def fx(name, kind="topic"):
    p = os.path.join(FX, name, kind + ".txt")
    return io.open(p, encoding="utf-8").read() if os.path.isfile(p) else ""


log = io.open(os.path.join(ROOT, "ai", "try_exam_forms.log"), "w", encoding="utf-8")


def say(s):
    print(s)
    log.write(s + "\n")
    log.flush()


t0 = time.time()
S.load_model()
say("模型: %s | 设备: %s | 载入用时 %.1fs" % (S.AI["model"], S.AI["device"], time.time() - t0))
say("编译器: %s" % (S._VC["cl"] or "没找到"))

for title, name, has_src in CASES:
    topic = fx(name)
    src = fx(name, "src") if has_src else ""
    text = S.with_src(topic, src)
    form = S.detect_form("c", text)
    say("\n===== %s（判成 %s）=====" % (title, form))
    t1 = time.time()
    b = S.do_generate("c", text)
    if not b.get("ok"):
        say("生成失败: %s" % b.get("reason"))
        continue
    say("用时 %.1fs | 漏项: %s" % (time.time() - t1, "、".join(b["misses"]) or "无"))
    say("编译: %s | 运行: %s | 锚点: %s | 输出一致: %s"
        % (b["compile"]["state"], b["run"]["state"], b["run"]["key"] or "无", b["run"]["match"]))
    if b["run"]["missing"]:
        say("对不上的行: %s" % " / ".join(b["run"]["missing"]))
    say("实际 stdout: %r" % (b["run"]["stdout"][:160],))
    code = b["code"]
    say("代码 %d 行 | 末尾说明注释: %s（来源: %s）"
        % (len(code.splitlines()), "有" if "// ====" in code else "没有", b.get("notes") or "无"))
    say("--- 代码尾部 14 行 ---")
    say("\n".join(code.splitlines()[-14:]))

say("\n总计 %.1fs" % (time.time() - t0))
log.close()
