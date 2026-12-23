# -*- coding: utf-8 -*-
"""t5 综合题的 A/B：验证「输出字段超范围 / rand 没 srand」是不是我们题库要点写错造成的。
A 臂＝现有 bank；B 臂＝改掉自相矛盾的那句要点 + 骨架注释补 srand。跑完自动还原 bank 原字节。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\ab_t5_bank.py"""
import io
import json
import os
import re
import shutil
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK = os.path.join(ROOT, "bank", "bank.jsonl")
BAK = BANK + ".ab_t5.bak"
TOPIC = io.open(os.path.join(ROOT, "tests", "fixtures", "exam-forms",
                            "t5-struct", "topic.txt"), encoding="utf-8").read().strip()
EID = "review-book-struct"

# B 臂只改两处措辞：point4 的「全部图书字段」与题面「只展示书名和图书价格」直接矛盾；
# ref 注释教了 rand()%count 却没提 srand，等于自己埋雷再自己报警。
OLD_POINT = "修改后输出全部图书字段；原题对修改目标的选择方式未作规定，程序应提示用户选择。"
NEW_POINT = ("修改后输出全部图书（本数全部，字段仍只有书名和价格）；删除会让原来的下标失效，"
             "修改前应重新取一个有效下标或按编号查找。")
OLD_REF = "随机下标可用rand()%count；"
NEW_REF = "随机下标可用rand()%count（用前先 srand((unsigned)time(NULL)) 并 #include <time.h>）；"


def metrics(code):
    body = re.search(r"void\s+printBooks\s*\([^)]*\)\s*\{(.*?)\n\}", code, re.S)
    seg = body.group(1) if body else code
    fields = [f for f in ("->id", "->name", "->price", "->stock", "->category") if f in seg]
    return {
        "打印字段数": len(fields),
        "打印字段": ",".join(x[2:] for x in fields) or "—",
        "有srand": "srand(" in code,
        "printBooks调用次数": len(re.findall(r"printBooks\s*\(", code)) - (1 if body else 0),
        "编译": "?", "运行": "?",
    }


def gen():
    req = urllib.request.Request("http://127.0.0.1:9431/api/generate",
                                data=json.dumps({"mode": "c", "text": TOPIC}).encode("utf-8"),
                                headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read().decode("utf-8"))
    code = d.get("code") or ""
    m = metrics(code)
    m["编译"] = (d.get("compile") or {}).get("state")
    m["运行"] = (d.get("run") or {}).get("state")
    m["漏项"] = "、".join(d.get("misses") or []) or "无"
    m["引用"] = ",".join(h.get("id") or "?" for h in d.get("refs") or []) or "—"
    return m, code


def rewrite(new_point, new_ref):
    out = []
    for line in io.open(BANK, encoding="utf-8"):
        d = json.loads(line)
        if d.get("id") == EID:
            d["points"] = [new_point if p == OLD_POINT else p for p in (d.get("points") or [])]
            d["ref"] = (d.get("ref") or "").replace(OLD_REF, new_ref)
            out.append(json.dumps(d, ensure_ascii=False) + "\n")
        else:
            out.append(line if line.endswith("\n") else line + "\n")
    io.open(BANK, "w", encoding="utf-8", newline="\n").write("".join(out))


shutil.copyfile(BANK, BAK)
try:
    a, acode = gen()
    print("A 臂（现有题库）")
    for k, v in a.items():
        print("   %-16s %s" % (k, v))

    only_point4 = len(sys.argv) > 1 and sys.argv[1] == "point4only"
    txt = io.open(BANK, encoding="utf-8").read()
    assert OLD_POINT in txt and (only_point4 or OLD_REF in txt), "B 臂要改的原文没找到，bank 已被改过？"
    # 隔离验证：只改矛盾要点、骨架注释原样，看 2→3 次输出到底是谁带来的
    rewrite(NEW_POINT, OLD_REF if only_point4 else NEW_REF)
    b, bcode = gen()
    print("\nB 臂（改掉矛盾要点 + 骨架补 srand）")
    for k, v in b.items():
        print("   %-16s %s" % (k, v))

    print("\n=== 差异 ===")
    for k in ("打印字段数", "打印字段", "有srand", "printBooks调用次数", "编译", "运行"):
        flag = "  <== 变了" if a.get(k) != b.get(k) else ""
        print("   %-16s A=%-22s B=%-22s%s" % (k, a.get(k), b.get(k), flag))
    io.open(os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收",
                         "ab_t5_bank%s.json" % ("_point4only" if len(sys.argv) > 1 and sys.argv[1] == "point4only" else "")), "w", encoding="utf-8").write(
        json.dumps({"A": a, "B": b, "A_code": acode, "B_code": bcode},
                   ensure_ascii=False, indent=1))
finally:
    shutil.move(BAK, BANK)
    print("\nbank 已还原:", "OK" if io.open(BANK, encoding="utf-8").read().count(OLD_POINT) == 1 else "FAIL")
