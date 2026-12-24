# -*- coding: utf-8 -*-
"""Logo 浮窗: 半透明无边框置顶浮窗加载 logo-studio.html (@lacspace/logo 离线生成器);
Alt+L 全局显隐, 标题栏可拖动, 位置/大小记忆到 logo浮窗_config.json"""
import os
import sys
import io
import json
import time
import ctypes
import ctypes.wintypes
import threading

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace") if hasattr(sys.stdout, "buffer") else sys.stdout

import webview

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_PATH = os.path.join(TOOL_DIR, "logo-studio.html")
CONFIG_PATH = os.path.join(TOOL_DIR, "logo浮窗_config.json")

DEFAULT_CFG = {
    "alpha": 0.88,
    "pos": [160, 90],
    "size": [560, 720],
}

MOD_ALT = 0x1
WM_HOTKEY = 0x0312
HOTKEY_ID = 1
VK_L = 0x4C  # Alt+L


def log_err(msg):
    try:
        with open(os.path.join(TOOL_DIR, "logo浮窗_log.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg + "\n")
    except Exception:
        pass


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def save_cfg(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log_err("save_cfg 失败: " + repr(e)[:200])


class Api:
    """页面里 pywebview.api.xxx 可调用"""

    def __init__(self):
        self.window = None

    def close_window(self):
        try:
            self.save_pos()
        except Exception:
            pass
        if self.window:
            self.window.destroy()

    def minimize_window(self):
        if self.window:
            self.window.minimize()

    def save_pos(self):
        if not self.window:
            return
        try:
            x, y = self.window.x, self.window.y
            w, h = self.window.width, self.window.height
            cfg = load_cfg()
            cfg["pos"] = [x, y]
            cfg["size"] = [w, h]
            save_cfg(cfg)
        except Exception as e:
            log_err("save_pos 失败: " + repr(e)[:200])


def hotkey_loop(window):
    """Alt+L 全局显隐（照 pattern-codegen ai浮窗.pyw 的 ctypes RegisterHotKey 方案）"""
    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, HOTKEY_ID, MOD_ALT, VK_L):
        log_err("RegisterHotKey Alt+L 失败（可能被占用），浮窗仍可用但无全局热键")
        return
    msg = ctypes.wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
            try:
                if window.hidden:
                    window.show()
                else:
                    window.hide()
            except Exception as e:
                log_err("toggle 失败: " + repr(e)[:200])
    user32.UnregisterHotKey(None, HOTKEY_ID)


def on_closed():
    api.save_pos()


def main():
    if not os.path.isfile(HTML_PATH):
        raise SystemExit("找不到 " + HTML_PATH)
    cfg = load_cfg()
    x, y = cfg["pos"]
    w, h = cfg["size"]

    api = Api()
    window = webview.create_window(
        "Logo 浮窗",
        url="file:///" + HTML_PATH.replace("\\", "/"),
        js_api=api,
        x=x, y=y, width=w, height=h,
        frameless=True,           # 无边框：标题栏由页面内拖拽区承担
        transparent=True,         # 半透明：配合页面 rgba 背景
        on_top=True,              # 置顶
        shadow=False,
    )
    api.window = window
    window.events.closed += on_closed

    threading.Thread(target=hotkey_loop, args=(window,), daemon=True).start()
    webview.start(debug=False)


if __name__ == "__main__":
    main()
