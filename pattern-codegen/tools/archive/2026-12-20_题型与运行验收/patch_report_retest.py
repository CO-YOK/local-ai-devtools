# -*- coding: utf-8 -*-
"""给报告加 3.2「修复后干净复测」小节（before/after 并排）"""
import io

P = r"G:\Tools\pattern-codegen\tools\build_exam_report.py"
src = io.open(P, encoding="utf-8").read()

BUILDER = 'html = """<!DOCTYPE html>'
assert src.count(BUILDER) == 1

rows_code = '''def _stat(r):
    run = r.get("run") or {}
    return "%s / %s / %s" % (r.get("compile"), run.get("state"),
                             {"True": "一致", "False": "不一致",
                              "None": "未比对"}.get(str(run.get("match")), "?"))


retest = load_where("exam_forms_retest.json")
_before = {r.get("id"): r for r in forms}
retest_rows = [[cell(a["id"]), LABEL.get(a.get("form"), a.get("form")),
                cell(_stat(_before[a["id"]])), cell(_stat(a)),
                cell("、".join(a.get("misses") or []) or "无")]
               for a in retest if a.get("id") in _before]

'''

PLACE = ('<p style="font-size:12.5px;color:#555">「输出」列是两边真实 stdout 抹平空白后的比较；'
         '「期望比对」是工具自己按题库样例判的结论。</p>\n')
assert src.count(PLACE) == 1

SECTION = PLACE + '''<h2>3.2　修完三处判定缺陷后的干净复测</h2>
<p>复测前重启后端（9431 上只剩一个监听进程），换绑复习题文件后逐题重新生成、编译并运行。
下表「修复前」即第 3 节那次跑的结果——同一题面、同一模型，差别只在验收层。</p>
%s
<div class="note">三处修复各自的落点：<br>
① <b>填空/改错该给的骨架没给</b>。<code>_shape</code> 原来把题面里所有数字都当参数比对，条目编号「1）2）3）」、
备注里的「0非会员」「8.5折」一起参与，于是跟本题同源的示例被判成「参数不一致」而不注入骨架。
改成只认带量词/单位的数字（<code>6 个</code>、<code>2kg</code>、<code>8 元</code>），并给「从低到高 / 从高到低」补方向同义词归一。
复习题四因此算出 22.10 与参考答案一致（修复前 <code>ceil</code> 用在了金额上，算成 27.00）。<br>
② <b>判分锚点被注入预算挤掉</b>。相近题只注入前 2 条，带样例的条目排第 3 就永远用不上；现在锚点独立按全库查
top 6，且优先挑<b>带期望输出</b>的条目——库里 19 条只有输入、4 条带期望输出，混在一起按分数选会挑到「能喂但判不了」的那条。
复习题三因此从「未比对」变成「运行输出与参考答案一致」。<br>
③ <b>综合题写到一半被截断</b>。生成上限按题面要求条数放大，复习题五从 <code>fatal error C1075</code>（花括号没闭合）
变成可编译可运行，并如实报出「用了 rand() 没写 srand()」「3 个操作只输出一次」。</div>
<div class="note"><b>复习题一/二这轮被判「输出不一致」不是修坏的</b>：这次是模型自己写错——
题一在 <code>scanf_s</code> 读 <code>n</code> 之前就用 <code>if (n &lt;= 0)</code> 判断，判的是未初始化变量，
程序直接走「人数输入错误！」分支，于是编译器警告、运行输出比对、骨架被改写三条一起报出来。
工具的职责是把这类错误拦住，不是保证模型每次写对；能同时报出这三条，正是验收层该有的表现。</div>

'''
src = src.replace(PLACE, SECTION)

ARG = ('       table(["题目", "判成题型", "参考答案 编译/运行", "生成答案 编译/运行", "两边输出", "期望比对", "生成答案漏项"], ref_rows),\n')
assert src.count(ARG) == 1
src = src.replace(ARG, ARG + '       table(["题目", "判成题型", "修复前 编译/运行/期望", "修复后 编译/运行/期望", "修复后仍报的漏项"], retest_rows),\n')

io.open(P, "w", encoding="utf-8", newline="\n").write(src.replace(BUILDER, rows_code + BUILDER))
print("patched: 3.2 retest section")
