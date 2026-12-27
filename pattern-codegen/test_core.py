"""模块边界回归。使用临时目录和替代模型，不改动个人文件或加载权重。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import feature_registry as features
import file_store
import model_provider
import runtime_settings as settings
import server


class ExampleProvider:
    def __init__(self, root, runtime, cancel):
        self.flag = cancel
        self.calls = []

    def load(self):
        return {"model": "example", "device": "cpu", "error": ""}

    def format_chat(self, system, user):
        return system + user

    def generate(self, prompt, limit, *, html=False, emit=None):
        self.calls.append(prompt)
        text = "<html>" if len(self.calls) == 1 else "</html>"
        if emit is not None and emit(text) is False:
            self.cancel()
        return model_provider.Completion(text, False, "")

    def cancel(self):
        self.flag["on"] = True

    def unload(self):
        self.calls.clear()


class TestSitePlan(unittest.TestCase):
    topic = ("企业门户网站，页面居中，导航依次为：首页、业务说明、联系我们。"
             "“首页”为空链接；“业务说明”为在新窗口打开；“联系我们”为刷新当前页面打开。已给model.html")

    def test_navigation_across_renderers(self):
        import assembler
        from site_template import audit_site
        for code in (assembler.build_portal(self.topic)[0], server.site_result(self.topic)["code"]):
            nav = code.split("<nav", 1)[1].split("</nav>", 1)[0]
            self.assertEqual(nav.count("<a "), 3)
            self.assertIn('href="model.html" target="_blank"', nav)
            self.assertIn('href="model.html" target="_self"', nav)
            self.assertFalse([x for x in audit_site(self.topic, code) if "导航" in x])

    def test_prompt_isolation(self):
        hit = dict(id="old", source="bank", ref="旧公司 margin:0 auto; width:960px; old.html")
        with patch.object(server.retrieval, "search", return_value=[hit]) as search, \
                patch.object(server.provider, "format_chat", side_effect=lambda system, user: user):
            token = server.REFS.set(True)
            try:
                prompt, _, refs = server.build_prompt("web", self.topic)
                self.assertEqual([h["module"] for h in refs], ["center"])
                self.assertIn("外边距", prompt)
                self.assertNotRegex(prompt, "旧公司|old.html|960px")
                search.reset_mock()
                server.REFS.set(False)
                self.assertFalse(server.build_prompt("web", self.topic)[2])
                self.assertEqual(server.do_generate("site", self.topic)["site_plan"]["sources"], {})
                search.assert_not_called()
            finally:
                server.REFS.reset(token)


class TestCore(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_config_preserves_unknown_fields(self):
        cfg = self.folder / "ai/runtime_config.json"
        cfg.parent.mkdir()
        (self.folder / "cpu.exe").touch()
        file_store.write_json(cfg, {"provider": "example", "python_cpu": "cpu.exe", "custom": [1]})
        self.assertTrue(settings.set_runtime_device("CPU", cfg)[0])
        data = json.loads(cfg.read_bytes())
        self.assertEqual((data["provider"], data["custom"]), ("example", [1]))
        cfg.write_bytes(b"{")
        self.assertFalse(settings.set_runtime_device("GPU", cfg)[0])
        self.assertEqual(cfg.read_bytes(), b"{")

    def test_template_config_and_defaults(self):
        cfg = self.folder / "settings.json"
        first = settings.read_floater(cfg)
        first["pos"][0] = -1
        self.assertNotEqual(settings.read_floater(cfg)["pos"], first["pos"])
        with patch.object(settings, "ensure_config", return_value=cfg):
            self.assertEqual(settings.read_runtime()["provider"], "transformers")

    def test_failed_replace_and_concurrent_edit(self):
        path = self.folder / "sample.c"
        path.write_bytes(b"edited")
        with self.assertRaises(OSError):
            file_store.atomic_write(path, b"new", expected=b"old")
        with patch("file_store.os.replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                file_store.atomic_write(path, b"new")
        self.assertEqual(path.read_bytes(), b"edited")
        self.assertEqual(list(self.folder.glob("*.tmp")), [])

    def test_backup_index_failure_blocks_write(self):
        path = self.folder / "sample.html"
        path.write_bytes(b"<html></html>")
        store = file_store.DocumentStore(self.folder / "backup", lambda _: None)
        with patch("file_store.write_json", side_effect=PermissionError):
            self.assertIn("备份失败", store.write_back(path, 0, "html", "<html>new</html>"))
        self.assertEqual(path.read_bytes(), b"<html></html>")

    def test_registry(self):
        self.assertEqual(set(features.STYLE_NAME), set(features.MODE_BY_STYLE))
        self.assertEqual(set(features.MAX_NEW), set(server.PROMPTS))
        self.assertEqual(features.lang_by_ext(".MJS"), "js")
        with self.assertRaises(ValueError):
            model_provider.create_provider(self.folder, {"provider": "missing"}, {})

    def test_provider_without_torch(self):
        with patch.dict(model_provider.PROVIDERS, example=ExampleProvider), patch.dict(server.CANCEL, on=False):
            example = model_provider.create_provider(self.folder, {"provider": "example"}, server.CANCEL)
            with patch.object(server, "provider", example), patch.object(server, "finish",
                    side_effect=lambda *args, **kw: args[2]):
                parts = []
                self.assertEqual(server.gen_round("web", "标题", emit=parts.append), "<html></html>")
                self.assertEqual(parts, ["<html>", "</html>"])
                self.assertEqual(example.calls[1], example.calls[0] + "<html>")
                example.unload()
                self.assertEqual(server.gen_round("web", "标题"), "<html></html>")
                example.unload()
                server.gen_round("web", "标题", emit=lambda _: False)
                self.assertEqual(len(example.calls), 1)
                self.assertTrue(server.CANCEL["on"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
