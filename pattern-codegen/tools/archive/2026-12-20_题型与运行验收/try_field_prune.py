# -*- coding: utf-8 -*-
"""验 post_c 新增的两条确定性修复：srand 播种 + 按题面裁输出字段。
拿 t5 的 A 臂真实生成代码当输入（不跑模型），改完直接编译+运行。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\try_field_prune.py"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

TOPIC = io.open(os.path.join(ROOT, "tests", "fixtures", "exam-forms",
                            "t5-struct", "topic.txt"), encoding="utf-8").read().strip()
AB = os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收", "ab_t5_bank.json")
raw = json.load(io.open(AB, encoding="utf-8"))["A_code"]

print("=== 原代码里的关键行 ===")
for ln in raw.splitlines():
    if "Book ID" in ln or "books[i].id" in ln or "rand()" in ln:
        print("   ", ln.strip())

fixed = S.post_c(raw, TOPIC)
print("\n=== post_c 之后 ===")
for ln in fixed.splitlines():
    if ("printf(" in ln and ("Name" in ln or "Book ID" in ln or "new price" in ln)
            or "srand" in ln or "time.h" in ln):
        print("   ", ln.strip())

# 只查「输出图书信息」那个函数体：scanf_s 的输入和交互提示语里的 id 是必须留的
pb = re.search(r"void\s+printBooks\s*\([^)]*\)\s*\{(.*?)\n\}", fixed, re.S)
pbseg = pb.group(1) if pb else ""

ok = []
ok.append(("补了 srand", "srand((unsigned)time(NULL));" in fixed))
ok.append(("补了 time.h", "#include <time.h>" in fixed))
ok.append(("printBooks 里不再打 id", ".id" not in pbseg))
ok.append(("printBooks 里不再打 stock", "stock" not in pbseg))
ok.append(("printBooks 里不再打 category", "category" not in pbseg))
ok.append(("书名和价格还在", ".name" in pbseg and ".price" in pbseg))
ok.append(("输入用的 scanf_s 没被动", fixed.count("&books[i].id") == raw.count("&books[i].id")))
ok.append(("单字段提示语没被裁坏", "Enter new price for book ID %d: " in fixed))
ok.append(("留了「后端改的」注释", fixed.count("/* 后端改的") >= 2))
ok.append(("没动 rand 的用法", "rand()" in fixed))

# 裁完必须还能编译能跑：喂 6 本书的输入
stdin = "".join("%d Book%d %.1f %d Cat%d\n" % (i, i, 10.0 * i, i, i) for i in range(1, 7))
state, errs, warns, rstate, rout = S.build_c(fixed, ".c", stdin)
ok.append(("编译 ok（%s）" % state, state in ("ok", "warning")))
ok.append(("运行 ok（%s）" % rstate, rstate == "ok"))
ok.append(("输出里没有 Book ID", "Book ID" not in (rout or "")))
ok.append(("输出里有价格数字", bool(rout) and any(("%d0.00" % i) in rout for i in range(1, 7))))

print("\n=== 运行输出（末 4 行） ===")
print("\n".join((rout or "").splitlines()[-4:]))
if errs or warns:
    print("编译器诊断:", (errs + warns)[:3])

# 裁不动的情况要如实报，不能静默放过：往五字段那条 printf 里塞一个非成员实参
mixed = raw.replace("books[i].stock, books[i].category);",
                    "books[i].stock, books[i].category, i);")
rep = S.check_output_fields(TOPIC, mixed)
ok.append(("裁不动时报出来", bool(rep) and "输出字段超出题目要求" in rep[0]))
ok.append(("报的是中文标签", bool(rep) and "图书编号" in rep[0]))
ok.append(("裁好的代码不再报", not S.check_output_fields(TOPIC, fixed)))
ok.append(("srand 补上后不再报 rand", "rand() 没写 srand()" not in
           "、".join(S.check_c_semantics(TOPIC, fixed))))
# 题面没有「只展示」时一律不动
plain = "定义学生结构体，输入3个学生成绩并输出。"
ok.append(("没写「只展示」时不动代码", S.fix_output_fields(mixed, plain) == mixed))
ok.append(("没写「只展示」时不报", not S.check_output_fields(plain, mixed)))
ok.append(("没有 rand 时不补 srand", "srand" not in S.fix_rand_seed("int main(){return 0;}")))
ok.append(("已有 srand 时不重复补",
           S.fix_rand_seed("int main(){srand(1);rand();}").count("srand") == 1))

print("\n--- 断言 ---")
bad = 0
for name, v in ok:
    print(("PASS " if v else "FAIL ") + name)
    bad += 0 if v else 1
print("\n结论:", "全部通过" if not bad else "%d 条失败" % bad)
sys.exit(1 if bad else 0)
