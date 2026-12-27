"""真实创建 Tk 浮窗，隔离用户配置、单实例锁和全局热键。"""
import ctypes.wintypes
import json
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


def check_assets(folder, app):
    import site_template
    import logo_assets

    # 构造一个含未压缩 RGB 合并图的 PSD，验证扫描、请求序列化和模板引用。
    header = struct.pack(">4sH6xHIIHH", b"8BPS", 1, 3, 40, 120, 8, 3)
    psd = folder / "logo.psd"
    psd.write_bytes(header + bytes(14) + bytes([125]) * (40 * 120 * 3))
    images = folder / "images"
    images.mkdir()
    png = logo_assets.psd_to_png_bytes(psd)
    for name in ("banner", "banner2", "banner3", "1", "2"):
        (images / (name + ".png")).write_bytes(png)
    watch = str(folder / "index.html")
    Path(watch).touch()
    assets = app["scan_assets"](watch)
    assert len(assets) == 6 and (images / "logo.png").read_bytes() == png
    with patch.dict(app, _call_stream=lambda data, callback: json.loads(data)):
        body = app["generate_watched"]("明宏集团企业门户", "site", style="site",
                                       watch=watch, assets=assets, refs=False, on_piece=print)
        import topic_source
        cpath = folder / "fill.c"
        source = "int main(void) { return ______; }"
        cpath.write_text("// 题型：填空\n" + source, encoding="gbk")
        for label in ("填空", "改错", "常规"):
            question = "题型：" + label
            payload = app["generate_watched"](question, "c", style=None, watch=str(cpath),
                                              assets=[], refs=True, on_piece=print)
            merged = topic_source.with_src(payload["text"], payload.get("src"))
            assert ("src" in payload) == (label != "常规")
            assert (source in merged) == (label != "常规")
    assert body["assets"] == assets and body["refs"] is False
    assert all(isinstance(name, str) for name in body.get("names", []))
    html, _ = site_template.build_site_page(body["text"], body["assets"], body.get("files"))
    assert all(a["path"] in html for a in assets)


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
            if with_file:
                # 让首次文件轮询完成；空白页面不会触发模型推理。
                ready = tk.BooleanVar(master=root)
                root.after(260, lambda: ready.set(True))
                root.wait_variable(ready)
                buttons = {w.cget("text"): w for w in widgets(root) if isinstance(w, tk.Button)}
                more, logo = buttons["高级"], buttons["替换 Logo"]
                assert more.winfo_ismapped() and not logo.winfo_ismapped()
                for expanded in (True, False):
                    more.invoke()
                    root.update_idletasks()
                    assert buttons["重启后端"].winfo_ismapped()
                    for label in ("替换 Logo", "导出成品", "联网设置", "新话题"):
                        tool = buttons[label]
                        assert bool(tool.winfo_ismapped()) == expanded
                        if expanded:
                            assert tool.winfo_x() + tool.winfo_width() <= tool.master.winfo_width()
                buttons["查找"].invoke()
                root.update_idletasks()
                entry = next(w for w in widgets(root) if isinstance(w,tk.Entry)
                             and any(isinstance(b,tk.Button) and b.cget("text")=="下一处" for b in w.master.winfo_children()))
                preview = next(w for w in widgets(root) if isinstance(w,tk.Text) and "hit" in w.tag_names())
                preview.configure(state="normal")
                preview.delete("1.0","end")
                preview.insert("1.0","first\n目标\nlast")
                preview.configure(state="disabled")
                for value, pos in (("目标","2.0"),(":3","3.0")):
                    entry.delete(0,"end")
                    entry.insert(0,value)
                    buttons["下一处"].invoke()
                    assert str(preview.tag_ranges("hit")[0])==pos
                source = 'const s = "/* 原样 */";\n// http://ok\n'
                with patch.object(tk.Text, "get", return_value=source), \
                     patch.object(root, "clipboard_clear"), patch.object(root, "clipboard_append") as copy:
                    buttons["复制并隐藏"].invoke()
                    copy.assert_called_once_with(source)
            entered.append(True)
        finally:
            root.destroy()

    with patch.object(ctypes.windll.kernel32, "CreateMutexW"), \
         patch.object(ctypes.windll.kernel32, "GetLastError", return_value=0), \
         patch.object(tk.Tk, "mainloop", inspect):
        main()
    assert entered, "浮窗未进入事件循环"
    if with_file:
        check_assets(folder, main.__globals__)


def check_restart():
    fn = runpy.run_path(str(Path(__file__).with_name("ai浮窗.pyw")))["ensure_backend"]
    from unittest.mock import Mock
    for sequence, allowed, launches in [
        (["ready","ready","off","loading","ready"], True, 1),
        (["off","ready"], True, 1),
        (["ready"], False, 0),
        (["ready"]*25, True, 0),
    ]:
        start = Mock(return_value=True)
        stop = Mock(return_value=(allowed,"正在生成"))
        health = Mock(side_effect=[(s=="ready",s) for s in sequence])
        with patch.dict(fn.__globals__,server_up=health,try_start_server=start,ask_shutdown=stop), patch("time.sleep"):
            try:
                fn(True)
                assert launches
            except RuntimeError:
                assert not launches
            assert start.call_count == launches
            assert stop.call_count == int(sequence[0]!="off")


def check_offline():
    check_restart()
    # 独立子进程运行。离线引擎会注册进程级网络限制。
    import offline_app as app
    app.r.withdraw()
    try:
        app.ready = True
        with patch.object(app.threading.Thread, "start"):
            for event in (("error", "failed"), ("done", {"cancelled": True, "code": "partial"})):
                app.put(app.ask, "修改")
                app.put(app.code, "original")
                app.start()
                app.q.put(("piece", "partial"))
                app.q.put(event)
                app.poll()
                assert app.get(app.code) == "original" and not app.versions
            app.put(app.ask, "修改")
            app.start()
            app.q.put(("done", {"code": "final"}))
            with patch.object(app, "inspect", return_value=""):
                app.poll()
                assert app.get(app.code) == "final"
                app.restore()
                assert app.get(app.code) == "original"
    finally:
        app.r.destroy()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for mode in ("default", "file", "offline"):
            subprocess.run([sys.executable, __file__, mode], check=True, timeout=20)
            print(mode, "PASS")
    elif sys.argv[1] == "offline":
        check_offline()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp), sys.argv[1] == "file")
