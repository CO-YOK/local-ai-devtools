# -*- coding: utf-8 -*-
"""给 5 条复习题题库条目补上样例输入/期望输出（bank 里这两个字段一直空着）。
期望输出的语义见 server.out_match：抹掉所有空白后逐行断言，! 开头是反向断言。"""
import io
import json
import os

P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bank", "bank.jsonl")

KEYS = {
    "review-score-fill": {
        "input": "3\n90\n70\n85\n",
        "expected": "总分为：245.00\n80分以上人数：2",
    },
    "review-matrix-fix": {
        # 无输入；第3行元素一旦打印出来就命中反向断言
        "input": "",
        "expected": "1 3 5 7 9\n2 5 8 14\n! 3 6 9 12 15\n4 9 14 19 24",
    },
    "review-bubble-sort": {
        "input": "5\n3 1 4 1 5\n",
        "expected": "1 1 3 4 5",
    },
    "review-fruit-price": {
        "input": "3.2\n1\n",
        "expected": "22.10",
    },
    # review-book-struct 故意不补：六本书之后还要读菜单选项，
    # 选项文案由模型自己定，造出来的样例只会造成假死循环报警。
}

rows, hit = [], set()
for line in io.open(P, encoding="utf-8"):
    if not line.strip():
        rows.append(line.rstrip("\n"))
        continue
    o = json.loads(line)
    if o.get("id") in KEYS:
        o.update(KEYS[o["id"]])
        hit.add(o["id"])
    rows.append(json.dumps(o, ensure_ascii=False))

missing = set(KEYS) - hit
assert not missing, "题库里找不到这些条目: %s" % missing
assert len(rows) == 47, "行数变了: %d" % len(rows)
with io.open(P, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(rows) + "\n")
print("已写入", len(hit), "条样例")
