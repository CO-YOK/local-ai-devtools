# -*- coding: utf-8 -*-
"""按 ai/runtime_config.json 选 Python 解释器来起 server.py（启动.bat 用这个，避免把路径写死在 .bat 里）"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def backend_python():
    exe = os.path.join(ROOT, "ai", "py312", "python.exe")
    try:
        with open(os.path.join(ROOT, "ai", "runtime_config.json"), encoding="utf-8") as f:
            p = str(json.load(f).get("python", "")).replace("/", os.sep)
        if p:
            full = p if os.path.isabs(p) else os.path.join(ROOT, p)
            if os.path.isfile(full):
                return full
    except Exception:
        pass
    return exe


args = [backend_python(), os.path.join(ROOT, "server.py")] + sys.argv[1:]
print("[启动后端] " + " ".join(args))
os.execv(args[0], args)
