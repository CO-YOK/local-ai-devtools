"""打包源固定为脚本所在项目。模型与本机配置不进入普通分发包。"""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
EXAMPLE = "ai/runtime_config.example.json"
WEIGHTS = {".safetensors", ".gguf", ".ckpt", ".pth", ".pt", ".onnx", ".bin"}
CODE = ["assist.py", "c_repair.py", "runtime_settings.py", "vue_assets.py",
        "site_template.py", "industry_templates.py", "vue3_template.py",
        "dot_position.py", "logo_assets.py", "online_enhance.py", "qa_memory.py", "site_customize.py",
        EXAMPLE, "ai/model/README.md"]


def extensions():
    paths = []
    for name in ("ai-floater", "box-editor"):
        folder = ROOT / "vscode-extension" / name
        meta = json.loads((folder / "package.json").read_text("utf-8"))
        subprocess.run([sys.executable, str(folder / "build_vsix.py")], check=True, cwd=folder)
        package = folder / (meta["name"] + "-" + meta["version"] + ".vsix")
        if not package.is_file():
            raise FileNotFoundError(package)
        paths.append(package.relative_to(ROOT).as_posix())
    return paths


def output(kind):
    DIST.mkdir(exist_ok=True)
    version = (ROOT / "VERSION.txt").read_text("utf-8").splitlines()[0].strip()
    return str(DIST / ("pattern-codegen-" + kind + "-" + version + ".zip"))
