"""固定输出题回归。通用判分无需模型；端到端用例在没有 MSVC 时跳过。"""
import unittest
from unittest.mock import patch
import server as sv


class FixedC(unittest.TestCase):
    def check_result(self, topic, code, out, state="ok"):
        with patch.object(sv, "build_c", return_value=("ok", [], [], state, out)):
            return sv.check_only("c", topic, code)[:3]

    def test_explicit_prompt_wins(self):
        with patch.object(sv, "sample_anchor", side_effect=AssertionError):
            misses, _, run = self.check_result("输出 Hello", 'int main(void){return 0;}', "请输入一个字符: H\n")
        self.assertEqual(run["expected"], "Hello")
        self.assertFalse(run["match"])
        self.assertTrue(any("不一致" in x for x in misses))

    def test_wrong_input_and_failure(self):
        bad = 'int main(void){int n; scanf_s("%d", &n);return 1;}'
        misses, _, run = self.check_result("打印 3 行直角三角形", bad, "请输入三角形的行数:", "fail")
        self.assertFalse(run["match"])
        self.assertTrue(any("键盘输入" in x for x in misses))
        self.assertTrue(any("非零退出码" in x for x in misses))

    def test_empty_stdin_not_always_failure(self):
        with patch.object(sv, "sample_anchor", return_value=None):
            misses, _, _ = self.check_result("输入行数打印三角形", 'int main(void){int n;scanf_s("%d",&n);return 1;}', "", "fail")
        self.assertFalse(any("键盘输入" in x or "非零退出码" in x for x in misses))

    def test_no_overreach(self):
        for t in ("打印 5 行直角三角形，行数从键盘读", "打印 n 行直角三角形", "输出 x", "输出 a+b", "打印 0 行直角三角形"):
            self.assertIsNone(sv.fixed_output("c", t))
        self.assertIsNone(sv.fixed_output("web", "输出 Hello"))

    def test_shape(self):
        task = sv.fixed_c_task("请打印4行的直角三角形。")
        self.assertTrue(sv.fixed_c_match(task, "*\n* *\n* * *\n* * * *\n")[0])
        self.assertFalse(sv.fixed_c_match(task, "**********")[0])
        self.assertFalse(sv.fixed_c_match(task, "*\n**\n***\n****\n*****")[0])

    def test_literal(self):
        self.assertIn('puts("你好")', sv.fixed_output("c", "输出“你好”"))
        self.assertIn('puts("Hello, World!")', sv.fixed_output("c", "用C语言只输出 Hello, World! 的完整程序。"))
        self.assertFalse(sv.fixed_c_match(sv.fixed_c_task("输出 Hello"), "Hello world!")[0])

    def test_msvc_stream_and_regular(self):
        if sv.vc_env() is None:
            self.skipTest("需要本机 MSVC")
        chunks = []
        hello = sv.do_generate("c", "输出 Hello")
        triangle = sv.do_generate_stream("c", "打印 3 行直角三角形", chunks.append)
        self.assertEqual("".join(chunks), triangle["code"])
        for result, out in ((hello, "Hello\n"), (triangle, "*\n**\n***\n")):
            self.assertEqual(result["compile"]["state"], "ok")
            self.assertEqual(result["run"]["stdout"], out)
            self.assertIs(result["run"]["match"], True)
            self.assertFalse(result["misses"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
