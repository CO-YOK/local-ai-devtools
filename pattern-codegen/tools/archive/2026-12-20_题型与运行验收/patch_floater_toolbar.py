# -*- coding: utf-8 -*-
"""修「C 文件下浮窗还显示网页风格/预览结果」：把这两个控件收进一个可显隐的组，
按绑定文件的语言切。截屏识别保留（卷面截图识题对 C 题同样有用）。
文件是 CRLF：先归一 LF 做替换，写回还原。每处替换断言命中一次。"""
import io
import os

P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ai浮窗.pyw")
raw = io.open(P, "rb").read().decode("utf-8")
assert raw.count("\r\n") == raw.count("\n"), "行尾不统一，先别看"
text = raw.replace("\r\n", "\n")

EDITS = [
    ('    htmltools = tk.Frame(win, bg="#14161a")',
     '    htmltools = tk.Frame(win, bg="#14161a")\n'
     '    # 只对网页有意义的控件登记在这（(控件, pack 参数)），paint_topic 按当前文件语言切显隐\n'
     '    web_only = []'),

    ('        # 截图识题也可用于 C 题；网页风格按钮保留原行为。\n'
     '        if topic_fit["lang"] in ("html", "c", "css", "js"):\n'
     '\n'
     '            if htmltools.winfo_manager() != "pack":\n'
     '                htmltools.pack(fill="x", padx=10, pady=(0, 2), after=topic_box)\n'
     '        elif htmltools.winfo_manager() == "pack":\n'
     '            htmltools.pack_forget()',
     '        # 截屏识题对 C 卷也有用（卷面常常是文档/截图），整条工具栏留着；\n'
     '        # 但「网页风格」四选一和「预览结果」在 C 文件里点了没意义，藏掉。\n'
     '        if lang in ("html", "c", "css", "js"):\n'
     '            if htmltools.winfo_manager() != "pack":\n'
     '                htmltools.pack(fill="x", padx=10, pady=(0, 2), after=topic_box)\n'
     '        elif htmltools.winfo_manager() == "pack":\n'
     '            htmltools.pack_forget()\n'
     '        web = lang in ("html", "css", "js")\n'
     '        for w, kw in web_only:\n'
     '            if web and w.winfo_manager() != "pack":\n'
     '                w.pack(**kw)\n'
     '            elif not web and w.winfo_manager() == "pack":\n'
     '                w.pack_forget()'),

    ('    tk.Label(htmltools, text="网页风格:", bg="#14161a", fg="#9aa0a6",\n'
     '             font=("Microsoft YaHei", 9)).pack(side="left")\n'
     '    styleSeg = tk.Frame(htmltools, bg="#14161a")\n'
     '    styleSeg.pack(side="left", padx=(6, 10))',
     '    webgrp = tk.Frame(htmltools, bg="#14161a")\n'
     '    webgrp.pack(side="left")\n'
     '    tk.Label(webgrp, text="网页风格:", bg="#14161a", fg="#9aa0a6",\n'
     '             font=("Microsoft YaHei", 9)).pack(side="left")\n'
     '    styleSeg = tk.Frame(webgrp, bg="#14161a")\n'
     '    styleSeg.pack(side="left", padx=(6, 10))'),

    ('    btn_prev.pack(side="left", padx=(6, 0))',
     '    btn_prev.pack(side="left", padx=(6, 0))\n'
     '    web_only[:] = [(webgrp, {"side": "left"}), (btn_prev, {"side": "left", "padx": (6, 0)})]\n'
     '    paint_topic()'),
]

for i, (old, new) in enumerate(EDITS, 1):
    n = text.count(old)
    assert n == 1, "第%d处命中 %d 次（应为 1）:\n%s" % (i, n, old[:140])
    text = text.replace(old, new)

io.open(P, "wb").write(text.replace("\n", "\r\n").encode("utf-8"))
print("工具条按语言显隐的补丁完成，共 %d 处" % len(EDITS))
