# -*- coding: utf-8 -*-
"""按浮窗走的同一条 HTTP 链路，把夹具里的题一道道过一遍，留下可核对的证据。
跑法：python tools\\http_exam_test.py <夹具目录> <输出json>
夹具目录结构同 tests/fixtures/exam-forms：每题一个子目录，topic.txt（+ 可选 src.txt）。
"""
import io
import json
import os
import sys
import time
import urllib.request

SERVER = "http://127.0.0.1:9431"
LABEL = {"plain": "常规", "fill": "填空", "fix": "改错"}


def post(mode, text, src=None):
    body = {"mode": mode, "text": text}
    if src:
        body["src"] = src
    req = urllib.request.Request(SERVER + "/api/generate",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    root, out = sys.argv[1], sys.argv[2]
    rows = []
    for name in sorted(os.listdir(root)):
        d = os.path.join(root, name)
        if not os.path.isdir(d):
            continue
        tp = os.path.join(d, "topic.txt")
        if not os.path.isfile(tp):
            continue
        topic = io.open(tp, encoding="utf-8").read()
        sp = os.path.join(d, "src.txt")
        src = io.open(sp, encoding="utf-8").read() if os.path.isfile(sp) else ""
        t0 = time.time()
        try:
            b = post("c", topic, src)
        except Exception as e:
            rows.append({"id": name, "error": str(e)[:200]})
            print(name, "失败:", e)
            continue
        row = {"id": name, "form": b.get("form"), "notes": b.get("notes"),
               "compile": (b.get("compile") or {}).get("state"),
               "run": b.get("run") or {}, "misses": b.get("misses") or [],
               "adds": b.get("adds") or {}, "secs": round(time.time() - t0, 1),
               "code": b.get("code") or "", "refs": [h.get("id") for h in (b.get("refs") or [])],
               "retry": (b.get("retry") or {}).get("took")}
        rows.append(row)
        print("%-10s %-6s 编译%-6s 运行%-8s 一致=%-5s %.1fs 漏项=%s"
              % (name, LABEL.get(row["form"], row["form"]), row["compile"], row["run"].get("state"),
                 row["run"].get("match"), row["secs"], "、".join(row["misses"]) or "无"))
        io.open(out, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
    print("已写", out)


if __name__ == "__main__":
    main()
