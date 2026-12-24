# -*- coding: utf-8 -*-
"""把变体题的参考答案 answer.c 用工具自己的编译+运行链路跑一遍，拿到真实 stdout。
不写 key.txt（那是子代理的活），只产出 variants_answer_run.json 供核对与后续补样例。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\validate_variant_answers.py"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

FX = os.path.join(ROOT, "tests", "fixtures", "exam-variants")
INPUTS = {
    "t6-fill": "4\n2 3 8 7\n",
    "t7-fill": "3\n1.5 9.25 4\n",
    "t8-fix": "5\n",
    "t9-fix": "60 70 80 90 100\n",
    "t10-plain": "",
    "t11-plain": "12 18\n",
}

def _is_utf8(path):
    raw = io.open(path, "rb").read()
    try:
        raw.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


rows = []
for name in sorted(os.listdir(FX)):
    p = os.path.join(FX, name, "answer.c")
    if not os.path.isdir(os.path.join(FX, name)) or not os.path.isfile(p):
        continue
    code = io.open(p, encoding="utf-8").read() if _is_utf8(p) else io.open(p, encoding="gbk").read()
    stdin_text = INPUTS.get(name, "")
    st, errs, diag, rstate, out = S.build_c(code, ".c", stdin=stdin_text)
    rows.append({"id": name, "compile": st, "errors": errs[:3], "diag": diag,
                 "run": rstate, "stdin": stdin_text, "stdout": out})
    print("%-10s 编译=%-6s 运行=%-8s" % (name, st, rstate), "| 告警:", diag or "无")
    for l in [x for x in out.splitlines() if x.strip()][:4]:
        print("            ", l[:90])
    if errs:
        print("            错误:", errs[0][:110])

io.open(os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收", "variants_answer_run.json"),
        "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
print("共", len(rows), "题，结果已落 variants_answer_run.json")
