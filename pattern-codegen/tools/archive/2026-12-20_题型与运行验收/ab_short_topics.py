# -*- coding: utf-8 -*-
"""F4 的第二轮取证：多找几道「题面没写个数/方向」的短题，A/B 两个规则各跑一遍，
看注入骨架到底是帮忙还是添乱；同时记录有没有触发补轮。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\ab_short_topics.py"""
import io
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

OUT = os.path.join(ROOT, "ai", "tmp", "ab_short_topics.json")
QS = [
    "用选择法对一批整数从小到大排序。",
    "折半查找。",
    "统计一行字符里元音字母的个数。",
]
orig_block = S.refs_block


def make_block(relaxed):
    def _blk(refs, mode, topic=""):
        refs = refs or []
        if mode == "qa":
            return orig_block(refs, mode, topic)
        q_nums, q_dir = S._shape(topic)
        lines, given = [], False
        for h in refs:
            if mode == "c" and S.extra_features(topic, " ".join(
                    [str(h.get("topic") or ""), str(h.get("ref") or ""),
                     " ".join(h.get("points") or [])])):
                continue
            one = "- 相近题【%s】%s" % (h.get("id"), str(h.get("topic"))[:70])
            i_nums, i_dir = S._shape(h.get("topic"))
            same = (not ((q_dir and i_dir and q_dir != i_dir)
                         or (q_nums and i_nums and q_nums != i_nums))) if relaxed else \
                   (not (q_dir != i_dir or (q_nums and i_nums and q_nums != i_nums)))
            if h.get("ref") and same:
                one += "\n  参考写法：" + " ".join(str(h["ref"]).splitlines())
                given = True
            elif h.get("ref"):
                one += "\n  （这道示例的数字/排序方向跟本题不一样，只看下面的要点）"
            for p in h.get("points") or []:
                one += "\n  这类题容易错：%s" % p
            lines.append(one)
        warn = ("\n（示例里的变量名、数组长度、数字、类名和 id 都按本题题面重写，"
                "不要照抄示例的标识符——抄了名字没抄声明会编译不过或整页空白）" if given else "")
        return "", (("\n\n相近题型参考（只学写法和避开这些坑，数据与要求一律按本题题面来）：\n"
                     + "\n".join(lines) + warn) if lines else "")
    return _blk


def vla(code):
    return bool(re.search(r"\b(?:int|double|char|float)\s+\w+\s*\[\s*(?-i:[a-z_]\w*)\s*\]", code))


S.DEVICE = "cpu"
S.load_model()
print("模型就绪 on", S.AI["device"], flush=True)

rows = []
for q in QS:
    for arm, relaxed in (("F4关", False), ("F4开", True)):
        S.refs_block = make_block(relaxed)
        blk = S.refs_block(S.collect_refs("c", q), "c", q)[1]
        t0 = time.time()
        b = S.do_generate("c", q)
        code = b.get("code") or ""
        rows.append({"q": q, "arm": arm, "gave_ref": "参考写法" in blk,
                     "compile": b["compile"]["state"], "run": b["run"]["state"],
                     "retry_took": (b.get("retry") or {}).get("took"),
                     "misses": b["misses"], "vla": vla(code), "lines": len(code.splitlines()),
                     "secs": round(time.time() - t0, 1), "code": code})
        r = rows[-1]
        print("%-24s %s 给骨架=%-5s 编译%-6s 运行%-6s 变长数组=%-5s 补轮%-4s %.0fs"
              % (q[:22], arm, r["gave_ref"], r["compile"], r["run"], r["vla"],
                 r["retry_took"], r["secs"]), flush=True)
        io.open(OUT, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
S.refs_block = orig_block
print("结果在", OUT)
