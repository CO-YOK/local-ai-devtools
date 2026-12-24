# -*- coding: utf-8 -*-
"""按 ai/runtime_config.json 选 Python 解释器来起 server.py（启动.bat 用这个，避免把路径写死在 .bat 里）"""
from runtime_settings import backend_python
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


args = [backend_python(), os.path.join(ROOT, "server.py")] + sys.argv[1:]
print("[启动后端] " + " ".join(args))
os.execv(args[0], args)
