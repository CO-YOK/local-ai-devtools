# -*- coding: utf-8 -*-
"""把复习题.doc 的 5 道大题切成 题型夹具：每个目录一份 topic.txt（题面）+ src.txt（卷面给的代码）。
Word 按段落导出的文本里带裸 CR，先归一成 LF 再切。
.doc 是 OLE 二进制，得先用 Word COM 按段落导成文本（本机 Word 的 SaveAs2 会挂，只读不存）：
  打开文档 → 逐段取 Range.Text → 写成 UTF-8 文本；再把这份文本的路径传进来。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\extract_exam_forms.py [导出的文本.txt]
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DST = os.path.join(ROOT, "tests", "fixtures", "exam-forms")
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(DST, "_raw_dump.txt")

SECTIONS = [
    ("t1-fill", "一、填空题"),
    ("t2-fix", "二、改错题"),
    ("t3-sort", "三、算法题"),
    ("t4-app", "四、应用题"),
    ("t5-struct", "五、综合题"),
]

raw = io.open(SRC, encoding="utf-8").read().replace("\r\n", "\n").replace("\r", "\n")
lines = [l.rstrip() for l in raw.split("\n")]
idx = [i for i, l in enumerate(lines) if l.strip() in [s[1] for s in SECTIONS]]
assert len(idx) == 5, "只找到 %d 个题型标题" % len(idx)
idx.append(len(lines))

for k, (name, mark) in enumerate(SECTIONS):
    block = [l for l in lines[idx[k]:idx[k + 1]] if l.strip()]
    starts = [i for i, l in enumerate(block) if l.strip().startswith("#include")]
    ends = [i for i, l in enumerate(block) if l.strip().startswith("}")]
    if starts:
        code = block[starts[0]:ends[-1] + 1]
        topic = block[:starts[0]]
    else:
        code = []
        topic = block[1:] if block and block[0].startswith(mark) else block
    # 只滤掉「部分代码如下」这类纯过渡句；「已知以下矩阵：」是题干的一部分，删了会让
    # 相近题的知识点门控把同题条目当异类丢掉（实测 t2 因此注入了 c10-3）
    topic = [l for l in topic if not l.strip().startswith("部分代码")]
    d = os.path.join(DST, name)
    if not os.path.isdir(d):
        os.makedirs(d)
    io.open(os.path.join(d, "topic.txt"), "w", encoding="utf-8", newline="\n").write(
        "\n".join(topic) + "\n")
    if code:
        io.open(os.path.join(d, "src.txt"), "w", encoding="utf-8", newline="\n").write(
            "\n".join(code) + "\n")
    print(name, "| 题面 %d 行" % len(topic), "| 卷面代码 %d 行" % len(code))
