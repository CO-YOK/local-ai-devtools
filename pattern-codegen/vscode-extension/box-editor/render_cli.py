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

if not os.path.isfile(os.path.join(a.tool,"site_plan.py")):
    raise SystemExit("盒模型后端版本不匹配，请将 boxEditor.toolDir 指向包含 site_plan.py 的新版 pattern-codegen 目录")
sys.path.insert(0, os.path.abspath(a.tool))
import assembler  # noqa: E402
import box_render  # noqa: E402

with open(a.spec, encoding="utf-8-sig") as f:
    spec = json.load(f)

from site_plan import prepare_reference, apply_methods
import retrieval
enabled = os.getenv("PCG_REFS","1") != "0" and spec.get("refs", True)
plan, hits = prepare_reference(a.topic, retrieval.search if enabled else None, spec)
from pathlib import Path
folder = Path(a.out).resolve().parent
names = [file.relative_to(folder).as_posix() for group in ("*","images/*","img/*","assets/*")
         for file in folder.glob(group) if file.is_file()]
code, files = box_render.build(spec, a.topic, assembler._content(a.topic), names=names, stack=a.stack)
if not spec.get("source"):
    code = apply_methods(code, hits, a.topic)
if not code:
    raise SystemExit("盒模型规格不成立")

out = os.path.abspath(a.out)
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8") as f:
    f.write(code)
print(json.dumps({"ok": True, "out": out, "bytes": len(code), "files": files, "refs": hits}, ensure_ascii=False))
