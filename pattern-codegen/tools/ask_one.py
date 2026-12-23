# -*- coding: utf-8 -*-
"""单题走后端并把结果打印出来（改规则后的快速回归）。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\ask_one.py "冒泡排序。\""""
import json
import sys
import urllib.request

text = sys.argv[1] if len(sys.argv) > 1 else "冒泡排序。"
req = urllib.request.Request("http://127.0.0.1:9431/api/generate",
                             data=json.dumps({"mode": "c", "text": text}).encode("utf-8"),
                             headers={"Content-Type": "application/json"}, method="POST")
with urllib.request.urlopen(req, timeout=600) as r:
    d = json.loads(r.read().decode("utf-8"))
run = d.get("run") or {}
print("题型:", d.get("form"), "| 编译:", d.get("compile", {}).get("state"),
      "| 运行:", run.get("state"), "| 漏项:", "、".join(d.get("misses") or []) or "无")
print("引用:", [h.get("id") for h in d.get("refs") or []])
print("\n".join((d.get("code") or "").splitlines()))
