import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
AI_DIR = os.path.join(ROOT, "ai")
RUNTIME_CFG = os.path.join(AI_DIR, "runtime_config.json")
_DEFAULT_RUNTIME = {"python": os.path.join("ai", "py312", "python.exe"),
                    "model_dir": os.path.join("ai", "model"), "device": "cpu", "name": ""}


def ensure_config():
    """首次使用从公共模板创建本机配置，保留已有设备选择。"""
    example = os.path.join(AI_DIR, "runtime_config.example.json")
    if not os.path.exists(RUNTIME_CFG) and os.path.isfile(example):
        try:
            with open(example, encoding="utf-8") as src:
                data = json.load(src)
            with open(RUNTIME_CFG, "x", encoding="utf-8") as dst:
                json.dump(data, dst, ensure_ascii=False, indent=2)
        except FileExistsError:
            pass
        except PermissionError:
            return example
    return RUNTIME_CFG


def read_runtime():
    """ai/runtime_config.json 决定用哪个模型目录、哪个 Python、CPU 还是 GPU; 没这个文件就是老的 0.5B+CPU"""
    d = dict(_DEFAULT_RUNTIME)
    try:
        with open(ensure_config(), encoding="utf-8-sig") as f:
            for k, v in json.load(f).items():
                if k in d and v:
                    d[k] = str(v).replace("/", os.sep)
    except Exception:
        pass
    return d


def rebase_local_venv():
    """仅迁移随项目复制的 Windows 环境，绝不修改外部解释器。"""
    from pathlib import Path
    from tempfile import NamedTemporaryFile
    base = Path(AI_DIR, "py312")
    env = Path(AI_DIR, "py312-cuda")
    cfg = env / "pyvenv.cfg"
    if not (base / "python312.dll").is_file() or not (base / "python.exe").is_file() or not cfg.is_file():
        return
    if cfg.resolve().parent.parent != Path(AI_DIR).resolve():
        return
    raw = cfg.read_text(encoding="utf-8")
    keys = {"home": str(base), "executable": str(base/"python.exe"),
            "command": str(base/"python.exe")+" -m venv "+("--system-site-packages " if "include-system-site-packages = true" in raw else "")+str(env)}
    lines = [k+" = "+keys[k] if (k:=row.partition("=")[0].strip()) in keys else row for row in raw.splitlines()]
    updated = "\n".join(lines)+"\n"
    if updated != raw:
        with NamedTemporaryFile(dir=env,delete=False,mode="w",encoding="utf-8") as tmp:
            tmp.write(updated)
        os.replace(tmp.name,cfg)


def backend_python():
    """优先使用配置指定的解释器，路径相对于本模块。"""
    configured = os.path.join(ROOT, read_runtime()["python"])
    if os.path.normcase(os.path.abspath(configured)) == os.path.normcase(os.path.join(AI_DIR,"py312-cuda","Scripts","python.exe")):
        rebase_local_venv()
    if os.path.isfile(configured):
        return configured
    return os.path.join(ROOT, _DEFAULT_RUNTIME["python"])
