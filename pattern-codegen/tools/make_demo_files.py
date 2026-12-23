# -*- coding: utf-8 -*-
"""从夹具重生成 demo_exam\\ 下的浮窗演示 .c（GBK+CRLF，题面注释在上、卷面代码在下）。
浮窗一回写就会把卷面换成答案，要重跑演示就用这个还原。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\make_demo_files.py"""
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FX = os.path.join(ROOT, "tests", "fixtures", "exam-forms")
OUT = os.path.join(ROOT, "demo_exam")


def read_any(path):
    raw = io.open(path, "rb").read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gbk")


if not os.path.isdir(OUT):
    os.makedirs(OUT)
for name in sorted(os.listdir(FX)):
    d = os.path.join(FX, name)
    tp = os.path.join(d, "topic.txt")
    if not os.path.isdir(d) or not os.path.isfile(tp):
        continue
    topic = read_any(tp)
    sp = os.path.join(d, "src.txt")
    src = read_any(sp) if os.path.isfile(sp) else ""
    head = "\n".join("// " + l if l.strip() else "//" for l in topic.rstrip("\n").split("\n"))
    body = src.rstrip("\n") if src else "int main(void)\n{\n    return 0;\n}\n"
    io.open(os.path.join(OUT, name + ".c"), "w", encoding="gbk", newline="\r\n").write(
        head + "\n" + body + "\n")
    print(name + ".c 已还原（卷面 %d 行）" % len(body.splitlines()))
