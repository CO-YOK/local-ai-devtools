# -*- coding: utf-8 -*-
"""提示注入 / 静态验收 / 代码块提取 / 生成刹车 的离线回归测试（不加载模型，秒级跑完）。
    ai\\py312\\python.exe test_prompt.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as sv  # server 统一设置输出编码
import industry_templates as ind
import site_template as st

T1 = ("1. 使用正确的 HTML5 文档结构；\n2. 页面中有一个 200×200 的红色方块，水平居中；\n"
      "3. 鼠标移到方块上时背景变成蓝色（用 CSS 实现）。")
T2 = ("1. 页面中有一个按钮和一段文字“欢迎”；\n2. 点击按钮后，文字变成“你点击了按钮”；\n"
      "3. 再次点击恢复为“欢迎”（用 JavaScript 实现）。")
T3 = ("1. 使用正确的 HTML5 文档结构；\n2. 页面顶部有导航栏，包含三个链接，当前项高亮；\n"
      "3. 正文有一个三行两列的表格，隔行变色；\n"
      "4. 底部有一个按钮“切换主题”，点击后页面背景在深色和浅色之间切换（用 JavaScript 实现）。")
T4 = ("1. 新建 HTML5 基础结构文件；\n2. 网页标题显示为“我的第一个网页”；\n"
      "3. 页面正文中有一个一级标题；\n4. 页面正文中有一段文字。")
C1 = "打印 5 行直角三角形，行数从键盘读"
C3 = "求 1!+2!+…+10! 的和并输出"

GOOD_WEB = """<style>
.nav a.active { color: #fff; }
tbody tr:nth-child(even) { background: #eee; }
.dark-theme { background: #222; }
.light-theme { background: #fff; }
</style>
<!-- 导航区 -->
<nav class="nav"><a href="#" class="active">首页</a><a href="#">关于</a></nav>
<!-- 表格区 -->
<table><tbody><tr><td>a</td><td>b</td></tr></tbody></table>
<button onclick="t()">切换主题</button>
<script>function t(){document.body.classList.toggle('dark-theme');}</script>
</html>"""
BAD_WEB = """<style>.active { color: #fff; }</style>
<div class="nav"><a href="#">首页</a></div>
<table><tbody><tr><td>a</td></tr></tbody></table>
<button onclick="t()">切换主题</button>
<script>function t(){document.body.classList.toggle('dark-theme');}</script>
</html>"""
GOOD_C = ('#include <stdio.h>\nint main(void){int n;scanf_s("%d",&n);'
          'for(int i=1;i<=n;i++){for(int j=1;j<=i;j++)printf("* ");}return 0;}')
BAD_C = ('#include <stdio.h>\nint main(void){int n;scanf_s("%d",&n);'
         'for(int i=1;i<=n;i++){for(int j=1;j<=i;j++)printf("%c ", j);}}')

nfail = 0


def eq(name, got, want):
    global nfail
    ok = got == want
    if not ok:
        nfail += 1
    print(("PASS " if ok else "FAIL ") + name, "|", repr(got)[:150], ("" if ok else "期望 " + repr(want)[:150]))
    return ok


def has(name, cond, extra=""):
    global nfail
    if not cond:
        nfail += 1
    print(("PASS " if cond else "FAIL ") + name, extra)
    return cond


print("--- 写法提示注入 ---")
eq("T1 提示 3 条(居中/悬停/方块)", len(sv.topic_hints("web", T1)), 3)
eq("T2 提示 2 条(状态切换/点击)", len(sv.topic_hints("web", T2)), 2)
eq("T3 提示封顶 4 条", len(sv.topic_hints("web", T3)), 4)
eq("T4 纯 HTML 不塞 CSS 提示", sv.topic_hints("plain", T4), [])
eq("C1 图形提示 2 条", len(sv.topic_hints("c", C1)), 2)
eq("C3 累乘提示 1 条", len(sv.topic_hints("c", C3)), 1)

print("--- 静态验收 ---")
eq("正确网页无漏项", sv.check_code("web", T3, GOOD_WEB), [])
m = sv.check_code("web", T3, BAD_WEB)
has("漏项抓到隔行/高亮挂载/切换类未定义", len(m) >= 3 and any("nth-child" in x for x in m)
    and any("dark-theme" in x for x in m))
eq("正确 C 无漏项", sv.check_code("c", C1, GOOD_C), [])
eq("%c 打印编号被抓", sv.check_code("c", C1, BAD_C), ["%c 打印编号会变乱码，应打印 '*'"])
eq("非图形题不查 %c", sv.check_code("c", "输入一个整数判断奇偶", 'scanf_s("%d",&n);printf("%c", n);'), [])
has("方块题出现 border-radius 被抓", any("圆" in x for x in sv.check_code("web", T1, '<style>.b{border-radius:50%}</style><div class="b"></div>')))
has("没写 scanf_s 被抓", any("scanf_s" in x for x in sv.check_code("c", C1, GOOD_C.replace("scanf_s", "scanf"))))
eq("缺一级标题和段落被抓", sv.check_code("web", T4, "<html><head><title>x</title></head><body>空</body></html>"),
   ["一级标题 <h1>", "段落 <p>"])
eq("标题段落齐全不误报", sv.check_code("web", T4,
   '<html><head><title>我的第一个网页</title></head><body><h1>你好，网页！</h1><p>这是一段测试文字。</p></body></html>'), [])

print("--- 代码块提取 ---")
eq("完整带围栏", sv.extract_code("说明\n```html\n<html></html>\n```\n完毕"), "<html></html>")
eq("提前停只剩半截围栏", sv.extract_code("```html\n<html></html>\n``"), "<html></html>")
eq("截断且无收尾围栏", sv.extract_code("```html\n<html><body>xx"), "<html><body>xx")
eq("散文+开围栏", sv.extract_code("下面是代码：\n```html\n<html><body>"), "<html><body>")
eq("模型没打围栏", sv.extract_code("<html></html>"), "<html></html>")


class FakeTok:
    def __init__(self, text):
        self.text = text

    def decode(self, ids):
        return self.text


def run_stop(text, calls, html=True):
    st = sv._Stop(FakeTok(text), html=html)
    return [bool(st([[0] * 64])) for _ in range(calls)]


print("--- 生成刹车 ---")
has("网页出现完整 </html> 就停", run_stop("<html><body>x</html>后面还在刷废话", 16)[7])
has("半截 </html 不停(否则会切在标签中间)", not any(run_stop("<html><body>x</html", 16)))
has("大写 </HTML> 也认", run_stop("<html>x</HTML>", 16)[7])
has("同一行刷 15 次判为死循环", run_stop("\n".join(["document.body.style.color = '#333';"] * 15), 16)[7])
has("正常表格 4 行不误停", not any(run_stop("\n".join(["<tr><td>a</td></tr>"] * 4), 16)))
has("没写完不提前停", not any(run_stop("<html><body>还在写", 16)))
has("C 模式不看 </html>", not any(run_stop("int main(void){return 0;} </html>", 16, html=False)))
has("C 模式仍防刷屏", run_stop("\n".join(['printf("* ");'] * 15), 16, html=False)[7])
import re as _re
eq("收尾标签之后的残留被剪掉",
   _re.sub(r"(</\s*html\s*>).*$", r"\1", "<html></html>\n```\n好的，希望有帮助", flags=_re.I | _re.S),
   "<html></html>")

print("--- head/body 结构兜底 ---")
BAD_HEAD = ('<html>\n<head>\n<meta charset="UTF-8">\n<title>T</title>\n<h1>你好</h1>\n<p>一段</p>\n'
            '</head>\n<body>\n</body>\n</html>')
fixed = sv.fix_head_body(BAD_HEAD)
has("正文标签被搬出 head", "<head>" in fixed and "<h1>" not in fixed.split("</head>")[0]
    and "<h1>" in fixed.split("<body>")[1])
NESTED = '<html>\n<head>\n<div class="a"><div class="b">x</div></div>\n</head>\n<body></body>\n</html>'
has("同名标签嵌套时不乱搬", sv.fix_head_body(NESTED) == NESTED)
has("head 里的合法标签不动",
   sv.fix_head_body('<html>\n<head>\n<meta charset="UTF-8">\n<title>T</title>\n<style>a{}</style>\n'
                    '</head>\n<body><p>x</p></body>\n</html>') ==
   '<html>\n<head>\n<meta charset="UTF-8">\n<title>T</title>\n<style>a{}</style>\n'
   '</head>\n<body><p>x</p></body>\n</html>')

print("--- 外链契约：锚点 / 承载元素 / 钩子数量 ---")
CT = ("1. 页面顶部导航栏三个链接，当前项高亮；\n2. 正文一个 200×200 红色方块，水平居中；\n"
      "3. 鼠标移到方块上背景变蓝；\n4. 底部按钮“切换主题”，点击后深浅切换。")
C_FULL = ('<html><body><nav><a class="active" href="#">首页</a><a href="#">关于</a></nav>'
          '<div class="square"></div><button id="t">切换主题</button></body></html>')
C_NOBOX = ('<html><body><nav><a href="#">首页</a></nav>'
           '<div class="card"><h2>欢迎</h2></div><button id="t">切换主题</button></body></html>')
C_BARE = '<html><body><p>随便</p></body></html>'
C_ANCH = C_FULL.replace('<div class="square">', '<!-- 2.方块 → style.css .square -->\n<div class="square">')
amiss, aplan = sv.check_anchors(CT, C_ANCH)
has("锚点齐全时只点缺的那几条", len(amiss) <= 3 and any("第 1 条" in x for x in amiss))
has("锚点派生清单", aplan.get("style.css") and aplan.get("app.js"), str(aplan))
noanch = sv.check_carriers(CT, C_NOBOX) + sv.check_hooks(CT, C_NOBOX)
has("没锚点时不刷锚点噪音", not any("没有锚点" in x for x in noanch) and len(noanch) >= 1, str(noanch))
has("方块整条丢了能被钩子数抓到", bool(sv.check_hooks(CT, C_NOBOX)), str(sv.check_hooks(CT, C_NOBOX)))
eq("承载齐全不误报", sv.check_carriers(CT, C_FULL) + sv.check_hooks(CT, C_FULL), [])
has("光秃页面点名标签级漏项", any("导航" in x for x in sv.check_carriers(CT, C_BARE))
    and any("按钮" in x for x in sv.check_carriers(CT, C_BARE)))
has("钩子抽取不被无空格 HTML 骗到", len(sv.check_hooks(CT, C_NOBOX)) == 1, str(sv.check_hooks(CT, C_NOBOX)))
eq("无编号题面不查", sv.check_anchors("随便一句话", C_FULL), ([], {}))

print("--- 运行时配置 ---")
has("没配置时默认 0.5B + cpu", sv._DEFAULT_RUNTIME["device"] == "cpu"
    and sv._DEFAULT_RUNTIME["model_dir"].endswith("model"))
has("runtime_config.json 说了算", sv.RUNTIME["device"] == sv.read_runtime()["device"]
    and sv.RUNTIME["python"] == sv.read_runtime()["python"])
has("health 里有模型名", bool(sv.AI["model"] or sv.RUNTIME["name"]))

print("--- 确定性后处理三刀 ---")
TB1 = "1. 页面中有一个 200×200 的红色方块，水平居中；2. 鼠标移到方块上时背景变成蓝色。"
CB1 = ('<html><head><style>.box { width:200px; height:200px; background:red; border-radius: 50%; }\n'
       '.box:hover { background:blue; }</style></head><body><div class="box"></div></body></html>')
hb = sv.post_web("web", CB1, TB1)
has("方块题的 border-radius:50% 被删掉", "border-radius" not in hb and ":hover" in hb)
CIRC = ('<html><head><style>.avatar { width:60px; border-radius: 50%; }</style></head>'
        '<body><div class="avatar"></div></body></html>')
has("非方块题的圆角不动", "border-radius" in sv.post_web("web", CIRC, "1. 页面有一个圆形头像"))

TB2 = "1. 页面有按钮切换主题，点击后背景在深色和浅色之间切换。"
CB2 = ('<html><head><style>body { background:#fff; }</style></head><body><button onclick="t()">切换主题</button>'
       '<script>function t(){document.body.classList.toggle("dark-theme");}</script></body></html>')
hb = sv.post_web("web", CB2, TB2)
has("切换类名补了真规则", ".dark-theme" in hb and "后端补的" in hb)
eq("补完不再报这条漏项", [m for m in sv.check_code("web", TB2, hb) if "dark-theme" in m], [])
eq("再跑一次不重复补", sv.post_web("web", hb, TB2), hb)

TB3 = "1. 页面顶部有导航栏，三个链接，当前项高亮；2. 底部有页脚。"
CB3 = ('<html><head><style>.active { color:#fff; } nav ul { display:flex; }</style></head><body>'
       '<nav><ul><li><a href="#">首页</a></li><li><a href="#">课程</a></li></ul></nav>'
       '<footer>页脚</footer></body></html>')
hb = sv.post_web("web", CB3, TB3)
has("active 挂到导航第一个链接", '<a href="#" class="active">' in hb)
eq("挂上后不再报这条漏项", [m for m in sv.check_code("web", TB3, hb) if "active" in m], [])
HASACT = CB3.replace('<a href="#">首页</a>', '<a class="active" href="#">首页</a>')
eq("本来挂了 active 就不动", sv.post_web("web", HASACT, TB3), HASACT)
eq("题面没要高亮就不动", sv.post_web("web", CB3, "1. 页面有导航栏和页脚"), CB3)

print("--- 本地图片素材 ---")
ASSETS = sv.clean_assets([
    {"path": "images/banner.jpg", "w": 1920, "h": 760, "bytes": 100},
    {"path": "images/logo.png", "w": 300, "h": 120, "bytes": 50},
    {"path": "../secret.png"}, {"path": "C:/secret.png"}, {"path": "notes.txt"},
    {"path": "./images/banner.jpg"},
])
eq("素材清单只收安全相对路径且去重",
   [a["path"] for a in ASSETS], ["images/banner.jpg", "images/logo.png"])
IMG_IN = ('<img src="path/to/logo.png" alt="x"><img src="https://x/y.png">'
          '<img src="images/missing.jpg"><div style="background:url(./images/banner.jpg)"></div>')
IMG_OUT = sv.post_web("web", IMG_IN, "页面要有图片和LOGO", ASSETS)
has("清单里真实存在的图保留并按文件名归一", 'src="images/logo.png"' in IMG_OUT)
has("不存在的图和远程图换占位块", IMG_OUT.count("imgph") == 2 and "https://" not in IMG_OUT)
has("CSS 本地图地址也归一", "url(images/banner.jpg)" in IMG_OUT)
eq("没有素材清单时旧行为不变", sv.post_web("web", '<img src="images/a.jpg">').count("imgph"), 1)
has("素材清单真的注入提示词（不是只做后处理）",
    "images/banner.jpg (1920x760)" in sv.assets_block(ASSETS))

print("--- Vue 3 硬契约 ---")
V3_TOPIC = "用 Vue 3 实现双大括号、v-bind、v-on、v-if、v-show、v-for、计算属性和监听器"
V3_GOOD = ('<script src="./assets/vue3.js"></script><div id="app">{{ company }}'
           '<img :src="logo"><button @click="n++">点</button>'
           '<p v-if="show">A</p><p v-show="show">B</p><li v-for="r in rows">{{ r }}</li></div>'
           '<script>Vue.createApp({data(){return {company:"A"}},computed:{x(){return 1}},'
           'watch:{company(){}}}).mount("#app")</script>')
V3_BAD = ('<div id="app"><script src="https://cdn.example/vue.js"></script>'
          '<script>new Vue({el:"#app",data:{}})</script>')
eq("Vue 3 正确写法不报契约漏项", [m for m in sv.check_vue_contract("web", V3_TOPIC, V3_GOOD)
                              if "Vue 3" in m], [])
V3_MISS = sv.check_vue_contract("web", V3_TOPIC, V3_BAD)
has("Vue 3 错用 Vue 2/CDN 会被点名", any("Vue 3 题必须" in m for m in V3_MISS))
has("Vue 3 缺指定指令会被点名", any("双大括号" in m for m in V3_MISS)
    and any("计算属性" in m for m in V3_MISS) and any("监听器" in m for m in V3_MISS))
eq("Vue 2 规则不误伤 Vue 3 题", [m for m in sv.check_vue_contract("web", V3_TOPIC, V3_GOOD)
                             if "Vue 2" in m or "Vue 2.7" in m], [])

print("--- 预览图片白名单 ---")
try:
    import base64 as _b64
    _asset = {"path": "images/a b&c.png", "data": _b64.b64encode(b"fake").decode()}
    sv.take_preview_assets({"assets": [_asset]})
    _p = sv.rewrite_preview_assets('<img src="./images/a b&c.png"><div style="background:url(images/a b&c.png)"></div>')
    has("预览图片路径改成内存资产地址", "/preview-assets/images/a%20b%26c.png" in _p)
    sv.take_preview_assets({"assets": []})
    eq("重新上传空清单会清空旧图", len(sv.PREVIEW_ASSETS), 0)
finally:
    sv.PREVIEW_ASSETS.clear()

print("--- 漏项自动补一轮 ---")
B1 = {"ok": True, "misses": ["隔行变色 nth-child"], "adds": {"隔行变色 nth-child": "- 表格隔行变色"},
      "latency_s": 20, "truncated": False}
has("有写法才拼第二轮题面", "补做" in sv.retry_text("题面", B1))
eq("没写法不重跑", sv.retry_text("x", {"ok": True, "misses": ["某条没写法的漏项"], "adds": {}}), "")
eq("失败结果不重跑", sv.retry_text("x", {"ok": False, "misses": []}), "")
b2 = dict(B1, misses=[], latency_s=25)
w = sv.pick_round(dict(B1), b2)
has("漏项更少取第二轮", w is b2 and w["retry"]["took"] == 2)
eq("耗时按两轮之和报", w["latency_s"], 45)
b3 = dict(B1, misses=["隔行变色 nth-child", "导航 <nav>"], latency_s=25)
w2 = sv.pick_round(dict(B1), b3)
has("第二轮更差则保留第一轮", w2 is not b3 and w2["retry"]["took"] == 1)
sv.CANCEL["on"] = True
eq("取消后不再补第二轮", sv.retry_text("x", dict(B1)), "")
sv.CANCEL["on"] = False

print("--- 编译报错原文进补跑提示 ---")
ERRM = "编译不过：第12行 error C2065: 'x': undeclared identifier"
ERRB = {"ok": True, "misses": [ERRM], "adds": {ERRM: "- 上一版编译不过（第12行 error C2065: 'x': undeclared identifier）：照这条报错改"},
        "compile": {"state": "error", "errors": [
            r"C:\tmp\prog.c(12): error C2065: 'x': undeclared identifier",
            r"C:\tmp\prog.c(15): error C2143: syntax error: missing ';'"], "warnings": []}}
rt = sv.retry_text("题面", ERRB)
has("补跑提示带报错原文", "第15行 error C2143" in rt and "第12行 error C2065" in rt, rt)
eq("补跑提示不出现临时目录路径", "C:\\tmp" in rt, False)
eq("第一条报错不重复列", rt.count("第12行 error C2065"), 1)
eq("列表项不叠双破折号", "- - " in rt, False)
LNKM = "生成警告：调用了一个没定义的函数（链接失败），要么补上函数体要么别调"
LNK = dict(ERRB, misses=[LNKM], adds={}, compile={"state": "error", "errors": [
    r"C:\tmp\prog.c(3): error LNK2019: unresolved external symbol foo"], "warnings": []})
has("链接失败也带报错原文", "第3行 error LNK2019" in sv.retry_text("题面", LNK))

print("--- 问答模式（题面以 ？ 开头）---")
eq("qa 提示词与上限就位", ("qa" in sv.PROMPTS, sv.MAX_NEW["qa"]), (True, 600))
QA = "太阳系有八颗行星：水星、金星、地球、火星、木星、土星、天王星、海王星。"
bq = sv.finish("qa", "？太阳系的行星名字都是什么", QA, 1.4, False, [], False, None, 1, False)
eq("答案原样返回", bq["code"], QA)
eq("问答不跑代码验收", (bq["misses"], bq["plan"], bq["compile"]["state"]), ([], {}, "skip"))
eq("没漏项就不会白花一轮", sv.retry_text("q", bq), "")
FENCED = "例子 " + "```" + "c\nint a = 1;\n```" + " 就这些"
eq("答案里的围栏不被剥掉", sv.finish("qa", "q", FENCED, 1, False, [])["code"], FENCED)
eq("空回复仍算失败", sv.finish("qa", "q", "   ", 1, False, [])["ok"], False)
eq("截断标记仍透传", sv.finish("qa", "q", "半句话", 1, True, [])["truncated"], True)
eq("qa 走非网页路径不补样式", sv.extract_code(QA), QA)

print("--- 知识库 / 题库：统一接入契约 ---")
rt = sv.retrieval
eq("retrieval 模块可用", rt is not None, True)
has("中文取二元组", "太阳" in rt.tokenize("太阳系的行星"))
has("英文标识符整词保留", "scanf_s" in rt.tokenize("scanf_s 和 scanf"))
has("下划线词再拆一层", "scanf" in rt.tokenize("scanf_s"))
eq("空串安全", rt.tokenize(""), [])

ALL = rt.load()
has("读到条目了", len(ALL) >= 20)
eq("所有源的条目字段集合完全一致", sorted({tuple(sorted(e.keys())) for e in ALL}),
   [tuple(sorted(rt.ENTRY_KEYS))])
has("内部字段不外泄（_toks 不进响应）", all("_toks" not in e for e in ALL))
has("use 一律是列表", all(isinstance(e["use"], list) for e in ALL))
has("points 一律是列表", all(isinstance(e["points"], list) for e in ALL))
has("score 一律是数字", all(isinstance(e["score"], (int, float)) for e in ALL))
has("source 都在注册表里", all(e["source"] in {x["name"] for x in rt.SOURCES} for e in ALL))

qa_hits = rt.search("？scanf 和 scanf_s 有什么区别", use="qa")
has("问答只拿到 use=qa 的条目", qa_hits and all("qa" in h["use"] for h in qa_hits))
has("问答命中 scanf 条目", qa_hits and "scanf_s" in qa_hits[0]["title"])
eq("无关问题不注入（宁缺毋滥）", rt.search("？太阳系的行星名字都是什么", use="qa"), [])
eq("空查询不炸", rt.search("", use="qa"), [])
code_hits = rt.search("读入 10 个整数，输出最大值、最小值和平均值，然后升序排序输出。",
                      use="code", kind="c")
has("出码只拿到 use=code 且 kind 对得上",
   code_hits and all("code" in h["use"] and h["kind"] == "c" for h in code_hits))
eq("kind 过滤挡住跨类误注", rt.search("页面有一个红色方块悬停变色", use="code", kind="c"), [])
has("网页题能命中 web 类条目",
   rt.search("200×200 红色方块居中，鼠标悬停变蓝，按钮切换深浅色", use="code", kind="web") != [])
eq("按源名单独取数（注册表驱动）", sorted({h["source"] for h in rt.search("scanf_s", source="kb")}),
   ["kb"])
eq("kb_search / bank_search 旧名字仍可用",
   [len(rt.kb_search("？scanf 和 scanf_s 有什么区别")) > 0,
    len(rt.bank_search("读入10个整数输出最大值最小值平均并排序", kind="c")) > 0], [True, True])

# 预算：整条取舍，绝不给半截（截断过的骨架实测会让模型抄出未声明的变量）
for h in rt.search("读入 8 个整数，输出最大值、最小值和平均值，然后按降序排序输出。",
                   use="code", kind="c", budget=120):
    eq("装不下时 ref 整段不给", h["ref"], "")
    has("要点仍然保留", len(h["points"]) > 0)
eq("budget=0 等于不注入", rt.search("读入10个整数输出最大值", use="code", kind="c", budget=0), [])
has("正常预算下 ref 是完整的（不带省略号）",
   all("…" not in h["ref"] for h in rt.search("读入 10 个整数，输出最大值、最小值和平均值，然后升序排序输出。",
                                             use="code", kind="c")))

BARE_CRT = re.compile(r"(?<![A-Za-z0-9_])(scanf|fopen|gets|strcpy|strcat|sprintf|itoa)\s*\(")
eq("ref 与要点里不带裸不安全函数调用",
   [h["id"] for h in rt.load_bank()
    if BARE_CRT.search((h.get("ref") or "") + " " + " ".join(h.get("points") or []))], [])
has("scanf_s 带 %c、%s 的骨架要留提醒",
   all("缓冲区大小" in (h.get("ref") or "")
       for h in rt.load_bank() if re.search(r"scanf_s\(\s*\"[^\"]*%[cs]", h.get("ref") or "")))

qa_refs = sv.collect_refs("qa", "？scanf 和 scanf_s 有什么区别")
has("问答 collect_refs 只出知识库条目", qa_refs and all(h["source"] == "kb" for h in qa_refs))
has("问答引用数量遵守上限", len(qa_refs) <= 3)
eq("出码 collect_refs 只出题库条目",
   [h["source"] for h in sv.collect_refs("c", "读入10个整数输出最大值最小值平均并排序")], ["bank"])
eq("js 模式按 web 一组检索（样式脚本要求写在同一道题面里）",
   [h["source"] + h["kind"] for h in sv.collect_refs("js", "200×200 红色方块，鼠标悬停变蓝，按钮切换深浅色主题")],
   ["bankweb"])
ref_token = sv.REFS.set(False)
eq("开关关掉 → 一条都不注入", sv.collect_refs("c", "读入10个整数输出最大值最小值平均并排序"), [])
sv.REFS.reset(ref_token)
kb_txt, bank_txt = sv.refs_block(sv.collect_refs("qa", "？scanf 和 scanf_s 有什么区别"), "qa")
has("问答注入块有资料抬头", kb_txt.startswith("\n\n可参考的资料"))
eq("问答注入块不带相近题段", bank_txt, "")
_, b2 = sv.refs_block([{"id": "x1", "source": "bank", "kind": "c", "topic": "T",
                        "ref": "int a;", "points": ["漏了 return 0"], "score": 0.5}], "c")
has("C 注入块给参考写法", "参考写法" in b2)
has("给了骨架就要禁止照抄标识符", "不要照抄示例的标识符" in b2)
SIM = [{"id": "c10-5", "source": "bank", "kind": "c", "topic": "读入 10 个整数，升序排序输出。",
        "ref": "int a[10];", "points": ["整数除会截断小数"], "score": 0.44}]
_, s_off = sv.refs_block(SIM, "c", "读入 8 个整数，按降序排序输出。")
has("数字或方向不一致 → 不给骨架", "int a[10]" not in s_off and "不一样" in s_off)
has("不给骨架时要点仍然给", "整数除会截断小数" in s_off)
eq("不给骨架就不加禁止照抄警告", "不要照抄示例的标识符" in s_off, False)
_, s_on = sv.refs_block(SIM, "c", "读入 10 个整数，升序排序输出。")
has("参数一致 → 照常给骨架", "int a[10]" in s_on and "不要照抄示例的标识符" in s_on)
eq("_shape 抽数字与排序方向", sv._shape("8 个整数，按降序排序"), ({"8"}, {"desc"}))
eq("_shape 没数字时不误判", sv._shape("统计元音字母个数"), (set(), set()))
_, b3 = sv.refs_block([{"id": "x1", "source": "bank", "kind": "web", "topic": "T",
                        "ref": "<html>整页代码</html>", "points": ["别写 border-radius"], "score": 0.5}], "web")
has("网页注入块也给参考骨架", "<html>整页代码" in b3 and "别写 border-radius" in b3)
has("网页骨架同样禁止照抄标识符", "不要照抄示例的标识符" in b3)
_, b3b = sv.refs_block([{"id": "x2", "source": "bank", "kind": "web", "topic": "读入 10 个数",
                         "ref": "<html>整页代码</html>", "points": ["要点"], "score": 0.5}],
                       "web", "读入 8 个数")
has("参数对不上就不给网页骨架", "<html>整页代码" not in b3b and "不一样" in b3b)
eq("没命中就不加字", sv.refs_block([], "c"), ("", ""))
eq("传了旧形状也不炸", sv.refs_block({}, "c"), ("", ""))
b4 = sv.finish("c", "题面", "```c\nint main(void){return 0;}\n```", 1, False, [],
               refs=[{"id": "x1", "source": "bank", "title": "T"}])
eq("命中条目随响应回给浮窗", [h["id"] for h in b4["refs"]], ["x1"])
b5 = sv.finish("qa", "问题", "答案", 1, False, [], refs=[{"source": "kb", "title": "T"}])
eq("问答响应也带 refs 列表", b5["refs"][0]["title"], "T")
b6 = sv.finish("c", "题面", "```c\nint main(void){return 0;}\n```", 1, False, [])
eq("没传 refs 时是空列表而不是缺键", b6["refs"], [])

print("--- C / 网页问答领域路由 ---")
class _CaptureTokenizer:
    def apply_chat_template(self, messages, **kwargs):
        self.messages = messages
        return "\n".join(m["content"] for m in messages)

old_tok = sv.provider.tokenizer
try:
    capture = _CaptureTokenizer()
    sv.provider.tokenizer = capture
    prompt, _, refs_c = sv.build_prompt("qa", "【问答领域：C语言】\nscanf_s 的 %s 为什么要传长度？")
    has("C问答使用C教师提示", "C 语言老师" in capture.messages[0]["content"])
    has("C问答问题正文保留", "scanf_s 的 %s 为什么要传长度" in prompt)
    has("C问答能检索本地知识", any(h["source"] == "kb" for h in refs_c))
    prompt, _, refs_web = sv.build_prompt("qa", "【问答领域：网页】\nVue 2 的 v-if 和 v-show 有什么区别？")
    has("网页问答使用网页教师提示", "网页开发老师" in capture.messages[0]["content"])
    has("网页问答能检索Vue知识", any("Vue" in h["title"] for h in refs_web))
finally:
    sv.provider.tokenizer = old_tok


print("--- 图片策略：同目录真实图片保留 ---")
NAMES = {"images/banner1.jpg", "images/1.jpg", "style.css"}
IMG_CODE = ('<div><img src="images/banner1.jpg" alt="a"><img src="images/none.jpg">'
            '<img src="https://x.com/a.jpg"><img src="./images/1.jpg"></div>')
kept, dropped = sv.keep_local_images(IMG_CODE, NAMES)
has("同目录真实图片保留", 'src="images/banner1.jpg"' in kept and 'src="./images/1.jpg"' in kept)
has("清单里没有的换成占位块", "images/none.jpg" not in kept and kept.count("imgph") == 2)
eq("外链也换占位块", "https://x.com" in kept, False)
eq("被换掉的 src 记下来", sorted(dropped), ["https://x.com/a.jpg", "images/none.jpg"])
eq("没报清单时一律换占位块", sv.keep_local_images(IMG_CODE, None)[0].count("imgph"), 4)
eq("图片漏项点名文件名", sv.check_images(IMG_CODE, NAMES),
   ["图片 images/none.jpg 在同目录找不到（已换成占位块）"])
eq("没报清单就不查图片", sv.check_images(IMG_CODE, None), [])
eq("清单规范化（去 ./、转小写）", sorted(sv.clean_names(["./Images/A.JPG", "b.css"])),
   ["b.css", "images/a.jpg"])
eq("没报清单返回 None", sv.clean_names(None), None)
eq("超长名字丢掉", sv.clean_names(["x" * 300]), set())

print("--- 求和题警告（原来条件写反了） ---")
SUM_T = "求 1 到 10 的整数和并输出"
SUM_OK = ('#include <stdio.h>\nint main(void){int sum=0;for(int i=1;i<=10;i++)sum+=i;'
          'printf("%d",sum);return 0;}')
SUM_IN = ('#include <stdio.h>\nint main(void){int n,sum=0;scanf_s("%d",&n);'
          'for(int i=1;i<=n;i++)sum+=i;printf("%d",sum);return 0;}')
eq("没写 scanf 不报警告", [m for m in sv.check_code("c", SUM_T, SUM_OK) if "键盘输入" in m], [])
has("多写了 scanf 才报警告", any("键盘输入" in m for m in sv.check_code("c", SUM_T, SUM_IN)))
b_sum = sv.finish("c", SUM_T, "```c\n" + SUM_IN + "\n```", 1, False, [])
eq("求和警告只报一次（finish 里那份重复已删）",
   len([m for m in b_sum["misses"] if "键盘输入" in m]), 1)

print("--- Vue 2 四项验收 ---")
VUE_T = "使用 Vue 2 制作页面：双大括号数据绑定、指令、计算属性、监听器，引用本地运行库离线运行。"
VUE_OK = ('<script src="./assets/vue-2.7.16.min.js"></script>\n'
          '<div id="app"><p>{{ msg }}</p><button v-on:click="add">加一</button>'
          '<p v-if="show">条件</p><p>{{ total }}</p></div>\n'
          "<script>new Vue({el:'#app',data:{msg:'你好',n:1,show:true},"
          "computed:{total(){return this.n*2;}},watch:{n(v){console.log(v);}},"
          "methods:{add(){this.n++;}}})</script>")
eq("四项齐全无漏项",
   [m for m in sv.check_code("web", VUE_T, VUE_OK) if m.startswith("Vue") or "未声明" in m], [])
VUE_BAD = VUE_OK.replace("{{ total }}", "{{ total2 }}").replace("total(){return this.n*2;}", "")
has("模板用了未声明的标识符被抓",
    any("未声明的标识符 total2" in m for m in sv.check_code("web", VUE_T, VUE_BAD)))
VUE_NOCOMP = VUE_OK.replace("computed:{total(){return this.n*2;}},", "")
has("缺计算属性被抓", any("计算属性" in m for m in sv.check_code("web", VUE_T, VUE_NOCOMP)))
VUE_NOWATCH = VUE_OK.replace("watch:{n(v){console.log(v);}},", "")
has("缺监听器被抓", any("监听器" in m for m in sv.check_code("web", VUE_T, VUE_NOWATCH)))
VUE3_T = "使用 Vue 3 制作页面，双大括号数据绑定"
VUE3_CODE = ('<script src="./assets/vue3.js"></script><div id="app"><p>{{ count }}</p></div>'
             "<script>Vue.createApp({setup(){const count=Vue.ref(0);return{count;}}})"
             ".mount('#app');</script>")
eq("Vue 3 题不做 Vue 2 验收", [m for m in sv.check_code("web", VUE3_T, VUE3_CODE) if "Vue" in m], [])
eq("Vue 漏项都有补法", all(sv.miss_adds([m]).get(m) for m in sv.check_code("web", VUE_T, VUE_NOCOMP)),
   True)

print("--- 练习题1：门户首页验收 ---")
PORTAL_T = ("1. 页面居中；2. 导航栏五个链接均分宽度；3. “网站首页”是空链接；4. “公司简介”在新窗口打开；"
            "5. “联系我们”刷新当前页；6. 鼠标悬停时链接字体变蓝色；7. Banner 轮播图；"
            "8. 滚动文字；9. 底部有版权声明；10. 页面有表单元素；11. 图片全部正常显示。")
PORTAL_OK = """<style>
.wrap { width: 960px; margin: 0 auto; }
nav ul { display: flex; }
nav li { flex: 1; text-align: center; }
a:hover { color: blue; }
</style>
<!-- LOGO 区 -->
<div class="wrap"><img src="images/logo.jpg" alt="logo"></div>
<!-- 导航区 -->
<nav><ul>
<li><a href="#">网站首页</a></li>
<li><a href="gsjj.html" target="_blank">公司简介</a></li>
<li><a href="">联系我们</a></li>
</ul></nav>
<!-- 新闻栏 -->
<section class="news"><marquee>公告</marquee></section>
<!-- 内容栏 -->
<main><img id="banner" src="images/banner1.jpg">
<form><input type="text" name="q"><input type="submit" value="搜索"></form></main>
<!-- 版权声明 -->
<footer>版权所有 © 路通汽车公司</footer>
<script>var i = 0;
setInterval(function () { i = (i + 1) % 3;
document.getElementById('banner').src = 'images/banner' + (i + 1) + '.jpg'; }, 2000);</script>
</html>"""
eq("门户页齐全无漏项", sv.check_code("web", PORTAL_T, PORTAL_OK), [])
PORTAL_BAD = PORTAL_OK.replace(' target="_blank"', "").replace('<a href="">', '<a href="#">')
m2 = sv.check_code("web", PORTAL_T, PORTAL_BAD)
has("缺新窗口/刷新当前页被抓",
    any("新窗口" in x for x in m2) and any("刷新当前页" in x for x in m2), str(m2))
has("新漏项都有补法", all(sv.miss_adds([x]).get(x) for x in m2), str(m2))
has("题面五条以上时提示放开到 6 条", len(sv.topic_hints("web", PORTAL_T)) >= 5,
    str(len(sv.topic_hints("web", PORTAL_T))))

print("--- 动态漏项的补法 ---")
DYN = ["第 3 条要红色方块，但页面里没有承载元素",
       "第 2 条没有锚点注释（没留承载元素）：鼠标移到方块上",
       "第 4 条的 .square 没挂在标签上（缺 class）",
       "JS 取的 id=\"t\" 在页面里不存在",
       "HTML 的 JS 会切换 .dark-theme，但样式表里没有这条规则",
       "引用的 app.js 在同目录不存在",
       "题面有 4 条要样式/交互，页面里只有 1 个 class/id 可挂（每条要各留一个元素）",
       "模板里用了未声明的标识符 filterCars（Vue 渲染报错，整页空白）",
       "图片 images/none.jpg 在同目录找不到（已换成占位块）"]
adds = sv.miss_adds(DYN)
has("动态漏项全部有补法", all(adds.get(x) for x in DYN), str([x for x in DYN if not adds.get(x)]))
has("补法带上了具体名字", "filterCars" in adds[DYN[7]] and "images/none.jpg" in adds[DYN[8]])
eq("未知漏项仍返回空", sv.miss_adds(["某条没写法的漏项"]), {"某条没写法的漏项": ""})

print("--- 同目录清单：assets 下的运行库不再误报 ---")
VUE_REF = ('<script src="./assets/vue-2.7.16.min.js"></script>'
           '<link rel="stylesheet" href="style.css">')
eq("assets 下的运行库不再误报",
   sv.check_cross("web", VUE_REF, {"style.css": "a{}"},
                  {"style.css", "assets/vue-2.7.16.min.js"}), [])
has("真缺的文件照样报",
    any("app.js" in x for x in sv.check_cross("web", VUE_REF + '<script src="app.js"></script>',
                                              {"style.css": "a{}"},
                                              {"style.css", "assets/vue-2.7.16.min.js"})))
eq("没报清单时维持旧行为",
   bool(sv.check_cross("web", VUE_REF, {"style.css": "a{}"})), True)
eq("既没文件也没清单就不查", sv.check_cross("web", VUE_REF, {}, None), [])

print("--- 题库新条目 ---")
eq("js 模式命中数不变（新增条目不抢命中）",
   [h["source"] + h["kind"] for h in
    sv.collect_refs("js", "200×200 红色方块，鼠标悬停变蓝，按钮切换深浅色主题")], ["bankweb"])
portal_refs = sv.collect_refs("web", PORTAL_T)
has("门户题面能命中五段版式骨架", any(h["id"] == "web-portal-5block" for h in portal_refs),
    str([h["id"] for h in portal_refs]))
has("门户骨架真的给了参考写法",
    "参考写法" in sv.refs_block(portal_refs, "web", PORTAL_T)[1])
has("考纲页题面能命中 Vue 骨架",
    any(h["id"] == "web-vue2-exam" for h in sv.collect_refs("web", VUE_T)),
    str([h["id"] for h in sv.collect_refs("web", VUE_T)]))
eq("新条目字段齐全", sorted({tuple(sorted(h.keys())) for h in portal_refs}),
   [tuple(sorted(rt.ENTRY_KEYS))])

print("--- 题型维度：常规 / 填空 / 改错（夹具取自复习题.doc）---")
FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "fixtures", "exam-forms")


def fx(name, kind="topic"):
    p = os.path.join(FX, name, kind + ".txt")
    return open(p, encoding="utf-8").read() if os.path.isfile(p) else ""


FILL_T, FILL_S = fx("t1-fill"), fx("t1-fill", "src")
FIX_T, FIX_S = fx("t2-fix"), fx("t2-fix", "src")
FULL1, FULL2 = sv.with_src(FILL_T, FILL_S), sv.with_src(FIX_T, FIX_S)
eq("复习题一判成填空且空位 5 个",
   (sv.detect_form("c", FULL1), len(sv.FORM_BLANK.findall(sv.skeleton_of(FULL1)))), ("fill", 5))
eq("复习题二判成改错", sv.detect_form("c", FULL2), "fix")
eq("算法/应用/综合仍走常规",
   [sv.detect_form("c", fx(n)) for n in ("t3-sort", "t4-app", "t5-struct")],
   ["plain", "plain", "plain"])
eq("网页题不参与题型", sv.detect_form("web", FULL1), "plain")
eq("没写题型标记时卷面空位也能判填空", sv.detect_form("c", FILL_S), "fill")
eq("常规题不并卷面代码", sv.with_src("打印 5 行直角三角形", FILL_S), "打印 5 行直角三角形")
eq("手写「题型：常规」也不并卷面代码",
   sv.with_src("题型：常规\n打印 5 行直角三角形", FILL_S), "题型：常规\n打印 5 行直角三角形")
eq("题面只说补全就算填空", sv.detect_form("c", "阅读下面不完整代码，补全空缺"), "fill")
eq("手写「题型：改错」优先于空位", sv.detect_form("c", "题型：改错\n" + FILL_S), "fix")
eq("卷面代码只并一次", sv.with_src(FULL1, FILL_S).count(sv.SRC_HEAD), 1)

tok_cap = _CaptureTokenizer()
old_tok = sv.provider.tokenizer
try:
    sv.provider.tokenizer = tok_cap
    p1, h1, _ = sv.build_prompt("c", FULL1)
    p2, h2, _ = sv.build_prompt("c", FULL2)
    p0, h0, _ = sv.build_prompt("c", "打印 5 行直角三角形")
    has("填空卷面注入按空作答约束", any("______" in x for x in h1))
    has("提示词要求末尾写填空说明", "// ==== 填空说明 ====" in p1)
    has("改错卷面注入说明约束", "// ==== 改错说明 ====" in p2)
    eq("常规题不注入题型约束", any("说明 ====" in x for x in h0), False)
finally:
    sv.provider.tokenizer = old_tok
eq("填空/改错的输出上限放宽",
   (sv.max_new("c", FULL1), sv.max_new("c", "打印 5 行直角三角形")), (1100, 700))

NOTE = ("\n// ==== 填空说明 ====\n// 第1空：n <= 0 —— 人数为 0 或负数时不必继续，直接判错退出\n"
        "// 第2空：i++ —— 每轮让下标前进，否则循环不会结束\n"
        "// 第3空：&score —— 读 double 要给地址，%lf 必须配 &score\n"
        "// 第4空：high_cnt++ —— 成绩高于 80 时高分人数加一\n"
        "// 第5空：high_cnt —— 输出统计到的高分人数")
FILL_ANS = (FILL_S.replace("if(__________)", "if(n <= 0)")
            .replace("i <= n; __________)", "i <= n; i++)")
            .replace('scanf_s("%lf",__________)', 'scanf_s("%lf",&score)')
            .replace("__________; //高分人数自增", "high_cnt++; //高分人数自增")
            .replace('%d\\n",__________', '%d\\n",high_cnt')) + NOTE
_eq_lines = FIX_S.replace("if(row = 3)", "if(row == 3)").split("\n")
_hit = 0
for _i, _l in enumerate(_eq_lines):
    if "break;" in _l:
        _hit += 1
        if _hit == 2:
            _eq_lines[_i] = _l.replace("break;", "continue;")
FIX_ANS = "\n".join(_eq_lines) + ("\n// ==== 改错说明 ====\n"
    "// 错误1：if(row = 3) 把赋值当判断，恒真 → if(row == 3)\n"
    "// 错误2：第2行第4列用 break 会丢掉该行后面的列 → 改成 continue")
FILLED = FILL_ANS.replace(NOTE, "")
added_fill = sv.ensure_form_notes(FILLED, "fill", FULL1)
has("模型没写说明时后端按差异补一份", added_fill[1] and "// 第1空" in added_fill[0])
eq("补出来的说明条数和空位一样多", len(re.findall(r"// 第\d+空", added_fill[0])), 5)
has("补出来的说明多数能抠到真正填进去的内容",
    len(re.findall(r"// 第\d+空：(?!（后端没对上)", added_fill[0])) >= 3)
eq("空位内容按左右锚抠出来",
   sv._blank_fill("if(__________)  //判断人数不能小于等于0",
                  'intmain(){if(n<=0){printf("x");}return0;}'), "n<=0")
eq("整行只有一个空位时改用上一行当锚",
   sv._blank_fill("__________; //高分人数自增", "if(score>80){high_cnt++;}", "if(score > 80)"),
   "high_cnt++")
eq("模型自己写了就不再补", sv.ensure_form_notes(FILL_ANS, "fill", FULL1)[1], False)
added_fix = sv.ensure_form_notes("\n".join(_eq_lines), "fix", FULL2)
has("改错的说明按差异列出错误点", "// 错误1：" in added_fix[0] and "row = 3" in added_fix[0])
has("纯花括号行不算一处改动", "（删掉）" not in added_fix[0])
eq("按考试要求答完的填空没有形态漏项",
   [m for m in sv.check_code("c", FULL1, FILL_ANS) if "空位" in m or "说明" in m or "改写" in m], [])
eq("按考试要求改完的改错没有形态漏项",
   [m for m in sv.check_code("c", FULL2, FIX_ANS) if "说明" in m or "注释" in m or "==" in m], [])
has("答案里留空位被抓",
    any("空位" in m for m in sv.check_code("c", FULL1, FILL_ANS.replace("high_cnt++;", "__________;"))))
has("末尾没写说明注释被抓",
    any("填空说明" in m for m in sv.check_code("c", FULL1, FILL_ANS.replace("// ==== 填空说明 ====", "// 说明"))))
has("说明条数比空位少被抓",
    any("条数" in m for m in sv.check_code("c", FULL1, FILL_ANS.replace("// 第3空", "// 空3").replace("// 第5空", "// 空5"))))
has("整段重写被抓",
    any("改写" in m for m in sv.check_code("c", FULL1,
        '#include <stdio.h>\nint main(void){int n,i;double s,sum=0;scanf_s("%d",&n);'
        'for(i=0;i<n;i++){scanf_s("%lf",&s);sum+=s;}printf("%.2f",sum);return 0;}')))
eq("卷面错码只有一处单等号", len(sv.cond_assign_hits(FIX_S)), 1)
eq("说明注释里引用原错写法不算代码里的错", len(sv.cond_assign_hits("// 错误1：把 if(row = 3) 改对")), 0)
has("错码原样交上来被抓", any("==" in m for m in sv.check_code("c", FULL2, FIX_S)))
has("删掉原题注释被抓",
    any("注释" in m for m in sv.check_code("c", FULL2,
        "\n".join(l for l in FIX_ANS.split("\n") if "外循环控制行" not in l))))

eq("输出比对抹掉空白", sv.out_match("总分为：  245.00\n80 分以上人数：2\n",
   "总分为：245.00\n80分以上人数：2"), (True, []))
eq("缺行判不一致", sv.out_match("总分为：245.00", "总分为：245.00\n80分以上人数：2"),
   (False, ["80分以上人数：2"]))
eq("反向断言命中判不一致", sv.out_match("1 3 5\n3 6 9 12 15\n", "1 3 5\n! 3 6 9 12 15"),
   (False, ["! 3 6 9 12 15"]))
eq("没样例的条目不当验收锚点",
   sv.answer_key([{"id": "L08-2", "score": 0.9, "input": "", "expected": ""}]), None)
eq("分数太低的样例不用",
   sv.answer_key([{"id": "x", "score": 0.2, "input": "1", "expected": "2"}]), None)
eq("题库里的成绩填空带样例并能当锚点",
   (sv.answer_key(sv.collect_refs("c", FULL1)) or {}).get("id"), "review-score-fill")

old_rt = sv.RUN_TIMEOUT
sv.RUN_TIMEOUT = 2
try:
    b_fill = sv.finish("c", FULL1, "```c\n" + FILL_ANS + "\n```", 1, False, [],
                       refs=sv.collect_refs("c", FULL1))
    eq("填空：题型带进响应", b_fill["form"], "fill")
    eq("填空：真跑一次且输出一致", (b_fill["run"]["state"], b_fill["run"]["match"]), ("ok", True))
    b_fix = sv.finish("c", FULL2, "```c\n" + FIX_S + "\n```", 1, False, [],
                      refs=sv.collect_refs("c", FULL2))
    has("改错：卷面错码跑不完被点名", any("没在限时内跑完" in m for m in b_fix["misses"]))
    has("改错：条件里的单等号被点名", any("==" in m for m in b_fix["misses"]))
    has("改错：原码照抄交上来会被判没写说明",
        any("改错说明" in m for m in b_fix["misses"]))
    has("改错漏项有补法可点", all(sv.miss_adds([m]).get(m) for m in b_fix["misses"]))
    b_note = sv.finish("c", FULL1, "```c\n" + FILLED + "\n```", 1, False, [],
                       refs=sv.collect_refs("c", FULL1))
    has("填空：模型漏写的说明由后端补齐",
        "// 第1空" in b_note["code"] and b_note["notes"] == "后端按差异补的")
    eq("填空：补完就不再报缺说明", any("填空说明" in m for m in b_note["misses"]), False)
finally:
    sv.RUN_TIMEOUT = old_rt

print("--- C 规则误伤与补漏（拿「冒泡排序。」的实测结果反推）---")
BUB_T = "冒泡排序。"
BUB_BAD = ('#include <stdio.h>\nint main(void){int n;scanf_s("%d",&n);int a[n];'
           'for(int i=0;i<n;i++)scanf_s("%d",&a[i]);int max=a[0];'
           'for(int i=1;i<n;i++)if(a[i]>max)max=a[i];'
           'printf("排序后：");for(int i=0;i<n;i++)printf("%d ",a[i]);return 0;}')
BUB_OK = ('#include <stdio.h>\n#define MAX 6\nint main(void){int a[MAX],n=MAX,t;'
          'for(int i=0;i<n;i++)scanf_s("%d",&a[i]);'
          'for(int i=0;i<n-1;i++)for(int j=0;j<n-1-i;j++)if(a[j]>a[j+1])'
          '{t=a[j];a[j]=a[j+1];a[j+1]=t;}'
          'for(int i=0;i<n;i++)printf("%d ",a[i]);return 0;}')
eq("排序题面不再被喂求最值写法", [h for h in sv.topic_hints("c", BUB_T) if "求最值" in h], [])
has("排序题面改喂冒泡的写法", any("冒泡排序：外层" in h for h in sv.topic_hints("c", BUB_T)))
has("求最值题面仍拿到最值写法",
    any("求最值" in h for h in sv.topic_hints("c", "输入10个整数，输出最大值和最小值")))
m_bad = sv.check_code("c", BUB_T, BUB_BAD)
has("只打印原序的假完成被抓", any("排序实现" in x for x in m_bad), str(m_bad))
has("变长数组被抓", any("变长数组" in x for x in m_bad), str(m_bad))
eq("真写了冒泡的不误报",
   [x for x in sv.check_code("c", BUB_T, BUB_OK) if "排序实现" in x or "变长数组" in x], [])
eq("固定长度数组不被误判成变长",
   [x for x in sv.check_code("c", "输入6个整数排序", BUB_OK) if "变长数组" in x], [])
has("两条新漏项都配了补法",
    all(sv.miss_adds([l]).get(l) for l in m_bad if "排序实现" in l or "变长数组" in l))
PRIME_BAD = ('#include <stdio.h>\nint main(void){int x;scanf_s("%d",&x);'
             'if(x>1)printf("是素数");else printf("不是");return 0;}')
PRIME_OK = ('#include <stdio.h>\nint main(void){int x,i,p=1;scanf_s("%d",&x);'
            'if(x<2)p=0;for(i=2;i<x;i++)if(x%i==0){p=0;break;}'
            'printf("%d",p);return 0;}')
has("素数题没写取余被抓", any("素数判断" in x for x in sv.check_code("c", "判断输入的整数是否为素数", PRIME_BAD)))
eq("写了试除的素数程序不误报", [x for x in sv.check_code("c", "判断素数", PRIME_OK) if "素数" in x], [])
POLL = [{"id": "c10-5", "source": "bank", "kind": "c", "points": ["数组下标从 0 开始"],
         "topic": "读入 10 个整数，输出最大值、最小值和平均值，然后升序排序输出。", "ref": "int a[10];", "text": ""}]
_, pol = sv.refs_block(POLL, "c", "冒泡排序。")
eq("示例带来题面没要求的知识点时整条不给（防抄出多余输出项）", pol, "")
CLEAN = [{"id": "L08-2", "source": "bank", "kind": "c", "points": ["内层上界随趟数缩小"],
          "topic": "读入 6 个整数，用冒泡排序按从小到大排好并输出。",
          "ref": "#define MAX 6\nint a[MAX], t;", "text": ""}]
_, pol2 = sv.refs_block(CLEAN, "c", "读入 6 个整数，按从小到大排序后输出。")
has("知识点与数字都对得上时照常给示例和骨架", "参考写法" in pol2 and "内层上界" in pol2, pol2[:120])
_, pol2b = sv.refs_block(CLEAN, "c", "冒泡排序。")
has("题面没写方向时不给骨架（喂完整代码反而让模型改成变长数组）",
    "参考写法" not in pol2b and "内层上界" in pol2b, pol2b[:120])
_, pol2c = sv.refs_block(CLEAN, "c", "把读入的整数按从大到小排好输出。")
has("方向真冲突时仍然挡骨架（原护栏没被放松掉）",
    "参考写法" not in pol2c and "不一样" in pol2c, pol2c[:140])
_, pol3 = sv.refs_block([dict(POLL[0], id="c10-5w", kind="web")], "web", "读入 10 个整数排序")
has("网页类不做知识点门控", "c10-5w" in pol3)

print("--- VS2019 编译器约束（probe_msvc_gotchas.py 实测出来的，不是背的）---")
VLA_SRC = ('#include <stdio.h>\n#include <stdlib.h>\n\nint main() {\n    int n;\n'
           '    printf("请输入6个整数：");\n    scanf_s("%d", &n);\n    int a[n];\n'
           '    for (int i = 0; i < n; i++) {\n        scanf_s("%d", &a[i]);\n    }\n'
           '    for (int i = 0; i < n; i++) printf("%d ", a[i]);\n    return 0;\n}')
fixed = sv.post_c(VLA_SRC)
eq("原始变长数组确实编不过", sv.compile_check(VLA_SRC, ".c")[0], "error")
has("变长数组被改成固定上限", "int a[PC_MAXN];" in fixed and "#define PC_MAXN 100" in fixed)
has("改完补了防越界的夹断", "if (n > PC_MAXN) n = PC_MAXN;" in fixed)
has("改动处留了说明注释", "后端改的：VS2019 不支持变长数组" in fixed)
eq("改完真能编过", sv.compile_check(fixed, ".c")[0], "ok")
has("夹断句在读到 n 之后、使用数组之前",
    fixed.index("scanf_s(\"%d\", &n)") < fixed.index("if (n > PC_MAXN)") < fixed.index("for (int i = 0; i < n; i++) printf"),
    fixed[fixed.index("scanf"):][:160])
eq("整行挤成一行的写法不自动改（交给漏项报给人）", sv.post_c(
    '#include <stdio.h>\nint main(void){int n;scanf_s("%d",&n);int a[n];printf("%d",a[0]);return 0;}'
).count("PC_MAXN"), 0)
eq("n 来路不明时不乱改", sv.post_c('#include <stdio.h>\nint main(void){\n    int a[n];\n'
   '    printf("%d",a[0]);\n    return 0;\n}').count("PC_MAXN"), 0)
eq("固定长度数组不动", sv.post_c('#include <stdio.h>\n#define MAX 6\nint main(void){'
   'int a[MAX];printf("%d",a[0]);return 0;}').count("PC_MAXN"), 0)
BOOL_SRC = '#include <stdio.h>\nint main(void){bool b=true;printf("%d",b);return 0;}'
bf = sv.post_c(BOOL_SRC)
eq("bool 自动补 stdbool 头后能编过", (("#include <stdbool.h>" in bf), sv.compile_check(bf, ".c")[0]),
   (True, "ok"))
PI_SRC = '#include <stdio.h>\n#include <math.h>\nint main(void){printf("%.2f",M_PI);return 0;}'
pf = sv.post_c(PI_SRC)
eq("M_PI 自动补 _USE_MATH_DEFINES 且位置在 math.h 之前",
   ("_USE_MATH_DEFINES" in pf and pf.index("_USE_MATH_DEFINES") < pf.index("#include <math.h>"),
    sv.compile_check(pf, ".c")[0]), (True, "ok"))
LNK_SRC = '#include <stdio.h>\nint main(void){printf("%d",helper(2));return 0;}'
lnk_st, lnk_errs, _l = sv.compile_check(LNK_SRC, ".c")
eq("链接错误现在算编译失败（原来被判成 ok）", lnk_st, "error")
has("链接错误信息被抓住", any("LNK" in e for e in lnk_errs))
b_lnk = sv.finish("c", "输出一个数", "```c\n" + LNK_SRC + "\n```", 1, False, [])
has("链接失败报成人话而不是运行崩了", any("没定义的函数" in m for m in b_lnk["misses"]),
    str(b_lnk["misses"]))
has("字符串外的全角分号被抓",
    any("全角" in x for x in sv.check_code("c", "输出一个数",
        '#include <stdio.h>\nint main(void){int a=1；printf("%d",a);return 0;}')))
has("字符串里的全角不误报",
    not any("全角" in x for x in sv.check_code("c", "输出一个数",
        '#include <stdio.h>\nint main(void){printf("数量：1");return 0;}')))
has("注释里的全角不误报",
    not any("全角" in x for x in sv.check_code("c", "输出一个数",
        '#include <stdio.h>\nint main(void){printf("1"); // 读入个数；输出结果\nreturn 0;}')))
has("块注释里的全角不误报",
    not any("全角" in x for x in sv.check_code("c", "输出1",
        '#include <stdio.h>\nint main(void){/* 读入个数；输出结果 */printf("1");return 0;}')))
has("后端自己补的注释不触发全角误报",
    not any("全角" in x for x in sv.check_code("c", "冒泡排序。", fixed)))
has("bits/stdc++.h 被抓",
    any("bits" in x for x in sv.check_code("c", "输出1",
        '#include <bits/stdc++.h>\nint main(void){return 0;}')))
has("零长数组被抓",
    any("零长" in x for x in sv.check_code("c", "输出1",
        '#include <stdio.h>\nint main(void){int a[0];return 0;}')))
has("新约束都配了补法",
    all(sv.miss_adds([l]).get(l) for l in
        ["代码里有全角标点（VS2019 编不过）", "生成警告：调用了一个没定义的函数（链接失败），要么补上函数体要么别调",
         "bits/stdc++.h 是 GCC 专有头，VS2019 没有，改成需要的具体头文件", "VS2019 不支持零长数组，长度要写实际大小"]))
has("提示词里写明了这些编译器约束", "不支持变长数组" in sv.PROMPTS["c"]["user"])

print("--- 综合题的六个典型缺陷（用户实测反推）---")
T5_T = ("定义图书信息结构体，包含字段：图书编号（int）、书名（字符串）、价格（double）、库存数量（int）、分类（字符串）。"
        "编写程序完成下面功能：输入6本图书的信息；① 将图书按照价格从低到高排序输出；"
        "② 随机删除其中一本图书的数据，输出剩下图书信息；③ 修改某一本图书的价格，输出修改之后全部图书信息。")
T5_BAD = '''#include <stdio.h>
#include <stdlib.h>
typedef struct { int id; char name[30]; double price; } Book;
void displayBooks(Book b[], int n) { for (int i = 0; i < n; i++) printf("%s %.2f\\n", b[i].name, b[i].price); }
void deleteBook(Book b[], int n, int k) { for (int i = k; i < n - 1; i++) b[i] = b[i+1]; n--; }
int main(void) {
    int n = 6;
    Book books[n];
    deleteBook(books, n, 2);
    int r = rand() % n;
    printf("按价格从低到高排序后的图书信息\\n");
    displayBooks(books, n);
    return 0;
}'''
m5 = sv.check_code("c", T5_T, T5_BAD)
has("自定义结构体的变长数组被抓", any("变长数组" in x for x in m5), str(m5))
has("rand 没 srand 被抓", any("srand" in x for x in m5))
has("删除函数改形参副本被抓", any("形参副本" in x for x in m5))
has("操作后漏输出被抓", any("每个操作后都要输出" in x for x in m5))
has("移位 b[i]=b[i+1] 不再冒充排序", any("排序实现" in x for x in m5))
has("这些漏项全都拿得到补法", all(sv.miss_adds([x]).get(x) for x in m5),
    str([x for x in m5 if not sv.miss_adds([x]).get(x)]))
eq("变长数组检测不被 a[MAX] 误伤", sv.vla_hits("Book a[MAX]; int n; int b[10]; char *p[5];"), [])
eq("变长数组检测认出 typedef 名", sv.vla_hits("typedef struct { int x; } Box;\nBox arr[n];"), ["Box arr[n]"])
T5_GOOD = '''#include <stdio.h>
#include <stdlib.h>
#include <time.h>
typedef struct { int id; char name[30]; double price; } Book;
#define MAX 6
void displayBooks(Book b[], int n) { for (int i = 0; i < n; i++) printf("%s %.2f\\n", b[i].name, b[i].price); }
int deleteBook(Book b[], int n, int k) { for (int i = k; i < n - 1; i++) b[i] = b[i+1]; return n - 1; }
int main(void) {
    int n = MAX;
    Book books[MAX];
    for (int i = 0; i < n - 1; i++) for (int j = 0; j < n - 1 - i; j++)
        if (books[j].price > books[j + 1].price) { Book t = books[j]; books[j] = books[j + 1]; books[j + 1] = t; }
    displayBooks(books, n);
    srand((unsigned)time(NULL));
    n = deleteBook(books, n, rand() % n);
    displayBooks(books, n);
    books[0].price = 9.9;
    displayBooks(books, n);
    return 0;
}'''
eq("写对了的综合题不该报语义漏项",
   [x for x in sv.check_code("c", T5_T, T5_GOOD)
    if "变长数组" in x or "srand" in x or "形参副本" in x or "每个操作后" in x or "排序实现" in x], [])

print("--- _shape 的数量抽取（题面编号不该参与比较）---")
eq("条目编号与开关值不算数量",
   sv._shape("1）main函数输入：购买重量（浮点数，kg）、会员标记（1代表会员，0非会员）；"
             "3）主函数输出最终应付金额，保留两位小数"), (set(), set()))
eq("带量词/单位的数字才算数量",
   sv._shape("购买水果重量2kg以内（含2kg），单价8元 /kg；不足1千克按1千克计算"), ({"2", "8", "1"}, set()))
eq("同义方向归一到同一个值", (sv._shape("按价格从低到高排序")[1], sv._shape("按价格升序")[1]),
   ({"asc"}, {"asc"}))
FRUIT = [{"id": "fp", "source": "bank", "kind": "c", "score": 0.64, "points": ["折扣按题意应用一次"],
          "topic": "C语言应用题。输入购买重量kg和会员标记。2kg以内含2kg按8元/kg，超过2kg的部分按5元/kg；"
                   "不足1kg按1kg计算；会员总价打8.5折。自定义价格函数，使用ceil并保留两位小数。",
          "ref": "double price(double kg,int m){double w=ceil(kg);return w<=2?w*8:16+(w-2)*5;}", "text": ""}]
FRUIT_Q = ("水果店计价规则：\n1）购买水果重量2kg以内（含2kg），单价8元 /kg；\n"
           "2）超过2kg部分，超出部分单价5元 /kg；不足1千克按1千克计算；\n"
           "3）会员用户全部总价打8.5折；非会员不打折。")
_, fr = sv.refs_block(FRUIT, "c", FRUIT_Q)
has("跟本题同源的示例不再被误判成参数不一致", "参考写法" in fr, fr[:120])
has("真不一致时仍然挡住（8 个 vs 10 个）",
    "参考写法" not in sv.refs_block([dict(FRUIT[0], topic="读入 10 个整数，升序排序输出。",
                                    ref="int a[10];")], "c", "读入 8 个整数，按升序排序输出。"))

print("--- 判分锚点与「卷面不读输入」（拿参考答案比对后补的）---")
eq("注入前二没有带期望输出的条目时，仍按全库找到锚点",
   (sv.sample_anchor("冒泡排序。") or {}).get("id"), "review-bubble-sort")
NOIN_T = "题型：改错\n已知以下矩阵，第3行全部元素不输出，其余全部打印。找出下面代码全部错误并改正。"
NOIN_SK = "#include <stdio.h>\nint main(void){\n\tint row, col;\n\tfor(row = 1; row <= 4; row++)\n\t{\n\t\tfor(col = 1; col <= 5; col++) printf(\"%d\", col);\n\t}\n\treturn 0;\n}"
NOIN_C = ('#include <stdio.h>\nint main(void){int row,col;scanf_s("%d",&row);'
          'for(row=1;row<=row;row++){for(col=1;col<=col;col++){printf("%d",row*col);}'
          'printf("\\n");}return 0;}')
has("卷面不读输入、答案加了 scanf 被抓",
    any("却加了 scanf_s" in x for x in sv.check_code(
        "c", NOIN_T + "\n\n" + sv.SRC_HEAD + "\n" + NOIN_SK, NOIN_C)))
has("卷面本来就读输入的填空题不误报",
    not any("却加了 scanf_s" in x for x in sv.check_code("c", FULL1, FILL_ANS)))
has("没有卷面的算法题加读入不误报（冒泡排序本来就要读数组）",
    not any("却加了 scanf_s" in x for x in sv.check_code("c", "冒泡排序。",
        '#include <stdio.h>\n#define MAX 6\nint main(void){int a[MAX],n;scanf_s("%d",&n);'
        'for(int i=0;i<n;i++)scanf_s("%d",&a[i]);return 0;}')))
has("这条漏项配了补法", bool(sv.miss_adds(["题目给的代码不读输入，答案却加了 scanf_s"])
    .get("题目给的代码不读输入，答案却加了 scanf_s")))

print("--- 比对参考答案后补的三处修复 ---")
eq("多操作编程题放宽到 1400 token",
   sv.max_new("c", "编写程序完成下面功能：\n1）输入6本图书；\n2）完成以下操作：\n① 排序\n② 删除\n③ 修改"), 1400)
eq("只有一条要求的编程题仍是 700", sv.max_new("c", "打印 5 行直角三角形"), 700)
eq("填空/改错仍是 1100", sv.max_new("c", FULL1), 1100)
SAME = [{"id": "m1", "source": "bank", "kind": "c", "score": 0.43,
         "topic": "C语言改错题。矩阵第3行不输出元素，第2行第4列打印占位后继续。",
         "ref": "if(row == 3) break;", "points": [], "text": "", "expected": "1 3 5 7 9", "input": ""}]
_, same_blk = sv.refs_block(SAME, "c", "找出下面代码全部错误并改正。")
has("备了期望输出的同题锚点不被知识点门控误丢", "参考写法" in same_blk, same_blk[:110])
_, off_blk = sv.refs_block([dict(SAME[0], id="c10-5", expected="", input="",
                                 topic="输出最大值、最小值和平均值，然后升序排序。")],
                           "c", "冒泡排序。")
has("没备样例的异类条目仍然被门掉", "c10-5" not in off_blk, off_blk[:110])
_, t2blk = sv.refs_block(sv.collect_refs("c", FULL2), "c", FULL2)
has("复习题二注入的是同题条目并带骨架", "review-matrix-fix" in t2blk and "参考写法" in t2blk, t2blk[:130])

print("--- 模型凭空引的 stdbool 头（用户实测：填空答案多出第 2 行）---")
STRAY = '#include <stdio.h>\n#include <stdbool.h>\nint main(void){int n=0;printf("%d",n);return 0;}'
eq("没用到 bool 就删掉这一行",
   sv.drop_unused_bool_header(STRAY),
   '#include <stdio.h>\nint main(void){int n=0;printf("%d",n);return 0;}')
eq("真用了 bool 就保留",
   sv.drop_unused_bool_header('#include <stdio.h>\n#include <stdbool.h>\nint main(void){bool b=true;return b?0:1;}')
   .count("stdbool"), 1)
eq("用了 bool 却没引头时仍然补上",
   "stdbool" in sv.post_c('#include <stdio.h>\nint main(void){bool b=true;return b?0:1;}'), True)
eq("过一遍 post_c 后头部只剩 stdio", sv.post_c(STRAY).splitlines()[0], "#include <stdio.h>")
eq("注释里提到 bool 不会误删",
   sv.drop_unused_bool_header('#include <stdio.h>\n#include <stdbool.h>\nint main(void){ // 这里不用 bool\n return 0;}')
   .count("stdbool"), 1)

print("--- 选中重写 do_rewrite（假模型 + 假编译，不加载权重）---")
RW_BAD = ('#include <stdio.h>\nint main(void){int a,b;scanf_s("%d %d",&a,&b);\n'
          'if(a>b)\n    printf("big=%d",a)\nelse\n    printf("big=%d",b);\nreturn 0;}')
RW_TGT = '    printf("big=%d",a)'
RW_FIX = '    printf("big=%d",a);'
RW_FULL = RW_BAD.replace(RW_TGT, RW_FIX)
_real_gen, _real_build = sv._box_ai_gen, sv.build_c
try:
    sv.build_c = lambda code, ext, stdin="": ("ok", [], [], {"state": "skip"}, [])
    sv._box_ai_gen = lambda s, u, cap: RW_FIX
    d = sv.do_rewrite("c", "读入两个整数输出较大的数", RW_BAD, RW_TGT, "缺分号", refs=[])
    eq("片段式成功：拼回并验收", (d.get("ok"), d.get("scope"), d.get("code"), d.get("retried")),
       (True, "snippet", RW_FULL, False))
    has("片段式提示带选区和修改要求",
        "只重写下面这段选中的代码" in sv.rewrite_prompt("c", "题面", RW_BAD, RW_TGT, "改对")
        and "改对" in sv.rewrite_prompt("c", "题面", RW_BAD, RW_TGT, "改对"))
    has("整份式提示带要改位置", "要改的位置（原文）" in sv.full_rewrite_prompt("c", "题面", RW_BAD, RW_TGT, "改对"))

    sv._box_ai_gen = lambda s, u, cap: "```c\n" + RW_BAD + "\n```"   # 两轮都整份照抄
    d = sv.do_rewrite("c", "读入两个整数输出较大的数", RW_BAD, RW_TGT, "缺分号", refs=[])
    has("两轮都照抄时如实报败", not d.get("ok") and "没能改出" in d.get("reason", ""), d.get("reason", ""))

    sv._box_ai_gen = lambda s, u, cap: (RW_BAD if "只重写下面这段选中的代码" in u else RW_FULL)
    d = sv.do_rewrite("c", "读入两个整数输出较大的数", RW_BAD, RW_TGT, "缺分号", refs=[])
    eq("片段被照抄时退到整份重出", (d.get("ok"), d.get("scope"), d.get("code")),
       (True, "full", RW_FULL))

    calls = {"n": 0}

    def fake_build(code, ext, stdin=""):
        calls["n"] += 1
        return (("error", ["x.c(9): error C2143: 语法错误"], [], {"state": "skip"}, [])
                if calls["n"] == 1 else ("ok", [], [], {"state": "skip"}, []))

    sv.build_c = fake_build
    gens = {"n": 0}

    def fake_gen(s, u, cap):
        gens["n"] += 1
        return RW_FIX

    sv._box_ai_gen = fake_gen
    d = sv.do_rewrite("c", "读入两个整数输出较大的数", RW_BAD, RW_TGT, "缺分号", refs=[])
    eq("编译不过带报错补一轮", (d.get("ok"), d.get("retried"), gens["n"]), (True, True, 2))
finally:
    sv._box_ai_gen, sv.build_c = _real_gen, _real_build

print("--- 截图题面与缺失代码的本地答案路由 ---")
from review_exercises import lookup_drill
known_q = "Vue 2 中点击事件简写是什么？"
known_a = lookup_drill(known_q)
has("普通问答可精确命中本地短题", bool(known_a))
shot = "截图题目识别（按原来的方式自动生成答案）：\n" + known_q
shot_result = sv._qa_drill_result(shot)
has("截图 OCR 精确题面命中本地答案", bool(shot_result) and shot_result.get("model") == "本地复习题库"
    and shot_result.get("code") == known_a)
blank_q = "页面一级主标题通常使用什么元素？"
blank_shot = "截图题目识别（按原来的方式自动生成答案）：\n" + blank_q
blank_result = sv._qa_drill_result(blank_shot)
has("截图填空题精确题干返回登记答案", bool(blank_result)
    and "h1" in blank_result.get("code", ""))
emitted = []
stream_hit = sv._qa_drill_result(shot, emitted.append)
has("流式问答会推送本地答案且响应结构完整", bool(stream_hit) and emitted == [known_a]
    and stream_hit.get("refs") == [] and stream_hit.get("ok"))
normal_hit = sv.do_generate("qa", "？" + known_q, auto_retry=False)
has("非流式生成入口调用本地题库", normal_hit.get("model") == "本地复习题库"
    and normal_hit.get("code") == known_a)
stream_pieces = []
stream_entry_hit = sv.do_generate_stream("qa", shot, stream_pieces.append, auto_retry=False)
has("流式生成入口识别截图题库答案", stream_entry_hit.get("model") == "本地复习题库"
    and stream_pieces == [known_a])
eq("题库外或 OCR 不完整内容保留模型兜底", sv._qa_drill_result(
    "截图题目识别（按原来的方式自动生成答案）：\n请补全 ___ 中的代码"), None)

print("--- 企业模板 / Vue 3 演示模板（不加载模型） ---")
SITE_TOPIC = (
    "请制作一个“虎跃快客”企业门户网站首页（页面居中）：\n"
    "1. 网站整体结构包含：LOGO、导航栏、新闻栏、内容栏、版权声明五项；\n"
    "2. 导航栏居中且均分，包含：首页、关于虎跃、企业文化、虎跃资讯、出行咨询、服务网络、旅客中心、会员中心；"
    "首页为空链接；出行咨询在新窗口打开；旅客中心刷新当前页面打开；导航 hover 字体变紫色；\n"
    "3. 使用 CSS+DIV 布局，加入动态效果：Banner 轮播图（3 张）、左侧实用信息滚动文字；\n"
    "4. 页面中要有图像：LOGO 图、3 张 Banner、新闻缩略图等（使用本地 images 目录图片）；\n"
    "5. 实现表单元素：班线查询表单（出发地、目的地、出发日期、查询按钮）；\n"
    "6. 底部版权声明。"
)
SITE_ASSETS = [
    {"path": "images/logo-mark.png", "w": 360, "h": 360, "bytes": 28650},
    {"path": "images/banner.jpg", "w": 1003, "h": 440, "bytes": 348454},
    {"path": "images/banner2.jpg", "w": 1600, "h": 800, "bytes": 678845},
    {"path": "images/nnico99.jpg", "w": 87, "h": 76, "bytes": 5191},
]
site_res = sv.site_result(SITE_TOPIC, {"model.html": "x"}, SITE_ASSETS)
eq("企业模板返回可用的 template 结果",
   (site_res["ok"], site_res["kind"], site_res["model"]), (True, "template", "企业门户模板"))
SITE_CODE = site_res["code"]
has("企业模板解析出全部 8 个导航项",
    all((">" + label + "</a>") in SITE_CODE for label in
        ["首页", "关于虎跃", "企业文化", "虎跃资讯", "出行咨询", "服务网络", "旅客中心", "会员中心"]))
has("企业模板链接规则正确",
    'href="model.html" target="_blank" rel="noopener">出行咨询</a>' in SITE_CODE
    and 'href="">旅客中心</a>' in SITE_CODE)
has("企业模板有轮播、滚动文字、查询表单和订阅表单",
    all(x in SITE_CODE for x in ['id="hero"', 'id="heroDots"', 'id="heroPause"',
                                 "roll-track", 'id="queryForm"', 'id="subscribeForm"'])
    and "color:#7b3db9" in SITE_CODE)
has("企业模板只使用清单里的本地图片且无远程资源",
    all(p in {a["path"] for a in SITE_ASSETS}
        for p in re.findall(r'<img[^>]+src="([^"]+)"', SITE_CODE))
    and "http://" not in SITE_CODE and "https://" not in SITE_CODE)
has("交通类企业默认城市为沈阳/大连", 'value="沈阳" selected' in SITE_CODE
    and 'value="大连" selected' in SITE_CODE)
site_empty = sv.site_result(SITE_TOPIC, {}, [])
has("企业模板无素材时用渐变占位且不产生死图",
    "未使用本地图片" in " ".join(site_empty.get("notes") or [])
    and not re.search(r'<img[^>]+src="(?!")', site_empty["code"]))
USED_TOPIC = "把虎跃快客改成二手车平台，只更换代码和图片路径。"
used_res = sv.site_result(USED_TOPIC, {}, SITE_ASSETS)
USED_CODE = used_res["code"]
used_model_code = sv.site_result(USED_TOPIC, {"model.html": ""}, SITE_ASSETS)["code"]
has("二手车首页的「二手车资讯」在 model.html 存在时直接指向 model.html",
    '<a href="model.html">二手车资讯</a>' in used_model_code)
has("点击「联系我们」在新窗口打开 model.html",
    '<a href="model.html" target="_blank" rel="noopener">联系我们</a>' in used_model_code
    and '<a class="hero-cta" href="model.html" target="_blank" rel="noopener">联系我们</a>' in used_model_code)
has("没有 model.html 时二手车资讯不产生死链",
    '<a href="#">二手车资讯</a>' in USED_CODE)
has("“把虎跃快客改成二手车平台”能切到二手车行业版",
    "二手车平台 · 品质车源与用车服务" in USED_CODE
    and all(x in USED_CODE for x in ['在售车源', '我要卖车', '快速找车', '意向品牌', '价格区间',
                                     '严选好车', '卖车估价', '购车指南']))
has("二手车页不再出现公交/出发地旧标签",
    "出发地" not in USED_CODE and "目的地" not in USED_CODE and "虎跃快客" not in USED_CODE)
has("二手车页仍只用清单里的本地图片",
    all(p in {a["path"] for a in SITE_ASSETS}
        for p in re.findall(r'<img[^>]+src="([^"]+)"', USED_CODE))
    and "http://" not in USED_CODE and "https://" not in USED_CODE)

# ---------------- 多行业企业模板 ----------------
has("企业模板内置足够多的行业模板（>=30 个）", len(ind.PROFILES) >= 30)
PROFILE_CASES = [
    ("明宏集团", "group"), ("启明学校", "school"), ("远航研究所", "research"),
    ("安康医院", "hospital"), ("恒达工厂", "factory"), ("星辰科技有限公司", "tech"),
    ("诚信有限公司", "company"), ("安康酒店", "hotel"), ("安康律师事务所", "legal"),
    ("小太阳幼儿园", "school"), ("绿色农场", "agriculture"),
    ("安康养老院", "eldercare"), ("蓝天航空", "aviation"), ("碧水环保", "environment"),
    ("阳光新能源", "newenergy"),
]
profile_bad_detect = []
for keyword, expected in PROFILE_CASES:
    got = ind.pick_profile("请制作一个“%s”官网首页" % keyword, "")
    if not got or got["id"] != expected:
        profile_bad_detect.append((keyword, expected, got and got["id"]))
has("集团/学校/研究所/医院/工厂/科技/公司等场景自动识别",
    not profile_bad_detect)
has("客运/班线题面仍走原来的通用企业模板，不被“公司/企业”抢走",
    "行业版：" not in " ".join(site_res.get("notes") or [])
    and "出发地" in SITE_CODE and "目的地" in SITE_CODE)
profile_bad_generate = []
for profile in ind.PROFILES:
    topic = "请制作一个“测试%s”%s门户网站首页" % (profile["name"], profile["name"])
    pcode, pnotes = st.build_site_page(topic, [], {"model.html": "x"})
    if (("行业版：" + profile["name"]) not in pnotes or 'id="hero"' not in pcode
            or not pcode.rstrip().endswith("</html>")):
        profile_bad_generate.append(profile["id"])
has("全部行业模板都能生成完整页面", not profile_bad_generate)
group_code, group_notes = st.build_site_page(
    "请制作一个“明宏集团”企业门户网站首页，包含导航栏、轮播图、新闻和联系方式。",
    [], {"model.html": ""})
has("集团模板默认使用 7 项导航（产品展示/园区招商/关于我们/人才招聘/联系我们）",
    "行业版：集团" in group_notes
    and all((">" + label + "</a>") in group_code for label in
            ["首页", "产品展示", "园区招商", "新闻中心", "关于我们", "人才招聘", "联系我们"]))
explicit_nav_code, explicit_nav_notes = st.build_site_page(
    "请制作一个“明宏集团”企业门户网站首页。导航栏包含：首页、产品展示、园区招商、新闻中心、"
    "关于我们、人才招聘、联系我们；首页为空链接；关于我们在新窗口打开；联系我们刷新当前页面打开。",
    [], {"model.html": ""})
has("题面显式导航能完整保留“产品展示”等 7 项",
    "已解析导航 7 项" in " ".join(explicit_nav_notes)
    and all((">" + label + "</a>") in explicit_nav_code for label in
            ["首页", "产品展示", "园区招商", "新闻中心", "关于我们", "人才招聘", "联系我们"]))
has("集团模板使用经典三栏版式、友情链接、搜索与版权信息",
    all(x in group_code for x in ["关于公司", "新闻动态", "联系方式", "友情链接", "版权信息",
                                  'class="c-columns"', 'id="classicSearchForm"', 'id="hero"'])
    and ".c-nav a:hover" in group_code and "#d92d20" in group_code)
has("集团模板导航规则：首页空链接、关于我们新窗口、联系我们当前页",
    '<li><a href="#">首页</a></li>' in group_code
    and '<li><a href="model.html" target="_blank" rel="noopener">关于我们</a></li>' in group_code
    and '<li><a href="model.html">联系我们</a></li>' in group_code)
CLASSIC_ASSETS = [
    {"path": "images/logo.png", "w": 240, "h": 80, "bytes": 3000},
    {"path": "images/banner.jpg", "w": 1600, "h": 500, "bytes": 20000},
    {"path": "images/banner2.jpg", "w": 1600, "h": 500, "bytes": 20000},
    {"path": "images/banner3.jpg", "w": 1600, "h": 500, "bytes": 20000},
    {"path": "images/1.jpg", "w": 200, "h": 108, "bytes": 10000},
    {"path": "images/2.jpg", "w": 233, "h": 100, "bytes": 10000},
    {"path": "明宏集团.jpg", "w": 1003, "h": 950, "bytes": 50000},
]
slot_code, slot_notes = st.build_site_page(
    "请制作一个“明宏集团”企业门户网站首页，参照效果图，使用本地图片和 LOGO。",
    CLASSIC_ASSETS, {"model.html": ""})
has("LOGO、Banner、关于公司、联系方式图片自动放到对应位置",
    'class="c-logo-img"' in slot_code and 'src="images/logo.png"' in slot_code
    and 'class="c-about-img"' in slot_code and 'src="images/1.jpg"' in slot_code
    and 'class="c-contact-img"' in slot_code and 'src="images/2.jpg"' in slot_code
    and 'src="images/banner.jpg"' in slot_code
    and "LOGO 自动配图：images/logo.png" in " ".join(slot_notes))
has("题目效果图不会当成网站配图贴上去", "明宏集团.jpg" not in slot_code)
school_code, school_notes = st.build_site_page(
    "请制作一个“启明学校”学校官网，包含招生咨询、校园新闻与联系方式。", [], {})
has("学校模板输出招生咨询、校园新闻等学校场景内容",
    "行业版：学校" in school_notes and "招生咨询" in school_code
    and "校园新闻" in school_code and "招生简章" in school_code)
hospital_code, hospital_notes = st.build_site_page(
    "请制作一个“安康医院”医院官网，包含预约挂号、科室导航与健康资讯。", [], {})
has("医院模板输出预约挂号、科室导航等医院场景内容",
    "行业版：医院" in hospital_notes and "预约挂号" in hospital_code
    and "科室导航" in hospital_code and "健康资讯" in hospital_code)
factory_code, factory_notes = st.build_site_page(
    "请制作一个“恒达工厂”工厂官网，包含产品中心、生产实力与品质管理。", [], {})
has("工厂模板输出生产实力、品质管理等工厂场景内容",
    "行业版：工厂" in factory_notes and "生产实力" in factory_code
    and "品质管理" in factory_code and "产品询价" in factory_code)
research_code, research_notes = st.build_site_page(
    "请制作一个“远航研究所”官网，包含研究领域、科研成果与人才队伍。", [], {})
has("研究所模板输出科研平台、科研成果等研究所场景内容",
    "行业版：研究所" in research_notes and "科研平台" in research_code
    and "科研成果" in research_code)
used_vue = sv.vuedemo_result(USED_TOPIC, {}, SITE_ASSETS)
has("Vue 演示模板也识别“把 A 改成 B”", "二手车平台 - Vue 3 核心特性演示" in used_vue["code"])
VUE_TOPIC = "用 Vue 3 做一个“虎跃快客”的 Vue 核心特性演示页，包含数据绑定、指令、计算属性、监听器和表单。"
vue_res = sv.vuedemo_result(VUE_TOPIC, {"index.html": "x"}, SITE_ASSETS)
eq("Vue 3 演示模板返回 template 结果",
   (vue_res["ok"], vue_res["kind"], vue_res["model"]), (True, "template", "Vue 3 演示模板"))
VUE_CODE = vue_res["code"]
has("Vue 3 演示页引用本地运行库并用 createApp 初始化",
    '<script src="./assets/vue3.js"></script>' in VUE_CODE
    and "Vue.createApp({" in VUE_CODE and ".mount('#app')" in VUE_CODE)
has("Vue 3 演示页具备全部核心指令与特性",
    all(x in VUE_CODE for x in ["{{", ":src=\"currentPromo.img\"", '@click="count++"',
                                 'v-if="showPanel"', 'v-show="showPanel"', 'v-for="(item, index) in routes"',
                                 "v-model", "computed:", "watch:", "totalStock(newVal, oldVal)",
                                 "@submit.prevent=\"submitForm\""]))
has("Vue 3 演示页无远程资源", "http://" not in VUE_CODE and "https://" not in VUE_CODE)
pieces = []
stream_site = sv.do_generate_stream("site", SITE_TOPIC, pieces.append, {"model.html": "x"},
                                    assets=SITE_ASSETS)
has("流式接口也支持企业模板", stream_site["kind"] == "template"
    and pieces and pieces[0] == stream_site["code"])

has("压缩脚本仅检查 classList 的参数", sv.class_names_from_js("byId('classicSearch');a.classList.toggle('is-active',ok);b.classList.add('new','x')")=={'is-active','new','x'})
has("指定配套页的同窗口跳转不误报刷新", not any("刷新当前页" in m for m in sv.check_code("web",'“联系我们”为刷新当前页面打开；已给 model.html','<nav><a href="model.html" target="_self">联系我们</a></nav>')))
from unittest.mock import patch
import io
import json

def post_request(route, data):
    handler = object.__new__(sv.Handler)
    handler.path = route
    raw = json.dumps(data).encode()
    handler.headers = {"Content-Length": str(len(raw))}
    handler.rfile = io.BytesIO(raw)
    results = []
    handler._send_json = lambda body, code=200: results.append((code, body))
    handler.do_POST()
    return results[0]

for bad in ([], {"mode": [], "text": "x"}, {"mode": "site", "files": 1, "text": "x"}):
    eq("无效请求不占用生成锁", post_request("/api/generate", bad)[0], 400)
eq("请求结束后释放引用开关", sv.REFS.get(), sv.REF_BASE)
with patch.dict(sv.AI, state="ready"), patch.object(sv, "collect_refs", side_effect=ValueError):
    result = post_request("/api/rewrite", dict(mode="c", code="abc", target="abc", refs=False))
    has("引用出错也释放生成锁并还原开关", result[0] == 500 and not sv._gen_lock.locked()
        and sv.REFS.get() == sv.REF_BASE)

first = dict(ok=True, code="first", misses=["missing"])
second = dict(ok=True, cancelled=True, code="partial", misses=[])
picked = sv.pick_round(first, second)
has("补做取消后不采用半截输出", picked["cancelled"] and picked["code"] == "first")
pieces = []
stream_demo = sv.do_generate_stream("vuedemo", VUE_TOPIC, pieces.append, {"index.html": "x"},
                                    assets=SITE_ASSETS)
eq("Vue 同步和流式输出完全一致", (pieces, stream_demo["code"]), ([VUE_CODE], VUE_CODE))
print("=== %s ===" % ("全部通过" if not nfail else "%d 条失败" % nfail))
sys.exit(1 if nfail else 0)
