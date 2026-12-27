import unittest, json, tempfile, os
from unittest.mock import patch
from pathlib import Path
import assist, retrieval

class TestAssist(unittest.TestCase):
    def test_retrieval(self):
        for question, name in [('质数怎么判定','c-prime'),('找出最高分','c-max-min'),('折半搜索','c-binary-search'),('弹性盒子','web-flex'),('网格排版','web-grid'),('冒泡法','c-bubble-sort'),('双向数据绑定','web-vue-vmodel'),('侦听器','web-vue-watch'),('数组中最低分','c-max-min')]:
            with self.subTest(question=question):
                self.assertEqual(retrieval.kb_search(question)[0]['id'],name+'.md')
        self.assertNotIn('c-bubble-sort.md',retrieval.concept_ids('JS 事件冒泡法'))
    def test_refresh_same_second(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(retrieval, "_CACHE", {}):
            path = Path(folder) / "sample.md"
            source = dict(retrieval.SOURCES[0], path=folder)
            with patch.object(retrieval, "SOURCES", [source]):
                for i, word in enumerate(("alpha", "bravo")):
                    path.write_text(word, "utf8")
                    stamp = 1700000000000000000 + i * 100000000
                    os.utime(path, ns=(stamp, stamp))
                    self.assertEqual(retrieval.kb_search(word)[0]["text"], word)
                self.assertEqual(retrieval.kb_search("alpha"), [])

    def test_bank_skips_kb(self):
        with patch.object(retrieval, "_signature", wraps=retrieval._signature) as signature:
            retrieval.bank_search("scanf", kind="c")
            self.assertEqual([c.args[0]["name"] for c in signature.call_args_list], ["bank"])

    def test_ocr(self):
        self.assertEqual(assist.clean_ocr('1 · 请 输 入 两 个 整 数\n2 ． 输 出 它 们 的 和'),'1. 请输入两个整数\n2. 输出它们的和')
        x='  if (x == 1) printf("你 好");'
        self.assertEqual(assist.clean_ocr(x),x)
    def test_boxes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'boxes.json'
            with self.assertRaises(ValueError):assist.read_boxes(d)
            for bad in ([],[1],[{}]*301,[{'children':[{'children':[{}]}]}]):
                p.write_text(json.dumps(dict(boxes=bad)),'utf8')
                with self.assertRaises(ValueError):assist.read_boxes(d)
            p.write_text('{"boxes":[{"children":[{}]}]}','utf-8-sig')
            self.assertEqual(len(assist.read_boxes(d)['boxes']),1)
    def test_risk(self):
        src='int sum(int a,int b){return a-b;}'
        for candidate in [src[:-1],src.replace('sum','abc'),src.replace('int a','float a')]:
            self.assertTrue(assist.rewrite_risk('c',src,candidate,src,candidate))
        self.assertFalse(assist.rewrite_risk('c',src,src.replace('-','+'),src,src))
    def test_repair_failure(self):
        source='int main(void){\n int n=2\n return z;\n}'
        check=lambda s: ('error',['prog.c(3): error C2143'],[])
        self.assertEqual(assist.repair_c(source,check)[0],source)
    def test_plan(self):
        self.assertEqual(len(assist.split_tasks('导航；表格。表单')),3)
        self.assertEqual(assist.checklist('表格和表单','<html>\n<table></table>'),[('表格',2),('表单',None)])
    def test_diff(self):
        self.assertIn('+x++;',assist.diff_text('x--;','x++;'))

if __name__=='__main__':unittest.main(verbosity=2)
