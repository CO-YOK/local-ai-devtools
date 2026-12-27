"""制作测试包。仅包含 Git 索引内的项目文件和现场重建的扩展，禁止打入本地环境。"""
import io, os, sys, subprocess, zipfile
from package_files import ROOT, APP_FILES, INSTALL_FILES, bat_bytes, WEIGHTS, extensions, output
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
OUT = output("test")
TOP = "pattern-codegen"
packages = extensions()
paths = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode("utf-8").split("\0")
files = set(packages)
for rel in paths:
    if not rel or rel == "ai浮窗_config.json" or rel.endswith((".vsix",".log",".zip",".pyc")):
        continue
    if rel.startswith("ai/") and rel not in INSTALL_FILES:
        continue
    if (ROOT / rel).suffix.lower() not in WEIGHTS:
        files.add(rel)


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
    for f in (*APP_FILES,*INSTALL_FILES,"run_tests.py","test_prompt.py",*packages):
        z.getinfo(TOP+"/"+f)
    z.read(TOP+"/启动.bat").decode("gbk")
os.replace(TMP, OUT)
print(OUT,len(files),"files, testzip PASS")
