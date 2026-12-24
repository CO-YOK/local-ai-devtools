# -*- coding: utf-8 -*-
"""规则污染排查：
A) 触发词比内容宽（「排序」喂「求最值」那类误伤）——拿全部题库条目当题面跑 topic_hints，看命中的提示跟题面词对不对得上
B) 有写法提示却没有对应验收（写了要求没人查）
C) 相近题注入污染（题面没提的东西，被注入的示例题面带进来）
D) 依赖大小写的正则在 re.I 下会不会误伤（VLA 那条踩过）
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\audit_rules.py"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

bank = S.retrieval.load_bank()
cs = [e for e in bank if e.get("kind") == "c"]
print("题库 C 类条目", len(cs), "条\n")

# ---- A: 提示与题面词是否对得上 ----
print("=== A. 写法提示的触发词 vs 题面用词 ===")
for k, pat, hint in S.HINTS:
    if k != "c":
        continue
    hit_ids = [e["id"] for e in cs if re.search(pat, e.get("topic") or "")]
    key = re.findall(r"[\u4e00-\u9fffA-Za-z_]{2,}", pat)
    hk = re.findall(r"[\u4e00-\u9fff]{2,}", hint)
    print("  触发 %-42s → 命中 %2d 条 | 提示讲: %s" % (pat[:42], len(hit_ids), (hk[:3] or ["-"])))
    if len(hit_ids) > 12:
        print("     ⚠ 命中面过宽，容易把不相干的题带偏（就是「排序→求最值」那类）")

# ---- B: 有提示没验收 ----
print("\n=== B. 有写法提示但没有对应静态验收的 C 触发词 ===")
chk_pats = [p for k, p, _n, _l in S.CHECKS if k == "c"]
for k, pat, hint in S.HINTS:
    if k != "c":
        continue
    covered = any(re.search(t, pat) or re.search(pat, t) for t in chk_pats)
    if not covered:
        print("  ⚠ 只写要求不查落实：", pat[:46], "|", hint.split("\n")[0][:52])

# ---- C: 相近题注入污染（查实际拼进提示词的文本，不是查检索结果）----
print("\n=== C. 相近题注入：拼进提示词的文字里，出现了题面没提的知识点 ===")
FEATS = dict(S.C_FEATURES)   # 复用产品词表，别在审计脚本里另写一份（两份口径不一致会出假警报）
bad = 0
for e in cs:
    q = e.get("topic") or ""
    if len(q) > 90:
        continue
    _, blk = S.refs_block(S.collect_refs("c", q), "c", q)
    extra = [n for n, pat in FEATS.items() if re.search(pat, blk) and not re.search(pat, q)]
    if extra:
        bad += 1
        print("  %-12s 题面没提 %s，注入块里却有" % (e["id"], "/".join(extra)))
        print("     ", [l.strip()[:88] for l in blk.splitlines()
                        if any(re.search(p, l) for _, p in FEATS.items())][:2])
print("  合计", bad, "条（修 refs_block 之前是拿题面文字比的 2 对，现在查的是模型真看到的文本）")
empty = [e["id"] for e in cs if len(e.get("topic") or "") <= 90
         and not S.refs_block(S.collect_refs("c", e.get("topic") or ""), "c", e.get("topic") or "")[1]]
print("  门控后拿不到任何相近题的条目：", len(empty), "条", empty[:12])

# ---- D: 大小写敏感的正则 ----
print("\n=== D. CHECKS/FORBID 里依赖大小写的模式（整表按 re.I 跑）===")
for name, rows, idx in (("CHECKS", S.CHECKS, 2), ("FORBID", S.FORBID, 2)):
    for row in rows:
        pat = row[idx] or ""
        if re.search(r"\[[a-z_]\]|\[A-Z\]|\([a-z]-[a-z]", pat):
            print("  ⚠", name, "模式含大小写字符类，re.I 下会放宽:", pat[:70])
