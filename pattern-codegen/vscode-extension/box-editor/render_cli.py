# -*- coding: utf-8 -*-
"""扩展端调用：把一份盒模型规格渲染成网页文件。

规格由扩展从编辑器现场取来（可能还没存盘），所以不读 boxes.json；
文案只走「题面 > 内置中性默认」，**不读盒模型目录里的 内容.json**——那往往是上一题留下的素材，
会把无关文案带进导出页。要定制内容就在编辑器里给对应盒模型下 AI 指令。
"""
import argparse
import json
import os
import sys

ap = argparse.ArgumentParser()
ap.add_argument("--tool", required=True, help="pattern-codegen 目录")
ap.add_argument("--spec", required=True, help="盒模型规格 JSON 文件")
ap.add_argument("--stack", default="html", choices=["html", "vue"])
ap.add_argument("--topic", default="", help="题面")
ap.add_argument("--out", required=True, help="输出文件")
a = ap.parse_args()

sys.path.insert(0, os.path.abspath(a.tool))
import assembler  # noqa: E402
import box_render  # noqa: E402

with open(a.spec, encoding="utf-8-sig") as f:
    spec = json.load(f)

code, files = box_render.build(spec, a.topic, assembler._content(a.topic), stack=a.stack)
if not code:
    raise SystemExit("盒模型规格不成立")

out = os.path.abspath(a.out)
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    f.write(code)
print(json.dumps({"ok": True, "out": out, "bytes": len(code), "files": files}, ensure_ascii=False))
