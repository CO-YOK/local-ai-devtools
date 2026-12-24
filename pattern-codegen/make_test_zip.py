"""制作测试包。仅包含 Git 索引内的项目文件和现场重建的扩展，禁止打入本地环境。"""
import io, os, sys, subprocess, time, zipfile
from package_files import ROOT, WEIGHTS, extensions, output
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
OUT = output("test")
TOP = "pattern-codegen"
packages = extensions()
paths = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode("utf-8").split("\0")
files = set(packages)
for rel in paths:
    if not rel or rel == "ai浮窗_config.json" or rel.endswith((".vsix",".log",".zip",".pyc")):
        continue
    if rel.startswith("ai/") and rel not in {"ai/model/README.md","ai/runtime_config.example.json"}:
        continue
    if (ROOT / rel).suffix.lower() not in WEIGHTS:
        files.add(rel)


def bat_bytes(path):
    # cmd 按 ANSI(GBK) 解析 .bat: UTF-8 中文会让它吞掉换行、把注释当命令执行
    raw = open(path, "rb").read()
    if raw[:3] == b"\xef\xbb\xbf":
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("gbk")
    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    return text.encode("gbk")


t0 = time.time()
TMP = OUT + ".part"
with zipfile.ZipFile(TMP, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for rel in sorted(files):
        path = ROOT / rel
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError(rel)
        if rel.endswith(".bat"):
            z.writestr(TOP+"/"+rel,bat_bytes(path))
        else:
            z.write(path,TOP+"/"+rel)
with zipfile.ZipFile(TMP) as z:
    bad = z.testzip()
    if bad:
        raise ValueError(bad)
    for f in ("server.py","ai/model/README.md","ai/runtime_config.example.json","run_tests.py","test_prompt.py",*packages):
        z.getinfo(TOP+"/"+f)
    z.read(TOP+"/启动.bat").decode("gbk")
os.replace(TMP, OUT)
print(OUT,len(files),"files, testzip PASS")
