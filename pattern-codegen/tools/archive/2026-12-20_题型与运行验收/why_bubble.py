# -*- coding: utf-8 -*-
"""查「冒泡排序」这道题为什么生成成那样：把后端实际拼出来的提示词打出来看污染源。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\why_bubble.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

TOPIC = "冒泡排序。"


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
finally:
    S._TOK = old

print("=== 题面 ===", repr(TOPIC))
print("\n=== 注入的写法提示 topic_hints ===")
for h in hints:
    print("  -", h.replace("\n", " ")[:160])
print("\n=== 检索到的题库相近题 ===")
for r in refs:
    print("  -", r["id"], round(r["score"], 3), "|", (r.get("topic") or "")[:95],
          "| 给了骨架吗:", "有" if r.get("ref") and S._shape(TOPIC) == S._shape(r.get("topic")) else "没有")
print("\n=== 拼进提示词的「相近题参考」原文 ===")
print(bank_txt.strip() or "(空)")
print("\n=== 防错检查表 ===")
for i, x in enumerate(S.anti_error_rules("c", TOPIC), 1):
    print("  %d." % i, x[:112])
print("\n=== 编译不过会不会触发补轮 ===")
lab = "编译不过：第8行 error C2057: 应输入常量表达式"
print("  这条漏项有补法吗:", bool(S.miss_adds([lab]).get(lab)), "→", S.miss_adds([lab]))
print("  也就是说补轮拿不到话术，不会重跑")
print("\n=== 静态验收里有没有「必须真的排序」 ===")
cc = [x for x in S.CHECKS if x[0] == "c"]
print("  C 侧 CHECKS 只有", len(cc), "条:", [(x[1], x[3]) for x in cc])
import io
user_code = io.open(os.path.join(ROOT, "ai", "tmp", "user_bubble.c"), encoding="utf-8").read()
print("  把你贴的这份代码交给 check_code（题面=冒泡排序。）:",
      S.check_code("c", TOPIC, user_code) or "[] ← 一条都不报")
print("  交给 compile_check 真编译:", S.compile_check(user_code, ".c")[:2])
