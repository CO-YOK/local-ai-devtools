from copy import deepcopy
import json
from file_store import write_json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
AI_DIR = os.path.join(ROOT, "ai")
DEFAULT_PORT = 9431
SERVER_URL = f"http://127.0.0.1:{DEFAULT_PORT}"
FLOATER_CFG = os.path.join(ROOT, "ai浮窗_config.json")
RUNTIME_CFG = os.path.join(AI_DIR, "runtime_config.json")
_DEFAULT_RUNTIME = {"provider": "transformers", "python": os.path.join("ai", "py312", "python.exe"),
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
                    d[k] = str(v).replace("/", os.sep) if k in ("python", "model_dir") else str(v)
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


FLOATER_DEFAULTS = {
    "watch_file": "",
    "alpha": 1.0,
    "hotkey_hint": "Alt+Q",
    "style": "css",
    "auto_replace": True,
    "dot_position": "",
    "online_enhance": False,
    "online_base_url": "https://api.deepseek.com",
    "online_model": "deepseek-chat",
    "online_budget_cny": 10.0,
    "pos": [120, 120],
    "size": [780, 720],
    "refs_on": True
}

def read_floater(path):
    cfg = deepcopy(FLOATER_DEFAULTS)
    try:
        with open(path, encoding="utf-8-sig") as stream:
            data = json.load(stream)
    except FileNotFoundError:
        return cfg
    if not isinstance(data, dict):
        raise ValueError("浮窗配置应为 JSON 对象")
    cfg.update(data)
    return cfg


DEV_PYTHON = {"cpu": os.path.join("ai", "py312", "python.exe"),
              "cuda": os.path.join("ai", "py312-cuda", "Scripts", "python.exe")}


def set_runtime_device(device, path=None):
    """把 ai/runtime_config.json 的 device/python 改成目标设备，返回 (写没写成, 说明)。
    GPU 环境不存在时直接不写——指到一个不存在的解释器上，后端就连不起来了。
    环境是否存在一律按配置文件所在的项目根判断（传了 path 就不会碰到真实那份）。"""
    if path is None:
        ensure_config()
    p = path or RUNTIME_CFG
    base = os.path.dirname(os.path.dirname(os.path.abspath(p)))
    try:
        with open(p, encoding="utf-8-sig") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError("运行配置应为 JSON 对象")
    except FileNotFoundError:
        d = {"model_dir": "ai/model", "name": ""}
    except (ValueError, OSError) as exc:
        return False, "保留现有配置，无法读取：" + str(exc)[:80]
    if str(device).upper() not in ("CPU", "GPU", "CUDA"):
        return False, "未知设备"
    want = "cpu" if str(device).upper() == "CPU" else "cuda"
    py = d.get("python_" + want) or DEV_PYTHON[want]
    if not isinstance(py, str) or not os.path.isfile(os.path.join(base, py)):
        if want == "cpu":
            return False, "没找到 CPU 环境：" + str(py)
        return False, ("没找到 CUDA 环境（%s）。按《迁移部署文档》「想换成 GPU / 更大模型」装好后这里才能切。" % py)
    d["device"] = want
    d["python"] = py
    d.setdefault("name", "")
    try:
        write_json(p, d)
    except Exception as e:
        return False, "配置写不进去：" + str(e)[:80]
    return True, ""
