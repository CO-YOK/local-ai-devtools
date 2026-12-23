# -*- coding: utf-8 -*-
"""对照实验：变体题本来不在题库里（只能验「能不能编译/会不会跑不完」），
给它们的 answer.c 真跑出来的结果补成 bank 条目后，运行验收能不能升级成「输出对不对」。
脚本自带还原：跑完把 bank.jsonl 恢复原样。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\try_bank_anchor_ab.py"""
import io
import json
import os
import shutil
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK = os.path.join(ROOT, "bank", "bank.jsonl")
BAK = os.path.join(ROOT, "ai", "tmp", "bank_before_ab.jsonl")
FX = os.path.join(ROOT, "tests", "fixtures", "exam-variants")

ADDS = [
    {"id": "var-t6-fill", "kind": "c", "use": ["code"], "source": "bank",
     "title": "变体：偶数个数与偶数之和填空",
     "topic": "C语言填空题。输入n个正整数，统计偶数个数并求偶数之和。补全循环上界、偶数判断、累加对象和输出参数。",
     "tags": "变体题,填空题,偶数,循环,累加,计数", "ref": "", "points": [],
     "input": "4\n2 3 8 7\n", "expected": "偶数个数：2\n偶数之和为：10"},
    {"id": "var-t8-fix", "kind": "c", "use": ["code"], "source": "bank",
     "title": "变体：阶乘改错",
     "topic": "C语言改错题。输入正整数n求n的阶乘。原码把 scanf_s 的地址符漏了、while 边界少一次、用 %d 输出 double。",
     "tags": "变体题,改错题,阶乘,while,格式符,scanf_s", "ref": "", "points": [],
     "input": "5\n", "expected": "120\n! 24"},
]


def read_any(path):
    raw = io.open(path, "rb").read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gbk")


def ask(name):
    topic = read_any(os.path.join(FX, name, "topic.txt"))
    src = read_any(os.path.join(FX, name, "src.txt"))
    body = json.dumps({"mode": "c", "text": topic, "src": src}).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:9431/api/generate", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read().decode("utf-8"))
    run = d.get("run") or {}
    print("%-10s 判成%-6s 编译%-6s 运行%-8s 锚点=%-12s 期望比对=%-5s %.1fs"
          % (name, d.get("form"), d.get("compile", {}).get("state"), run.get("state"),
             run.get("key") or "无", run.get("match"), time.time() - t0))
    if run.get("missing"):
        print("           对不上的行:", " / ".join(run["missing"]))
    print("           漏项:", "、".join(d.get("misses") or []) or "无")
    return d


def compact(name, d):
    run = d.get("run") or {}
    return {"id": name, "form": d.get("form"), "compile": d.get("compile", {}).get("state"),
            "run": run.get("state"), "key": run.get("key"), "match": run.get("match"),
            "missing": run.get("missing"), "misses": d.get("misses"), "notes": d.get("notes")}


shutil.copyfile(BANK, BAK)
rows = []
try:
    with io.open(BANK, "a", encoding="utf-8", newline="\n") as f:
        for e in ADDS:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print("--- 补了样例之后 ---")
    for n in ("t6-fill", "t8-fix"):
        rows.append({"phase": "with_sample", **compact(n, ask(n))})
finally:
    shutil.copyfile(BAK, BANK)
    print("bank.jsonl 已还原（备份留在", BAK, "）")
    print("--- 还原后再问一次，锚点应回到「无」 ---")
    for n in ("t8-fix",):
        rows.append({"phase": "no_sample", **compact(n, ask(n))})
io.open(os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收", "bank_anchor_ab.json"),
        "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
