# -*- coding: utf-8 -*-
"""拿上一轮真实生成的两份错答案，验证新加的判定能不能拦住它们（不调模型，确定性复跑）。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\verify_catches.py"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

FX = os.path.join(ROOT, "tests", "fixtures", "exam-forms")
S.RUN_TIMEOUT = 4


def read_any(p):
    raw = io.open(p, "rb").read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gbk")


def ask(cid, code):
    topic = read_any(os.path.join(FX, cid, "topic.txt"))
    sp = os.path.join(FX, cid, "src.txt")
    src = read_any(sp) if os.path.isfile(sp) else ""
    text = S.with_src(topic, src)
    b = S.finish("c", text, "```c\n" + code + "\n```", 1, False, [],
                 refs=S.collect_refs("c", text))
    return b


SRC_JSON = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\lenovo\AppData\Local\Temp\forms_final.json"
gen = {g["id"]: g for g in json.load(io.open(SRC_JSON, encoding="utf-8"))}
print("读的是", SRC_JSON)

for cid, note in (("t2-fix", "上一轮：把固定 4×5 循环改成 scanf 读 row/col，写成 for(row=1;row<=row;row++) 死循环"),
                  ("t3-sort", "上一轮：喂了 L08-2 的样例（不带个数）跑出 1 2 3 7 9，看着像排序错"),
                  ("t4-app", "上一轮：ceil 作用在金额而不是重量上，算成 27.00（这份可能是另一段代码）")):
    g = gen.get(cid)
    if not g:
        print("没有", cid, "的生成结果，跳过")
        continue
    b = ask(cid, g["code"])
    run = b["run"]
    print("=" * 74)
    print("%s　问题：%s" % (cid, note))
    print("   锚点:", run.get("key") or "无", "| 运行:", run.get("state"),
          "| 期望比对:", run.get("match"), "| 对不上:", run.get("missing") or "—")
    print("   漏项:", "、".join(b["misses"]) or "无")
    caught = bool([m for m in b["misses"] if "却加了 scanf_s" in m or "没要求输入" in m
                   or "输出和参考答案不一致" in m or "没在限时内跑完" in m])
    if not b["misses"] and run.get("match") is True:
        print("   判定: — 这份答案本身是对的（无漏项且输出一致），不是放过")
    else:
        print("   判定:", "✓ 新规则抓住了" if caught else "✗ 仍然放过")
