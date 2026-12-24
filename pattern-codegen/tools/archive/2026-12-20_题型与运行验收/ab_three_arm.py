# -*- coding: utf-8 -*-
"""三臂对比（CPU 起一份独立模型，不动 server.py、不抢主会话后端的显存）：
A = F4 关 + 骨架压成一行      （今天早些时候的状态，输出是真冒泡、能编译）
B = F4 开 + 骨架压成一行      （当前代码，输出出现变长数组、编译不过）
C = F4 开 + 骨架保留换行      （提议的修法）
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\ab_three_arm.py"""
import io
import json
import re
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

Q = "冒泡排序。"
OUT = os.path.join(ROOT, "ai", "tmp", "ab_three_arm.json")
orig_block = S.refs_block


def make_block(relaxed, keep_lines):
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
            if relaxed:
                same = not ((q_dir and i_dir and q_dir != i_dir)
                            or (q_nums and i_nums and q_nums != i_nums))
            else:
                same = not (q_dir != i_dir or (q_nums and i_nums and q_nums != i_nums))
            if h.get("ref") and same:
                if keep_lines:
                    one += "\n  参考写法：\n" + "\n".join(
                        "    " + l for l in str(h["ref"]).splitlines())
                else:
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


ARMS = [("A_F4关_压成一行", dict(relaxed=False, keep_lines=False)),
        ("B_F4开_压成一行", dict(relaxed=True, keep_lines=False)),
        ("C_F4开_保留换行", dict(relaxed=True, keep_lines=True))]

S.DEVICE = "cpu"
t0 = time.time()
S.load_model()
print("模型就绪 on", S.AI["device"], "载入 %.0fs" % (time.time() - t0), flush=True)

rows = []
for name, kw in ARMS:
    S.refs_block = make_block(**kw)
    t1 = time.time()
    b = S.do_generate("c", Q)
    code = b.get("code") or ""
    rows.append({"arm": name, "secs": round(time.time() - t1, 1),
                 "compile": b["compile"]["state"], "run": b["run"]["state"],
                 "misses": b["misses"], "lines": len(code.splitlines()),
                 "has_bubble": bool(("j + 1" in code or "j+1" in code) and "t" in code),
                 "has_vla": bool(re.search(
                     r"\b(?:int|double|char|float)\s+\w+\s*\[\s*[a-z_]\w*\s*\]", code, re.I)),
                 "has_maxmin": bool("max" in code.lower() and "min" in code.lower()),
                 "code": code})
    print("=== %s  %.0fs" % (name, time.time() - t1))
    print("   编译:", b["compile"]["state"], "| 运行:", b["run"]["state"],
          "| 真冒泡:", rows[-1]["has_bubble"], "| 变长数组:", rows[-1]["has_vla"],
          "| 含max/min:", rows[-1]["has_maxmin"])
    print("   漏项:", "、".join(b["misses"]) or "无", flush=True)
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))

S.refs_block = orig_block
print("总计 %.0fs，结果在 %s" % (time.time() - t0, OUT))
