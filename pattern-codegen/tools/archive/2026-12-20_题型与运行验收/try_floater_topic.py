# -*- coding: utf-8 -*-
"""只验证浮窗的题面识别与骨架抓取会不会认这批演示文件（不打后端、不起窗）。"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = io.open(os.path.join(ROOT, "ai浮窗.pyw"), encoding="utf-8").read()
ns = {"__name__": "probe_only", "__file__": os.path.join(ROOT, "ai浮窗.pyw")}
exec(compile(src.split("def main()")[0], "ai浮窗.pyw", "exec"), ns)

for name in ("t1-fill", "t2-fix", "t4-app"):
    p = os.path.join(ROOT, "demo_exam", name + ".c")
    topic, note, lang, head_end, raw = ns["parse_topic"](ns["read_source"](p), ".c")
    body = ns["watched_body"](p)
    print("%-8s 模式=%-5s 题面 %d 行 | 注释块到第 %d 行 | 骨架 %d 行"
          % (name, lang, len(topic.splitlines()), head_end, len(body.splitlines()) if body else 0))
    print("         题面首行:", topic.splitlines()[0][:44])
