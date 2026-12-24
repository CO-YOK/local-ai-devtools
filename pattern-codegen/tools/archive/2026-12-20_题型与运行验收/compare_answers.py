# -*- coding: utf-8 -*-
"""把「我的参考答案」和「工具生成的答案」逐题对比，列出结构差异并标出可能原因。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\compare_answers.py <生成结果.json>"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF = os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收", "reference_run.json")

# 每题的「题面要求」探针：命中与否直接对应扣分点
PROBES = {
    "t1-fill": [
        ("空位全部填完", lambda c: not re.search(r"_{4,}", c)),
        ("骨架逐行保留（只填不重写）", lambda c: "high_cnt++" in c.replace(" ", "") or "++high_cnt" in c.replace(" ", "")),
        ("保留原提示语文案", lambda c: "请输入第%d位同学成绩" in c),
        ("末尾有填空说明", lambda c: "填空说明" in c),
    ],
    "t2-fix": [
        ("条件里的 = 改成 ==", lambda c: re.search(r"if\s*\(\s*row\s*==\s*3", c) is not None),
        ("第2行第4列改成 continue", lambda c: "continue" in c),
        ("原题注释未被改动", lambda c: "外循环控制行" in c and "内循环控制列" in c),
        ("末尾有改错说明", lambda c: "改错说明" in c),
    ],
    "t3-sort": [
        ("有相邻比较与交换", lambda c: re.search(r"\[\s*j\s*\+\s*1\s*\]", c) is not None),
        ("内层上界随趟数缩小", lambda c: re.search(r"j\s*<\s*\w+\s*-\s*1\s*-\s*i", c) is not None),
        ("没有变长数组", lambda c: re.search(r"(?m)^\s*(int|double|char|float)\s+\w+\s*\[\s*[a-z_]\w*\s*\]", c) is None),
        ("有输入个数校验", lambda c: re.search(r"if\s*\(\s*n\s*<=\s*0|n\s*>\s*\w+", c) is not None),
    ],
    "t4-app": [
        ("定义了自定义函数", lambda c: re.search(r"(?m)^\s*(?:double|int|float)\s+\w+\s*\([^)]*\)\s*\{", c) is not None),
        ("用了 ceil 且引了 math.h", lambda c: "ceil" in c and "math.h" in c),
        ("分段 8 元/5 元都对", lambda c: re.search(r"8", c) is not None and re.search(r"5", c) is not None),
        ("会员折扣 0.85 只乘一次", lambda c: len(re.findall(r"0\s*\.\s*85", c)) == 1),
        ("输出保留两位小数", lambda c: "%.2f" in c),
    ],
    "t5-struct": [
        ("结构体五个字段齐全", lambda c: all(k in c for k in ("id", "name", "price", "stock")) and "cat" in c),
        ("按价格排序", lambda c: re.search(r"price\s*>\s*\w+\s*\[\s*\w+\s*\+\s*1", c) is not None
         or re.search(r"price\s*<", c) is not None),
        ("删除时后移元素", lambda c: re.search(r"\w+\s*\[\s*i\s*\]\s*=\s*\w+\s*\[\s*i\s*\+\s*1", c) is not None
         or re.search(r"count\s*--|count--|-1;", c) is not None),
        ("随机下标在当前范围内", lambda c: re.search(r"rand\s*\(\s*\)\s*%\s*\w+", c) is not None),
        ("改价按编号查找", lambda c: re.search(r"id\s*==", c) is not None),
        ("只输出书名和价格", lambda c: re.search(r"%s\s+%.2f|%.2f.*%s", c) is not None),
    ],
}


def read(p):
    return json.load(io.open(p, encoding="utf-8"))


def main():
    gen = {g["id"]: g for g in read(sys.argv[1])}
    refs = {r["id"]: r for r in read(REF)}
    report = []
    for cid in ("t1-fill", "t2-fix", "t3-sort", "t4-app", "t5-struct"):
        g, r = gen.get(cid), refs.get(cid)
        if not g or not r:
            continue
        gc, rc = g.get("code") or "", r["code"]
        print("=" * 78)
        print("%s　| 判定题型 %s | 我的参考答案：编译 %s 运行 %s"
              % (cid, g.get("form"), r["compile"], r["run"]))
        print("   生成答案：编译 %s 运行 %s | 期望输出比对 %s | 锚点 %s | 用时 %.0fs"
              % (g.get("compile"), (g.get("run") or {}).get("state"),
                 (g.get("run") or {}).get("match"), (g.get("run") or {}).get("key") or "无",
                 g.get("secs", 0)))
        print("   漏项:", "、".join(g.get("misses") or []) or "无")
        print("   我的 stdout:", " ⏎ ".join(x for x in r["stdout"].splitlines() if x.strip())[:150])
        print("   生成 stdout:", " ⏎ ".join(x for x in (g.get("run") or {}).get("stdout", "").splitlines()
                                       if x.strip())[:150])
        rows = []
        for name, fn in PROBES[cid]:
            try:
                ok_g, ok_r = bool(fn(gc)), bool(fn(rc))
            except Exception:
                ok_g = ok_r = False
            mark = "✓ 一致" if ok_g == ok_r else ("⚠ 生成缺" if not ok_g else "· 生成多")
            print("   [%-22s] 参考:%-5s 生成:%-5s %s" % (name, ok_r, ok_g, mark))
            rows.append({"probe": name, "ref": ok_r, "gen": ok_g, "verdict": mark})
        report.append({"id": cid, "form": g.get("form"), "compile": g.get("compile"),
                       "run": (g.get("run") or {}).get("state"),
                       "match": (g.get("run") or {}).get("match"),
                       "misses": g.get("misses"), "probes": rows,
                       "gen_code": gc, "ref_code": rc})
    out = os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收", "compare_ref_vs_gen.json")
    io.open(out, "w", encoding="utf-8").write(json.dumps(report, ensure_ascii=False, indent=1))
    print("\n对比结果已写", out)


if __name__ == "__main__":
    main()
