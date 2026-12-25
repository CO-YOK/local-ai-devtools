"""在临时目录验证发布补丁，不读写用户配置和实际模型。"""
import hashlib
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
version = (root / "VERSION.txt").read_text("utf8").splitlines()[0]
package = root / "dist" / f"pattern-codegen-patch-{version}.zip"


def snapshot(base):
    return {f.relative_to(base).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in base.rglob("*") if f.is_file() and "_patch_backup" not in f.parts}


def run(script, target, *options, success=True):
    res = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                          "-ExecutionPolicy", "Bypass", "-File", str(script),
                          "-Target", str(target), *options], timeout=45, capture_output=True)
    if (res.returncode == 0) != success:
        raise AssertionError((res.stdout + res.stderr).decode("gbk", "replace")[:1200])


def test(old, patch):
    files = json.loads((patch / "manifest.json").read_text("utf8"))["files"]
    script = patch / "update.ps1"
    for name in ("ai/model/model.safetensors", "ai/py312/python.exe", "ai/py312-cuda/Scripts/python.exe",
                 "ai/runtime_config.json", "ai浮窗_config.json", "ai浮窗_online_key.dat", "bank/bank.jsonl",
                 "kb/个人.md", "作业/index.html", "ai浮窗.pyw", "server.py", "VERSION.txt"):
        f = old / name
        f.parent.mkdir(exist_ok=True, parents=True)
        if not f.exists():
            f.write_text("v1.0" if name == "VERSION.txt" else "旧版测试", "utf8")
    initial = snapshot(old)
    expected = dict(initial)
    for item in files:
        path = item['path'].replace(chr(92), '/')
        assert not path.startswith(("ai/", "bank/", "kb/"))
        expected[path] = item['sha256']
    run(script, old)
    assert snapshot(old) == expected
    print("PASS update and preserve local data")
    run(script, old)
    assert len(list((old / "_patch_backup").glob("*/changes.json"))) == 1
    print("PASS repeat")
    check = old / "server.py"
    content = check.read_bytes()
    check.write_text("更新后改动", "utf8")
    run(script, old, "-Rollback", success=False)
    assert check.read_text("utf8") == "更新后改动"
    check.write_bytes(content)
    run(script, old, "-Rollback")
    assert snapshot(old) == initial
    print("PASS rollback and protect newer edits")
    (patch / "files/server.py").write_text("损坏", "utf8")
    run(script, old, success=False)
    assert snapshot(old) == initial
    print("PASS reject damaged package")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        with zipfile.ZipFile(package) as z:
            z.extractall(tmp)
        test(tmp / "旧版 安装目录", tmp / "pc-patch")
