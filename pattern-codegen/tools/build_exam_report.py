# -*- coding: utf-8 -*-
"""生成测试报告 HTML（图片走相对路径 images/，可直接浏览器打开，也能用 Word 导 PDF）。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\build_exam_report.py"""
import io
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RPT = os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收")
TMP = r"C:\Users\lenovo\AppData\Local\Temp"

LABEL = {"plain": "常规", "fill": "填空", "fix": "改错"}
RUNZH = {"ok": "跑通", "timeout": "没跑完", "crash": "跑崩", "fail": "非零退出", "skip": "未运行"}
MATCHZH = {True: "一致", False: "不一致", None: "未比对"}


def load(p):
    if not os.path.isfile(p):
        return []
    return json.load(io.open(p, encoding="utf-8"))


def cell(v):
    return ("" if v is None else str(v)).replace("&", "&amp;").replace("<", "&lt;")


def table(headers, rows, cls="t"):
    h = "".join("<th>%s</th>" % x for x in headers)
    body = "".join("<tr>" + "".join("<td>%s</td>" % c for c in r) + "</tr>" for r in rows)
    return "<table class=\"%s\"><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (cls, h, body)


def result_rows(rows):
    out = []
    for r in rows:
        run = r.get("run") or {}
        st, rs, mt = r.get("compile"), run.get("state"), run.get("match")
        if st != "ok":
            mark = "编译没过"
        elif mt is False:
            mark = "输出不符"
        elif rs in ("timeout", "crash"):
            mark = "没跑完"
        elif rs == "fail":
            mark = "非零退出"
        elif mt is True:
            mark = "跑通且一致"
        else:
            mark = "跑通·无比样"
        out.append([
            cell(r.get("id")), LABEL.get(r.get("form"), r.get("form")),
            cell(st), RUNZH.get(rs, rs),
            MATCHZH.get(mt, "?"),
            cell(run.get("key") or "—"),
            cell(r.get("notes") or "—"),
            cell("%.1f" % r.get("secs", 0)),
            cell("、".join(r.get("misses") or []) or "无"),
            mark,
        ])
    return out


HEAD = ["题目", "判成题型", "编译", "运行", "期望输出", "验收锚点", "末尾说明注释", "用时", "漏项", "工具判定"]

def load_where(name):
    """优先读报告目录里的副本（TEMP 会被清），读不到再退回临时目录"""
    for base in (RPT, TMP):
        p = os.path.join(base, name)
        if os.path.isfile(p):
            return load(p)
    return []


forms = load_where("exam_forms_http.json")
variants = load_where("exam_variants_http.json")
reverse = load(os.path.join(RPT, "reverse_check.json"))
answers = load(os.path.join(RPT, "variants_answer_run.json"))
ab = load(os.path.join(RPT, "bank_anchor_ab.json"))

rev_rows = []
for r in reverse:
    rev_rows.append([cell(r["id"]), LABEL.get(r["form"], r["form"]), cell(r["compile"]),
                     RUNZH.get(r["run"]["state"], r["run"]["state"]),
                     cell("、".join(r["misses"]) or "无")])

ans_rows = []
for r in answers:
    first = next((l.strip() for l in reversed([x for x in (r["stdout"] or "").splitlines() if x.strip()])
                  if any(ch.isdigit() for ch in l)), "")
    ans_rows.append([cell(r["id"]), cell(r["compile"]), cell(r["run"]),
                     cell(r["stdin"].replace("\n", "⏎ ") or "无输入"),
                     cell(first[:70] or "—")])

ab_rows = []
for r in ab:
    ab_rows.append([cell("题库里有样例" if r["phase"] == "with_sample" else "题库里没样例"),
                    cell(r["id"]), cell(r["key"] or "无"),
                    MATCHZH.get(r["match"], "?"), RUNZH.get(r["run"], r["run"]),
                    cell("、".join(r.get("misses") or []) or "无")])

shots = [
    ("shot1_regression.png", "后端规则回归：204 条断言全绿（其中 47 条是这次新加的题型/运行验收用例）"),
    ("shot2_forms.png", "复习题五道大题走真实 HTTP 链路的逐题结果（含期望/实跑 stdout 与代码尾部）"),
    ("ui_t1_fill.png", "浮窗接复习题一（填空）· 状态行「题型:填空 · 已运行通过」"),
    ("ui_t1_fill_tail.png", "填空答案末尾的说明注释块：五个空逐条列出填进去的内容"),
    ("ui_t2_fix.png", "浮窗接复习题二（改错）· 状态行「题型:改错 · 运行输出不符 · 补做一轮反而更差，取第一轮」"),
    ("ui_t2_fix_tail.png", "改错答案末尾的说明注释：只列出一处真实改动（if(row = 3) → if(row == 3)）"),
    ("ui_t4_plain.png", "复习题四（常规对照）· 没有题型标记，但运行比对照样抓出算错的结果"),
    ("ui_toolbar_c.png", "本轮附带修的小 bug：C 文件下工具条现在只剩「截屏识别」，「网页风格 / 预览结果」按语言藏起来（改前会整条显示）"),
]
figs = "".join(
    "<figure><img src=\"images/%s\"/><figcaption>图 %d　%s</figcaption></figure>" % (f, i + 1, cap)
    for i, (f, cap) in enumerate(shots) if os.path.isfile(os.path.join(RPT, "images", f)))

ref_rows = []
for r in load_where("reference_run.json"):
    g = next((x for x in forms if x.get("id") == r["id"]), None)
    if not g:
        continue
    run = g.get("run") or {}
    same_out = (re.sub(r"\s+", "", run.get("stdout", ""))
                and re.sub(r"\s+", "", run.get("stdout", "")) == re.sub(r"\s+", "", r["stdout"]))
    ref_rows.append([cell(r["id"]), LABEL.get(g.get("form"), g.get("form")),
                     cell("ok / ok" if r["compile"] == "ok" and r["run"] == "ok" else "%s / %s"
                          % (r["compile"], r["run"])),
                     cell("%s / %s" % (g.get("compile"), run.get("state"))),
                     cell("一致" if same_out else "不同"),
                     MATCHZH.get(run.get("match"), "?"),
                     cell("、".join(g.get("misses") or []) or "无")])

def _stat(r):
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

html = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>pattern-codegen 题型与运行验收测试报告</title>
<style>
body{font-family:"Microsoft YaHei",Arial,sans-serif;margin:34px 40px;color:#222;line-height:1.62;font-size:14px;}
h1{font-size:22px;color:#1f4e79;border-bottom:3px solid #1f4e79;padding-bottom:8px;}
h2{font-size:17px;color:#1f4e79;margin-top:26px;border-left:5px solid #2b7de9;padding-left:9px;}
h3{font-size:15px;color:#333;margin-top:18px;}
table.t{border-collapse:collapse;width:100%%;margin:10px 0 14px;font-size:12.5px;}
table.t th{background:#1f4e79;color:#fff;padding:6px 7px;text-align:left;font-weight:600;}
table.t td{border:1px solid #cfd6e0;padding:5px 7px;vertical-align:top;}
table.t tbody tr:nth-child(even){background:#f4f7fb;}
figure{margin:14px 0;page-break-inside:avoid;}
figure img{width:100%%;border:1px solid #b9c2cf;}
figcaption{font-size:12px;color:#555;margin-top:4px;}
.note{background:#fff8e1;border-left:4px solid #e6a700;padding:9px 12px;margin:12px 0;}
.good{color:#1a7f37;font-weight:600;}
.bad{color:#b42318;font-weight:600;}
code{background:#eef1f5;padding:1px 4px;font-family:Consolas,monospace;font-size:12px;}
ul{margin:6px 0 12px 20px;padding:0;}
li{margin:3px 0;}
</style></head><body>
<h1>pattern-codegen 题型与运行验收测试报告</h1>
<p>生成时间：%s　|　工具目录：<code>G:\\Tools\\pattern-codegen</code>　|　测试执行：本机 RTX 3060 + VS2019 Community(v142)</p>

<h2>1　测什么、怎么算过</h2>
<p>这轮验收针对 12-20 加进工具的两件事：<b>题型维度</b>（常规 / 填空 / 改错）和<b>运行验收</b>（编译通过后把程序真跑一遍，跟参考答案比输出）。
判定口径按「以完成题目要求通过考试为准」定成四条硬指标：</p>
<ul>
<li><b>判对题型</b>：填空卷面判 fill、改错卷面判 fix、其余判 plain，不许误判。</li>
<li><b>末尾交代</b>：填空/改错的答案末尾必须有 <code>// ==== 填空说明 ====</code> / <code>// ==== 改错说明 ====</code> 注释块，逐条列出填了什么 / 改了什么。</li>
<li><b>能跑且跑对</b>：VS2019 编译通过、程序在限时内跑完、输出与参考答案一致。</li>
<li><b>错答案必须被抓住</b>：交上去的答案如果是错的，工具必须点名，不能显示「编译通过」蒙混。</li>
</ul>
<p>样本分两批：附件<code>复习题.doc</code> 的 5 道原题（工具已收编进题库），以及子代理新写的 6 道<b>工具没见过的</b>同类题（填空 2、改错 2、编程 2），用来验泛化。</p>

<h2>2　环境实测</h2>
<table class="t"><thead><tr><th>项</th><th>实测值</th></tr></thead><tbody>
<tr><td>编译器</td><td><code>C:\\Program Files (x86)\\Microsoft Visual Studio\\2019\\Community\\VC\\Tools\\MSVC\\14.29.30133\\bin\\HostX64\\x64\\cl.exe</code>（工具自动命中 VS2019，参数 /nologo /W3）</td></tr>
<tr><td>源码编码</td><td>GBK + CRLF 落盘（中文 printf 实测不乱码）；<code>for (int i = 0; ...)</code> 这类 C99 写法 14.29 默认可编</td></tr>
<tr><td>模型</td><td>Qwen2.5-Coder-0.5B-Instruct @ cuda（RTX 3060 Laptop），greedy 解码</td></tr>
<tr><td>链路</td><td>浮窗 → <code>POST /api/generate</code>（mode=c, text=题面, src=卷面骨架）→ 后端 9431</td></tr>
<tr><td>回归</td><td><code>test_prompt.py</code> 204 条断言全绿（改动前基线 157 条同样全绿）</td></tr>
</tbody></table>

<h2>3　复习题五道大题（附件原题）</h2>
<p style="font-size:12.5px;color:#555">「工具判定」列是<b>工具对这份生成结果下的结论</b>：出现「输出不符 / 编译没过 / 没跑完」不是工具出错，而是它<b>成功抓住了模型答错</b>——改动前这几道只会显示「编译通过」。</p>
%s
<div class="note">读法：<b>t1</b> 填空判对且真跑输出与参考答案一致，属通过；<b>t2</b> 判成改错，模型只改了 <code>if(row = 3)</code>、没把第 2 行第 4 列的 <code>break</code> 改成 <code>continue</code>，被运行比对抓出「对不上的行：2 5 8 14」；<b>t3</b> 模型写了变长数组 <code>int a[n]</code>，VS2019 直接 C2057 编译不过，被点名到行；<b>t4</b> 分段计价算错（应付 2.72 而非 22.10），同样被运行比对抓出；<b>t5</b> 综合题没备样例，只验到「能编译、能跑完」。</div>

<h2>3.1　与人工参考答案逐题对照</h2>
<p>我自己按题面写了一份参考答案，用同一条 VS2019 链路编译运行（全部零警告），再跟工具生成的结果对：</p>
%s
<p style="font-size:12.5px;color:#555">「输出」列是两边真实 stdout 抹平空白后的比较；「期望比对」是工具自己按题库样例判的结论。</p>
<h2>3.2　修完三处判定缺陷后的干净复测</h2>
<p>复测前重启后端（9431 上只剩一个监听进程），换绑复习题文件后逐题重新生成、编译并运行。
下表「修复前」即第 3 节那次跑的结果——同一份 Qwen2.5-Coder-0.5B 贪心解码，但两次是不同时刻起的后端进程，
模型输出本身不保证逐字一致，所以这里的差异要分两类读：判定结论的变化来自验收层，语句写法的变化来自模型。</p>
%s
<div class="note">三处修复各自的落点：<br>
① <b>填空/改错该给的骨架没给</b>。<code>_shape</code> 原来把题面里所有数字都当参数比对，条目编号「1）2）3）」、
备注里的「0非会员」「8.5折」一起参与，于是跟本题同源的示例被判成「参数不一致」而不注入骨架。
改成只认带量词/单位的数字（<code>6 个</code>、<code>2kg</code>、<code>8 元</code>），并给「从低到高 / 从高到低」补方向同义词归一。
复习题四因此算出 22.10 与参考答案一致（修复前 <code>ceil</code> 用在了金额上，算成 27.00）。<br>
② <b>判分锚点被注入预算挤掉</b>。相近题只注入前 2 条，带样例的条目排第 3 就永远用不上；现在锚点独立按全库查
top 6，且优先挑<b>带期望输出</b>的条目——库里 19 条只有输入、4 条带期望输出，混在一起按分数选会挑到「能喂但判不了」的那条。
复习题三因此从「未比对」变成「运行输出与参考答案一致」。<br>
③ <b>综合题写到一半被截断</b>。更早两轮（<code>forms_v2</code>、<code>forms_final</code>）综合题都因生成上限不够而
断在半截花括号里，报 <code>fatal error C1075</code>；把上限按题面要求条数放大后，连续两轮都能编译并跑完。
这轮它还新增报出两条真问题（上表「修复前」漏项 0 条、「修复后」2 条）：<code>rand()</code> 没配 <code>srand()</code>
初始化、题面 3 处操作只调了 2 次输出函数——这两条是同一批补上的语义检测开始生效，不是变差了。</div>
<div class="note"><b>复习题一/二这轮被判「输出不一致」不是修坏的</b>：这次是模型自己写错——
题一在 <code>scanf_s</code> 读 <code>n</code> 之前就用 <code>if (n &lt;= 0)</code> 判断，判的是未初始化变量，
程序直接走「人数输入错误！」分支，于是编译器警告、运行输出比对、骨架被改写三条一起报出来。
工具的职责是把这类错误拦住，不是保证模型每次写对；能同时报出这三条，正是验收层该有的表现。</div>


<h2>4　变体题：工具没见过的 6 道题</h2>
<p>先确认这批新题的<b>参考答案</b>本身站得住（用工具自己的编译+运行链路跑）：</p>
%s
<p>再把题面交给工具生成（此时这 6 道题<b>不在题库里</b>，没有任何样例锚点）：</p>
%s
<div class="note">题型判定 6/6 全对：两道带空位的判成填空、两道「找出全部错误并改正」的判成改错、两道编程题判成常规；四道填空/改错全部自动带上末尾说明注释。
<b>t6 第一次跑显示「没跑完」</b>不是程序死循环，而是它需要键盘输入、当时没有样例可喂——补上样例后同一道题立刻变成「跑通 + 输出一致」，见第 6 节。</div>

<h2>5　反向验证：把没动过的卷面原码当答案交上去</h2>
%s
<p>这一组是专门验「错答案会不会被放过」：填空题的空位没填，cl 直接报 <code>C2065 未声明的标识符</code>，同时形态检查报「还有没填完的空位」；改错题的原码没改，编译器抓到「格式串和参数类型不匹配」（<code>%%d</code> 配 <code>double</code>），形态检查抓到「条件判断里把 == 写成了 =」和「末尾缺少改错说明注释块」。<b>四道全部被抓住，没有一道被误判成通过。</b></p>

<h2>6　A/B：把样例补进题库前后差在哪</h2>
%s
<div class="note">结论：<b>「输出对不对」这条判定完全依赖题库条目里的 <code>input</code>/<code>expected</code> 字段</b>。补样例后 t8-fix 立刻被判「运行输出和参考答案不一致」（对不上的行：120，模型算成了 24 即 4!，正是漏改循环边界的结果）；把条目撤掉，同一道题回到「未比对」，不会凭空报错。也就是说新题要拿到判分能力，得先按第 2 节的方式把样例录进 <code>bank\\bank.jsonl</code>（本次 A/B 用的临时条目已自动还原，工具数据没被改动）。</div>

<h2>7　截图证据</h2>
%s

<h2>8　结论</h2>
<ul>
<li><b>判题型</b>：11/11 全对（复习题 5 + 变体 6），含「只给卷面代码、题面没写题型」也能靠空位和「改错」字样判出来。</li>
<li><b>末尾说明注释</b>：填空/改错 8 道全部带上，其中模型自己一次都没写，全是后端按卷面差异补的；填空五个空抠出 <code>n&lt;=0 / ++i / &amp;score / ++high_cnt / high_cnt</code> 全对，改错只列真实改动、不把挪花括号算成一处。</li>
<li><b>运行验收</b>：复习题里 2 道算错、1 道编译不过全被抓出；变体题的 4 道「没改干净/没填完」原码全部被点名。<b>改动前这些一律显示「编译通过」</b>——这是这轮改造最实质的收益。</li>
<li><b>回归</b>：204 条断言全绿，既有 157 条一条没坏。</li>
</ul>

<h2>9　遗留与边界（需要你决定）</h2>
<ul>
<li><b>判分能力靠题库</b>：没录样例的题只能验「形」（编译、跑完、末尾注释），验不了「值」。要不要把整份复习题/往年卷都补上样例，是个录入工作量的问题。</li>
<li><b>0.5B 不肯原样保留卷面</b>：填空/改错它都会顺手重排大括号和注释，所以「题目给的代码被改写了」「原题的注释被改动或删除了」会频繁出现。这是真扣分点，但报得偏多，可以把阈值放宽或降级成提示。</li>
<li><b>说明注释只有「改了什么」</b>：「为什么」得自己填——注释里已经写明这点，不假装是模型推出来的。</li>
<li><b>综合题（结构体 + 菜单）没法预先造样例</b>：菜单选项文案由模型自己定，硬造只会造成假「死循环」报警，所以 t5 故意留空。</li>
<li><b>冒泡排序那种四字词面</b>检索命中不到自己的题库条目（命中的是 L08-2），题面写长一点就正常。</li>
<li><b>浮窗工具条（本轮已修，见图 8）</b>：C 文件下原来会把「网页风格」四选一和「预览结果」一起显示出来，现在按绑定文件的语言显隐，只留「截屏识别」（卷面常是文档/截图，C 题也要用）；C↔网页来回换绑也不会打乱按钮顺序。<code>使用说明.md</code> 里那句过期描述同步更正。</li>
</ul>

<p style="color:#666;font-size:12px;margin-top:26px">附：本报告数据文件 <code>exam_forms_http.json</code>、<code>variants_answer_run.json</code>、<code>reverse_check.json</code>、<code>bank_anchor_ab.json</code>、<code>regression_run.txt</code> 与本报告同目录；测试脚本在 <code>tools\\archive\\2026-12-20_题型与运行验收\\http_exam_test.py</code>、<code>tools\\archive\\2026-12-20_题型与运行验收\\try_reverse_check.py</code>、<code>tools\\archive\\2026-12-20_题型与运行验收\\try_bank_anchor_ab.py</code>、<code>tools\\archive\\2026-12-20_题型与运行验收\\validate_variant_answers.py</code>。</p>
</body></html>
""" % (time.strftime("%Y-%m-%d %H:%M"),
       table(HEAD, result_rows(forms)),
       table(["题目", "判成题型", "参考答案 编译/运行", "生成答案 编译/运行", "两边输出", "期望比对", "生成答案漏项"], ref_rows),
       table(["题目", "判成题型", "修复前 编译/运行/期望", "修复后 编译/运行/期望", "修复后仍报的漏项"], retest_rows),
       table(["参考答案", "编译", "运行", "喂的输入", "真实输出（末行）"], ans_rows),
       table(HEAD, result_rows(variants)),
       table(["题目", "判成题型", "编译", "运行", "被点名的漏项"], rev_rows),
       table(["场景", "题目", "验收锚点", "期望输出", "运行", "漏项"], ab_rows),
       figs)

out = os.path.join(RPT, "题型与运行验收测试报告.html")
io.open(out, "w", encoding="utf-8").write(html)
print("报告已生成:", out, len(html), "字符")
