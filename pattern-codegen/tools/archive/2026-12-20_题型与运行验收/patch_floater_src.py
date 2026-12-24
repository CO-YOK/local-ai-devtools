# -*- coding: utf-8 -*-
"""ai浮窗.pyw 补丁：把注释块下面的正文当卷面骨架送给后端，并把题型/运行结果显示在状态行。
文件是 CRLF，先归一成 LF 做替换，写回时再还原。每处替换都断言命中次数。"""
import io
import os

P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ai浮窗.pyw")
raw = io.open(P, "rb").read().decode("utf-8")
assert raw.count(b"\r\n".decode()) == raw.count("\n"), "行尾不统一，先别看"
text = raw.replace("\r\n", "\n")

EDITS = [
    # 1) 两个新全局：这次判成的题型、这次的运行结果
    ('LAST_MODEL = ""          # 后端这次用的是哪条路（模型 / 拼装器 / 效果图版式）',
     'LAST_MODEL = ""          # 后端这次用的是哪条路（模型 / 拼装器 / 效果图版式）\n'
     'LAST_FORM = ""           # 后端判成的题型：plain / fill / fix\n'
     'LAST_RUN = {}            # 后端这次的运行验收结果'),

    # 2) 取卷面骨架的助手，紧跟在 extract_topic 后面
    ('def format_refs(refs):',
     'def watched_body(path):\n'
     '    """注释块下面的正文：填空/改错卷面的原始代码就搁在这儿，后端要拿它对齐骨架。\n'
     '    常规题后端自己会忽略这段，所以 .c 一律送也无害。"""\n'
     '    if not path or not os.path.isfile(path):\n'
     '        return ""\n'
     '    ext = os.path.splitext(path)[1].lower()\n'
     '    if ext not in (".c", ".cpp", ".cc", ".h"):\n'
     '        return ""\n'
     '    body_text = read_source(path)\n'
     '    topic, note, lang, head_end, raw_head = parse_topic(body_text, ext)\n'
     '    if not head_end:\n'
     '        return ""\n'
     '    return "\\n".join(body_text.splitlines()[head_end:]).strip()\n\n\n'
     'def format_refs(refs):'),

    # 3) call_generate 多收一个 src
    ('def call_generate(topic, mode, style=None, on_piece=None, files=None, names=None, base_dir=None,\n'
     '                  mockup=None):',
     'def call_generate(topic, mode, style=None, on_piece=None, files=None, names=None, base_dir=None,\n'
     '                  mockup=None, src=None):'),

    ('    if mockup:\n        body["mockup"] = mockup\n    data = json.dumps(body).encode("utf-8")',
     '    if mockup:\n        body["mockup"] = mockup\n'
     '    if src:\n        body["src"] = src\n    data = json.dumps(body).encode("utf-8")'),

    # 4) 两条出口都把题型/运行结果带回来
    ('    global LAST_MODEL\n    body = {"mode": mode, "text": topic}',
     '    global LAST_MODEL, LAST_FORM, LAST_RUN\n    body = {"mode": mode, "text": topic}'),
    ('    LAST_MODEL = str(d.get("model") or "")\n    return (d["code"]',
     '    LAST_MODEL = str(d.get("model") or "")\n'
     '    LAST_FORM = str(d.get("form") or "")\n'
     '    LAST_RUN = dict(d.get("run") or {})\n    return (d["code"]'),
    ('def _call_stream(data, on_piece):\n    global LAST_MODEL',
     'def _call_stream(data, on_piece):\n    global LAST_MODEL, LAST_FORM, LAST_RUN'),
    ('            LAST_MODEL = str(done.get("model") or "")',
     '            LAST_MODEL = str(done.get("model") or "")\n'
     '            LAST_FORM = str(done.get("form") or "")\n'
     '            LAST_RUN = dict(done.get("run") or {})'),

    # 5) 正式生成那条路：把骨架带上
    ('                    code, lat, cut, misses, adds, plan, retry, refs = call_generate(\n'
     '                        sent, mode, style, on_piece, sib, sib_names, base_dir, mockup)',
     '                    code, lat, cut, misses, adds, plan, retry, refs = call_generate(\n'
     '                        sent, mode, style, on_piece, sib, sib_names, base_dir, mockup,\n'
     '                        watched_body(watch) if mode == "c" else None)'),

    # 6) 状态行尾巴：题型 + 运行结果，让新验收看得见
    ('            rn = len(refs or [])\n            if rn:\n                tail += " · 引用 %d 条" % rn',
     '            rn = len(refs or [])\n            if rn:\n                tail += " · 引用 %d 条" % rn\n'
     '            if LAST_FORM in ("fill", "fix"):\n'
     '                tail += " · 题型:" + ("填空" if LAST_FORM == "fill" else "改错")\n'
     '            rs = LAST_RUN.get("state") or ""\n'
     '            if rs == "ok":\n'
     '                tail += " · 运行输出不符" if LAST_RUN.get("match") is False else " · 已运行通过"\n'
     '            elif rs == "timeout":\n'
     '                tail += " · 运行没跑完"\n'
     '            elif rs in ("crash", "fail"):\n'
     '                tail += " · 运行异常"'),

    # 7) 命令行自测那条路也带上骨架
    ('                code, lat, cut, misses, adds, plan, retry, refs = call_generate(\n'
     '                    topic, mode, "plain" if "--plain" in sys.argv else None,\n'
     '                    None, sibling_files(st) if mode not in ("c", "qa") else None,\n'
     '                    sibling_names(st) if mode not in ("c", "qa") else None)',
     '                code, lat, cut, misses, adds, plan, retry, refs = call_generate(\n'
     '                    topic, mode, "plain" if "--plain" in sys.argv else None,\n'
     '                    None, sibling_files(st) if mode not in ("c", "qa") else None,\n'
     '                    sibling_names(st) if mode not in ("c", "qa") else None,\n'
     '                    src=watched_body(st) if mode == "c" else None)'),
]

for i, (old, new) in enumerate(EDITS, 1):
    n = text.count(old)
    assert n == 1, "第%d处替换命中 %d 次（应为 1）:\n%s" % (i, n, old[:120])
    text = text.replace(old, new)

io.open(P, "wb").write(text.replace("\n", "\r\n").encode("utf-8"))
print("ai浮窗.pyw 补丁完成，共 %d 处" % len(EDITS))
