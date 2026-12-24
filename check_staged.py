"""从仓库根目录运行，检查即将提交的 Git 对象。不会修改暂存区。"""
from pathlib import Path
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", *args], cwd=Path(__file__).resolve().parent)


def main():
    blocked = []
    names = git("diff","--cached","--name-only","--diff-filter=ACMRT","-z").decode("utf-8")
    for name in filter(None, names.split("\0")):
        path = "/" + name.lower()
        size = int(git("cat-file","-s",":"+name))
        if (("/ai/model/" in path and not path.endswith("/ai/model/readme.md"))
                or "/ai/py312" in path or "/venv/" in path or "/.venv/" in path
                or "/node_modules/" in path or "/dist/" in path
                or path.endswith((".gguf",".safetensors",".ckpt",".pth",".pt",".onnx",".bin",
                                  ".vsix",".zip","/ai/runtime_config.json","浮窗_config.json","/.env"))
                or size > 10*1024*1024):
            blocked.append(name)
    for name in blocked:
        print("请取消暂存",name)
    print("暂存检查", "未通过" if blocked else "通过")
    return int(bool(blocked))


if __name__ == "__main__":
    sys.exit(main())
