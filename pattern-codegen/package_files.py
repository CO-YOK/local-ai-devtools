"""打包源固定为脚本所在项目。模型与本机配置不进入普通分发包。"""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
EXAMPLE = "ai/runtime_config.example.json"
WEIGHTS = {".safetensors", ".gguf", ".ckpt", ".pth", ".pt", ".onnx", ".bin"}
# 原地补丁和便携包共用。模型目录与配置模板只随新安装分发。
APP_FILES = [
    "file_store.py", "feature_registry.py", "generation_prompts.py", "model_provider.py", "topic_source.py", "site_plan.py",
    "server.py", "retrieval.py", "assembler.py", "mockup_layout.py", "box_render.py",
    "review_exercises.py", "ocr_screen.ps1", "ai浮窗.pyw",
    "offline_app.py", "offline_check.py", "offline_engine.py",
    "启动.bat", "启动浮窗.bat", "启动离线AI.bat", "启动后端.py",
    "README.txt", "VERSION.txt", "docs/接入规范.md", "docs/使用说明.md",
    "docs/操作教程.md", "docs/迁移部署文档.md", "docs/复习题速查.txt", "docs/联网增强与网页定制.md",
    "docs/网页生成与回填.md",
    "assist.py", "c_repair.py", "runtime_settings.py", "vue_assets.py",
    "site_template.py", "industry_templates.py", "vue3_template.py",
    "dot_position.py", "logo_assets.py", "online_enhance.py", "qa_memory.py", "site_customize.py",
]
INSTALL_FILES = [EXAMPLE, "ai/model/README.md"]


def bat_bytes(path):
    # cmd 按 ANSI(GBK) 解析 .bat: UTF-8 中文会让它吞掉换行、把注释当命令执行
    raw = Path(path).read_bytes()
    if raw[:3] == b"\xef\xbb\xbf":
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("gbk")
    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return text.encode("gbk")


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
