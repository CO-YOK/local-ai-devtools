"""真实创建 Tk 浮窗，隔离用户配置、单实例锁和全局热键。"""
import ctypes.wintypes
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


def check(folder, with_file):
    main = runpy.run_path(str(Path(__file__).with_name("ai浮窗.pyw")))["main"]
    config = folder / "config.json"
    config.write_text('{"refs_on": false}' if with_file else '{}', encoding="utf-8")
    target = folder / "测试页.html"
    target.write_text("<html></html>", encoding="utf-8")
    sys.argv = ["ai浮窗.pyw"] + ([str(target)] if with_file else [])
    main.__globals__.update(TOOL_DIR=str(folder), CONFIG_PATH=str(config),
                            hotkey_loop=lambda *_: None)
    entered = []

    def inspect(root):
        try:
            root.update_idletasks()
            assert any(isinstance(w, tk.Toplevel) and w.winfo_viewable() for w in widgets(root))
            button = next(w for w in widgets(root) if isinstance(w, tk.Button)
                          and w.cget("text").startswith("题库参考:"))
            assert button.cget("text") == ("题库参考: 关" if with_file else "题库参考: 开")
            button.invoke()
            saved = json.loads(config.read_text(encoding="utf-8"))
            assert saved["refs_on"] is with_file
            assert saved["watch_file"] == (str(target) if with_file else "")
            entered.append(True)
        finally:
            root.destroy()

    with patch.object(ctypes.windll.kernel32, "CreateMutexW"), \
         patch.object(ctypes.windll.kernel32, "GetLastError", return_value=0), \
         patch.object(tk.Tk, "mainloop", inspect):
        main()
    assert entered, "浮窗未进入事件循环"


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for mode in ("default", "file"):
            subprocess.run([sys.executable, __file__, mode], check=True, timeout=20)
            print(mode, "PASS")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp), sys.argv[1] == "file")
