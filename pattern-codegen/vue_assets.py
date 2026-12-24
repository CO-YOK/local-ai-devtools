import filecmp
import os
import shutil

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))


def ensure_vue_runtime(html_path, runtime="vue-2.7.16.min.js"):
    """随 Vue 页面一起放置本地运行库，不覆盖用户已有的不同文件。
    runtime 可以是 vue-2.7.16.min.js 或 vue3.js。"""
    source_dir = os.path.join(TOOL_DIR, "assets")
    target_dir = os.path.join(os.path.dirname(os.path.abspath(html_path)), "assets")
    source = os.path.join(source_dir, runtime)
    target = os.path.join(target_dir, runtime)
    if not os.path.isfile(source):
        raise OSError("软件目录里缺少 Vue 离线运行库：" + runtime)
    os.makedirs(target_dir, exist_ok=True)
    if os.path.exists(target):
        if not filecmp.cmp(source, target, shallow=False):
            raise OSError("目标目录已有不同版本的 Vue 文件，未覆盖")
    else:
        shutil.copy2(source, target)
    if runtime.startswith("vue-2"):
        license_source = os.path.join(source_dir, "VUE-LICENSE.txt")
        license_target = os.path.join(target_dir, "VUE-LICENSE.txt")
        if os.path.isfile(license_source) and not os.path.exists(license_target):
            shutil.copy2(license_source, license_target)


