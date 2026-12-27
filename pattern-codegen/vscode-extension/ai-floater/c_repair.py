"""源码调试入口。发布的 VSIX 直接内置项目根目录的实现。"""
from pathlib import Path
import runpy

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[2] / "c_repair.py"), run_name="__main__")
