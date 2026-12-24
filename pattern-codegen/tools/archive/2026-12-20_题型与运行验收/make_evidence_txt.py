# -*- coding: utf-8 -*-
"""把 http_exam_test.py 产出的 JSON 转成控制台风格的证据文本（给 render_console_png.ps1 用）。
跑法：python tools\\make_evidence_txt.py <结果.json> <输出.txt> <标题行>"""
import io
import json
import sys

LABEL = {"plain": "常规", "fill": "填空", "fix": "改错"}
MATCH = {True: "一致", False: "不一致", None: "未比对"}
RUN = {"ok": "跑通", "timeout": "超时没跑完", "crash": "跑崩", "fail": "非零退出", "skip": "未运行"}


def main():
    src, dst, title = sys.argv[1], sys.argv[2], sys.argv[3]
    rows = json.load(io.open(src, encoding="utf-8"))
    out = [title, ""]
    for r in rows:
        run = r.get("run") or {}
        out.append("=== %s　→ 判成「%s」 ===" % (r.get("id"), LABEL.get(r.get("form"), r.get("form"))))
        out.append("  编译: %s　运行: %s　期望输出: %s　用时: %ss"
                   % (r.get("compile"), RUN.get(run.get("state"), run.get("state")),
                      MATCH.get(run.get("match"), "?"), r.get("secs")))
        if run.get("key"):
            out.append("  验收锚点: %s" % run["key"])
        if run.get("expected"):
            out.append("  期望: %s" % run["expected"].replace("\n", " ⏎ ")[:120])
        if run.get("missing"):
            out.append("  对不上: %s" % " / ".join(run["missing"])[:120])
        if run.get("stdout"):
            out.append("  实跑: %s" % run["stdout"].replace("\r\n", "\n").replace("\n", " ⏎ ")[:150])
        out.append("  末尾说明: %s" % (r.get("notes") or "无（常规题不要求）"))
        out.append("  漏项: %s" % ("、".join(r.get("misses") or []) or "无"))
        tail = [l for l in (r.get("code") or "").splitlines() if l.strip()][-6:]
        if tail:
            out.append("  代码尾部:")
            out.extend(["      " + l[:110] for l in tail])
        out.append("")
    io.open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("写了", dst, len(out), "行")


if __name__ == "__main__":
    main()
