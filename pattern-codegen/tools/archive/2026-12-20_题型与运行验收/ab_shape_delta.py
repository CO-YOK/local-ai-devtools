# -*- coding: utf-8 -*-
"""A/B 第一步（不加载模型）：算出 F4 到底改变了哪几道题的提示词。
F4 = _shape 一致性判定里「题面没写数字/方向」算未指明而不是算冲突。
只有提示词真发生变化的题，才值得跑模型对比。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\ab_shape_delta.py"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402


def refs_block_off(refs, mode, topic=""):
    """F4 之前的判定：空的方向集也参与比较，题面没写就算跟示例不一致"""
    refs = refs or []
    q_nums, q_dir = S._shape(topic)
    lines, given = [], False
    for h in refs:
        if mode == "c" and S.extra_features(topic, " ".join(
                [str(h.get("topic") or ""), str(h.get("ref") or ""),
                 " ".join(h.get("points") or [])])):
            continue
        one = "- 相近题【%s】%s" % (h.get("id"), str(h.get("topic"))[:70])
        i_nums, i_dir = S._shape(h.get("topic"))
        same = not (q_dir != i_dir or (q_nums and i_nums and q_nums != i_nums))
        if h.get("ref") and same:
            one += "\n  参考写法：" + " ".join(str(h["ref"]).splitlines())[:220]
            given = True
        elif h.get("ref"):
            one += "\n  （这道示例的数字/排序方向跟本题不一样，只看下面的要点）"
        lines.append(one)
    return "\n".join(lines), given


def read_any(p):
    raw = io.open(p, "rb").read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gbk")


CASES = []
for sub, ids in (("exam-forms", None), ("exam-variants", None)):
    base = os.path.join(ROOT, "tests", "fixtures", sub)
    for name in sorted(os.listdir(base)):
        d = os.path.join(base, name)
        tp = os.path.join(d, "topic.txt")
        if not os.path.isdir(d) or not os.path.isfile(tp):
            continue
        sp = os.path.join(d, "src.txt")
        CASES.append((sub + "/" + name,
                      S.with_src(read_any(tp), read_any(sp) if os.path.isfile(sp) else "")))

print("%-26s %-14s %-8s %s" % ("题目", "题面形状", "骨架差异", "说明"))
print("-" * 92)
diff = []
for name, text in CASES:
    nums, dirs = S._shape(text)
    shape = ("数:" + ",".join(sorted(nums)) if nums else "数:无") + " " + \
            ("向:" + ",".join(sorted(dirs)) if dirs else "向:无")
    # refs_block 返回 (资料块, 相近题块) 两个字符串，「给没给骨架」要看块里有没有「参考写法」
    on = S.refs_block(S.collect_refs("c", text), "c", text)[1]
    off, off_g = refs_block_off(S.collect_refs("c", text), "c", text)
    on_g = "参考写法" in on
    if on_g == off_g:
        tag, note = "无差别", "两次跑 greedy 解码必然同一份输出" if not on_g else "都给骨架"
    else:
        tag = "F4 开→给骨架" if on_g else "F4 开→不给"
        ids = re.findall(r"相近题【([\w-]+)】", on)
        note = "注入条目 %s" % (ids or "无")
        diff.append(name)
    print("%-26s %-14s %-14s %s" % (name, shape, tag, note))

print("\n需要跑模型对比的题：%d / %d" % (len(diff), len(CASES)))
for d in diff:
    print("  ", d)
io.open(os.path.join(ROOT, "ai", "tmp", "ab_diff_list.txt"), "w", encoding="utf-8").write(
    "\n".join(diff) + "\n")
