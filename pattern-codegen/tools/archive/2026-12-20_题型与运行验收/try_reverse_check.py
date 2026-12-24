# -*- coding: utf-8 -*-
"""反向验证：把改错/填空题的卷面原码（没改/没填）当成「答案」交给验收器，看它抓不抓得住。
不碰模型，只走 finish 的验收段。跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\try_reverse_check.py"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

FX = os.path.join(ROOT, "tests", "fixtures", "exam-variants")
S.RUN_TIMEOUT = 3
def read_any(path):
    raw = io.open(path, "rb").read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gbk")


rows = []
for name in sorted(os.listdir(FX)):
    d = os.path.join(FX, name)
    sp = os.path.join(d, "src.txt")
    if not os.path.isfile(sp):
        continue
    topic = read_any(os.path.join(d, "topic.txt"))
    src = read_any(sp)
    text = S.with_src(topic, src)
    form = S.detect_form("c", text)
    b = S.finish("c", text, "```c\n" + src + "\n```", 1, False, [],
                 refs=S.collect_refs("c", text))
    rows.append({"id": name, "form": form, "compile": b["compile"]["state"],
                 "run": b["run"], "misses": b["misses"], "notes": b["notes"]})
    print("=== %s（判成 %s，交上去的是没动过的卷面原码）===" % (name, form))
    print("   编译:", b["compile"]["state"], "| 运行:", b["run"]["state"],
          "| 期望比对:", b["run"]["match"], "| 锚点:", b["run"]["key"] or "无")
    print("   漏项:", "、".join(b["misses"]) or "无")

io.open(os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收", "reverse_check.json"),
        "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
