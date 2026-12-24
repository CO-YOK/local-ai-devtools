# -*- coding: utf-8 -*-
"""查综合题（t5 图书管理）为什么会漏要求：把后端实际拼出来的提示词逐条对照题面。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\why_t5.py"""
import io
import os
import re
import sys

# stdout 包装由 PYTHONIOENCODING 处理
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

TOPIC = io.open(os.path.join(ROOT, "tests", "fixtures", "exam-forms",
                            "t5-struct", "topic.txt"), encoding="utf-8").read().strip()


class Cap:
    def apply_chat_template(self, messages, **kw):
        self.messages = messages
        return "\n".join(m["content"] for m in messages)


cap = Cap()
old = S._TOK
S._TOK = cap
try:
    prompt, hints, refs = S.build_prompt("c", TOPIC)
    kb_txt, bank_txt = S.refs_block(refs, "c", TOPIC)
    form = S.detect_form("c", TOPIC)
    mx = S.max_new("c", TOPIC)
finally:
    S._TOK = old

print("=== 题面 ===")
print(TOPIC)
print("\n=== 判成题型 / 输出上限 ===", form, "/", mx)

# 题面里的每一条要求，是否原样进了提示词
print("\n=== 要求逐条落地检查（在最终提示词里搜原句） ===")
for line in TOPIC.splitlines():
    t = line.strip()
    if not t:
        continue
    frag = re.sub(r"^\d+\)|^[①②③]", "", t).strip()
    in_prompt = frag in prompt
    print(("  [进] " if in_prompt else "  [丢] ") + t[:60])

print("\n=== 注入的写法提示 topic_hints ===")
for h in (hints or [])[:12]:
    print("  -", h)

print("\n=== 注入的相近题 refs（mode=c） ===")
print(kb_txt[:400] or "  (kb 无)")
print(bank_txt[:1200] or "  (bank 无)")

print("\n=== 命中本题的验收规则 CHECKS ===")
for m, topic_re, code_re, label in S.CHECKS:
    if m == "c" and re.search(topic_re, TOPIC, re.I):
        print("  -", label, "| 代码里要找:", code_re)

print("\n=== 最终提示词全文（%d 字） ===" % len(prompt))
print(prompt)
