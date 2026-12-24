import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
AI_DIR = os.path.join(ROOT, "ai")
RUNTIME_CFG = os.path.join(AI_DIR, "runtime_config.json")
_DEFAULT_RUNTIME = {"python": os.path.join("ai", "py312", "python.exe"),
                    "model_dir": os.path.join("ai", "model"), "device": "cpu", "name": ""}


def read_runtime():
    """ai/runtime_config.json 决定用哪个模型目录、哪个 Python、CPU 还是 GPU; 没这个文件就是老的 0.5B+CPU"""
    d = dict(_DEFAULT_RUNTIME)
    try:
        with open(RUNTIME_CFG, encoding="utf-8-sig") as f:
            for k, v in json.load(f).items():
                if k in d and v:
                    d[k] = str(v).replace("/", os.sep)
    except Exception:
        pass
    return d


def backend_python():
    """优先使用配置指定的解释器，路径相对于本模块。"""
    configured = os.path.join(ROOT, read_runtime()["python"])
    if os.path.isfile(configured):
        return configured
    return os.path.join(ROOT, _DEFAULT_RUNTIME["python"])
