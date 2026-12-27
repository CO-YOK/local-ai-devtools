# -*- coding: utf-8 -*-
"""确定性拼装器：考题型网页直接按题面拼出合规页面，不走 0.5B 模型。

只在两类题上生效（按题面关键词判定），其余题照旧走模型：
  * 企业门户首页：LOGO / 导航栏 / 新闻栏 / 内容栏 / 版权声明五段，页面居中，导航居中均分，
    三种超链接写法，hover 变蓝，轮播 + 滚动文字 + 滚动图片，表单，版权声明
  * Vue 2 考纲页：双大括号 + v-bind / v-on / v-if / v-show / v-for + computed + watch

图片位一律留占位块：保留尺寸和位置，不引用任何图片文件，图由学生自己往里放；
所以拼出来的页面不会引用不存在的文件。写法一律 ES5 + 无 object-fit，
老内核（360 兼容模式）也能正常显示。
"""
import json
from html import escape
from site_plan import SitePlan
import os
import re

VUE_RUNTIME = "assets/vue-2.7.16.min.js"
# 版权信息里的「学号姓名」，按自己的改；也可以在题面里写「学号：xxx 姓名：xxx」覆盖
OWNER = "学号姓名（按自己的改）"

DEFAULT_NAV = ["网站首页", "公司简介", "产品中心", "新闻资讯", "服务支持", "常见问题", "联系我们"]
FILLER_NAV = ["新闻资讯", "产品中心", "关于我们", "在线留言"]

PORTAL_KEYS = ("logo", "导航", "新闻", "内容", "版权", "轮播", "banner", "表单", "门户", "首页", "滚动")
VUE_KEYS = ("双大括号", "数据驱动", "双向数据绑定", "指令", "computed", "watch", "监听器",
            "计算属性", "v-for", "v-if", "v-bind", "v-on", "v-show", "插值")

DEFAULT_BRAND = "XX公司"

NEWS_TEXT = ("【公司新闻】" + DEFAULT_BRAND + "最新动态将在这里发布　"
             "【行业动态】行业资讯持续更新中　"
             "【通知公告】更多内容请关注后续更新")

COLS = [
    ("产品展示", "img"),
    ("企业介绍", "text"),
    ("服务项目", "list"),
    ("常见问题", "list"),
]

SERVICE_LIST = ["服务项目一：……", "服务项目二：……", "服务项目三：……",
                "服务项目四：……", "服务项目五：……", "……"]
FAQ_LIST = ["常见问题一：……", "常见问题二：……", "常见问题三：……",
            "常见问题四：……", "常见问题五：……", "……"]
INTRO_TEXT = (DEFAULT_BRAND + "成立于XXXX年X月X日，主要经营……，"
              "无论是公司的推广还是服务的质量都处于本行业的最前沿，公司……")

DEFAULT_TITLE = "企业门户网站首页"
CONTENT_FILE = "内容.json"

CHAPTERS = [
    ("数据插值", "用双大括号把 data 里的数据渲染成纯文本。"),
    ("指令控制", "v-bind 绑定属性、v-on 绑定行为、v-if 与 v-show 控制显示、v-for 渲染列表。"),
    ("计算属性", "computed 依赖数据做计算，结果有缓存，依赖不变就不重算。"),
    ("监听器", "watch 在数据变化时执行副作用或异步逻辑。"),
]


# 浮窗会在题面后面追加两段说明（追加要求 / Vue 指令说明），它们不是题面本体。
# 判类型和抠导航名之前必须先切掉，否则选「Vue 2」风格时门户题会被判成 Vue 题。
APPENDED = re.compile(r"\n\s*\n(?:追加要求（必须做到）：|按Vue 2离线页面模式实现题面要求。).*\Z", re.S)


def topic_only(text):
    """题面本体：去掉浮窗追加的说明段"""
    return APPENDED.sub("", text or "")


def detect(topic):
    """题面 → "vue" / "portal" / ""（不认的题交回模型）"""
    t = topic_only(topic)
    low = t.lower()
    if re.search(r"\bvue\b", low) and sum(1 for k in VUE_KEYS if k.lower() in low) >= 2:
        return "vue"
    if sum(1 for k in PORTAL_KEYS if k.lower() in low) >= 4:
        return "portal"
    return ""


PH_CSS = (".ph { display: flex; align-items: center; justify-content: center; text-align: center;"
          " border: 1px dashed #6f9fd6; background: #cfe2f7; color: #1a4f8b; font-size: 14px; }")


def _ph(label, style=""):
    """图片位：一律留占位块，保留尺寸和位置，不引用任何图片文件"""
    return '<div class="ph"%s>%s</div>' % ((' style="%s"' % style) if style else "", label)


def _banner_slides(n=3):
    """轮播位：n 张占位块轮播，编号写在块里方便学生对应替换"""
    return "\n".join(
        '<div class="ph banner-slide%s" id="banner%d">Banner 图 %d（请替换为你的图片）</div>'
        % (" on" if i == 0 else "", i, i + 1) for i in range(n))


def _special_links(topic):
    """题面里点名要求的三种超链接：(空链接, 新窗口, 刷新当前页)

    名字优先取引号里的（题面常写成“公司简介”为在新窗口打开），
    没有引号再按「XX为空链接」这类写法找。
    """
    t = topic or ""

    def grab(marker, default):
        for pat in (r"[“\"「『]([^”\"」』\n]{2,8})[”\"」』]\s*(?:为|是)?\s*" + marker,
                    r"[“\"「『]([^”\"」』\n]{2,8})[”\"」』][^，。；;\n]{0,6}?" + marker):
            m = re.search(pat, t)
            if m:
                return m.group(1).strip()
        m = re.search(r"([\u4e00-\u9fa5]{2,8}?)\s*(?:为|是)\s*" + marker, t)
        return m.group(1) if m else default

    return (grab(r"空链接", "网站首页"),
            grab(r"(?:在)?新窗口打开", "公司简介"),
            grab(r"刷新当前", "联系我们"))


def _nav_items(topic):
    blank, newwin, reload_ = _special_links(topic)
    names = list(DEFAULT_NAV)
    for old, new in (("网站首页", blank), ("公司简介", newwin), ("联系我们", reload_)):
        if new != old and new not in names:
            names[names.index(old)] = new
    out, seen = [], set()
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    for n in FILLER_NAV:
        if len(out) >= 5:
            break
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out, blank, newwin, reload_


def _portal_nav(topic, count=None):
    plan = SitePlan.parse(topic)
    items, _, newwin, reload_ = _nav_items(topic)
    if count:
        items = (items + FILLER_NAV)[:count]
    out = []
    for label in plan.navigation(items):
        fallback = ("", "") if label == reload_ else ("#", ' target="_blank"' if label == newwin else "")
        href, attrs = plan.links.get(label, ("#", "") if plan.labels or plan.links else fallback)
        out.append(f'<li><a href="{href}"{attrs}>{escape(label)}</a></li>')
    return out


def _owner(topic):
    m = re.search(r"学号\s*[:：]?\s*(\d{6,})", topic or "")
    n = re.search(r"姓名\s*[:：]?\s*([\u4e00-\u9fa5]{2,4})", topic or "")
    if m and n:
        return m.group(1) + n.group(1)
    return OWNER


def _default_content():
    return {"title": DEFAULT_TITLE, "brand": DEFAULT_BRAND, "news": NEWS_TEXT,
            "cols": [{"title": "产品展示", "kind": "img"},
                     {"title": "企业介绍", "kind": "text", "text": INTRO_TEXT},
                     {"title": "服务项目", "kind": "list", "items": list(SERVICE_LIST)},
                     {"title": "常见问题", "kind": "list", "items": list(FAQ_LIST)}]}


def _kind_of(name):
    if re.search(r"展示|图片|图集|相册|产品|精品|案例|画廊", name):
        return "img"
    if re.search(r"介绍|简介|关于|概况|说明|新闻|资讯|动态", name):
        return "text"
    return "list"


def _kv(t, keys, maxlen=40):
    """题面里「键：值」/「键为值」形式的值；取不到返回空串"""
    tail = r"[“\"「『]?([^”\"」』\n，,。；;]{1,%d})" % maxlen
    for k in keys:
        for pat in (k + r"\s*(?:名称|名字|内容|文字|显示|列表)?\s*[:：]\s*" + tail,
                    k + r"\s*(?:名称|名字|内容|文字|显示|列表)?\s*(?:包括|包含|分为|有|为|是)\s*" + tail):
            m = re.search(pat, t)
            if m and m.group(1).strip():
                return m.group(1).strip()
    return ""


def _content_from_topic(topic):
    t = topic or ""
    out = {}
    brand = _kv(t, ("企业名称", "公司名称", "网站名称", "单位名称", "店铺名称", "品牌名称"), 20)
    if brand:
        out["brand"] = brand
    title = _kv(t, ("页面标题", "网站标题", "网页标题", "标题"), 24)
    if title:
        out["title"] = title
    news = _kv(t, ("新闻栏", "公告栏", "滚动文字"), 80)
    if news:
        out["news"] = news
    names = _kv(t, ("栏目", "内容栏", "版块", "板块"), 60)
    if names:
        parts = [p for p in re.split(r"[、，,/\s]+", names) if p][:4]
        if len(parts) >= 2:
            out["cols"] = parts
    return out


def _content_from_file(d):
    p = os.path.join(d, CONTENT_FILE)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8-sig") as f:
            j = json.load(f)
    except Exception:
        return None
    return j if isinstance(j, dict) else None


def _merge_col(d, c):
    d = dict(d)
    if isinstance(c, str) and c.strip():
        d["title"] = c.strip()
        d["kind"] = _kind_of(d["title"])
    elif isinstance(c, dict):
        t = c.get("title")
        if isinstance(t, str) and t.strip():
            d["title"] = t.strip()
            d["kind"] = _kind_of(d["title"])
        if c.get("kind") in ("img", "text", "list"):
            d["kind"] = c["kind"]
        if isinstance(c.get("text"), str) and c["text"].strip():
            d["text"] = c["text"].strip()
        items = c.get("items")
        if isinstance(items, list) and items:
            got = [str(x).strip() for x in items if str(x).strip()]
            if got:
                d["items"] = got
        mk = c.get("marker")
        if isinstance(mk, str) and mk.strip():
            d["marker"] = mk.strip()
    return d


def _merge_content(base, over):
    if not over:
        return base
    out = dict(base)
    for k in ("title", "brand", "news"):
        v = over.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()
    cols = over.get("cols")
    if isinstance(cols, list) and cols:
        out["cols"] = [_merge_col(base["cols"][i % len(base["cols"])], c)
                       for i, c in enumerate(cols[:4])]
    nav = over.get("nav")
    if isinstance(nav, list) and nav:
        got = [str(x).strip() for x in nav if str(x).strip()]
        if got:
            out["nav"] = got
    return out


def _apply_brand(c):
    """企业名换了但正文没给：只把默认正文里的默认企业名换成新名字，不编内容"""
    brand = c.get("brand") or ""
    if not brand or brand == DEFAULT_BRAND:
        return c
    if c["news"] == NEWS_TEXT:
        c["news"] = NEWS_TEXT.replace(DEFAULT_BRAND, brand)
    for col in c["cols"]:
        if col.get("text") == INTRO_TEXT:
            col["text"] = INTRO_TEXT.replace(DEFAULT_BRAND, brand)
    if c["title"] == DEFAULT_TITLE:
        c["title"] = brand + "首页"
    return c


def _content(topic, dirs=None):
    """文案三级回退：题面 > 同目录 内容.json > 内置默认"""
    c = _default_content()
    for d in (dirs or []):
        c = _merge_content(c, _content_from_file(d))
    c = _merge_content(c, _content_from_topic(topic))
    return _apply_brand(c)



PORTAL_TPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<style>
* { box-sizing: border-box; }
__PH_CSS__
body { margin: 0; padding: 0; background: #f4f4f9; font-family: "Microsoft YaHei", Arial, sans-serif; color: #333; font-size: 14px; }
.wrap { width: 1024px; margin: 0 auto; background: #fff; }
.header { display: flex; align-items: center; justify-content: space-between; padding: 12px 20px; background: #d9ecff; }
.logo { font-size: 46px; font-weight: bold; color: #e60039; letter-spacing: 2px; }
.search { margin: 0; }
.search input { width: 180px; height: 28px; padding: 0 8px; border: 1px solid #9cc7ee; }
.search button { height: 30px; padding: 0 14px; border: 1px solid #9cc7ee; background: #fff; cursor: pointer; }
.nav { background: #eef6ff; border-top: 1px solid #9cc7ee; border-bottom: 1px solid #9cc7ee; }
.nav ul { list-style: none; margin: 0; padding: 0; display: flex; }
.nav li { flex: 1; text-align: center; }
.nav a { display: block; padding: 10px 0; color: #1a4f8b; text-decoration: none; border-right: 1px solid #9cc7ee; }
.nav li:last-child a { border-right: 0; }
.nav a:hover { color: blue; }
.news { display: flex; align-items: center; padding: 8px 20px; background: #f7fbff; border-bottom: 1px solid #d9ecff; color: #1a4f8b; }
.news strong { flex: none; margin-right: 10px; }
.news marquee { flex: 1; }
.banner { position: relative; height: 400px; overflow: hidden; background: #eef3fb; }
.banner .ph { position: absolute; left: 0; top: 0; width: 100%; height: 100%; display: none; }
.banner .ph.on { display: flex; }
.cols { display: flex; padding: 16px 20px; }
.col { flex: 1; padding: 0 12px; border-right: 1px solid #d9ecff; }
.col:last-child { border-right: 0; }
.col h2 { margin: 0 0 10px; font-size: 16px; color: #1a4f8b; }
.col .ph { height: 140px; margin-bottom: 10px; }
.col p { margin: 0 0 10px; line-height: 24px; text-align: justify; }
.col ul { list-style: none; margin: 0; padding: 0; }
.col li { padding: 4px 0; }
.col a { color: #333; text-decoration: none; }
.col a:hover { color: blue; }
.more { display: block; text-align: right; color: #1a4f8b; }
.scroll { overflow: hidden; padding: 10px 0; border-top: 1px solid #d9ecff; }
.scroll .track { display: flex; width: __TRACKW__px; animation: scrollimg 14s linear infinite; }
.scroll .track .ph { flex: none; width: 180px; height: 120px; margin-right: 10px; }
@keyframes scrollimg { from { transform: translateX(0); } to { transform: translateX(-__SETW__px); } }
.footer { padding: 16px 0; text-align: center; background: #d9ecff; color: #e60039; font-size: 18px; }
</style>
</head>
<body>
<div class="wrap">
<!-- LOGO 区：换成自己设计的 logo 图片（logo.psd 导出的那张） -->
<div class="header">
<div class="logo">__LOGO__</div>
<form class="search" action="#" method="get">
<input type="text" name="keyword" placeholder="请输入搜索信息">
<button type="submit">搜索</button>
</form>
</div>
<!-- 导航区 -->
<nav class="nav">
<ul>
__NAV__
</ul>
</nav>
<!-- 新闻栏 -->
<div class="news"><strong>新闻栏：</strong><marquee behavior="scroll" scrollamount="6">__NEWS__</marquee></div>
<!-- 内容栏 -->
<div class="banner">
__BANNER_SLIDES__
</div>
<div class="cols">
__COLS__
</div>
<div class="scroll"><div class="track">__TRACK__</div></div>
<!-- 版权声明 -->
<footer class="footer">版权信息：__OWNER__</footer>
</div>
<script>
var n = 3, i = 0;
setInterval(function () {
    document.getElementById("banner" + i).className = "ph banner-slide";
    i = i + 1;
    if (i >= n) { i = 0; }
    document.getElementById("banner" + i).className = "ph banner-slide on";
}, 2000);
</script>
</body>
</html>
"""


def _col_html(cdef):
    title, kind = cdef["title"], cdef["kind"]
    out = ['<div class="col">', "<h2>%s</h2>" % title]
    if kind == "img":
        out.append(_ph("%s图片（请替换）" % title))
        out.append('<a class="more" href="#">&gt;&gt;More</a>')
    elif kind == "text":
        out.append("<p>%s</p>" % (cdef.get("text") or INTRO_TEXT))
        out.append('<a class="more" href="#">&gt;&gt;Read more</a>')
    else:
        out.append("<ul>")
        for it in (cdef.get("items") or SERVICE_LIST):
            out.append('<li><a href="#">%s</a></li>' % it)
        out.append("</ul>")
    out.append("</div>")
    return "\n".join(out)


def build_portal(topic, names=None, content=None):
    content = content or _content(topic)
    nav = _portal_nav(topic)
    track = "".join(_ph("滚动图片 %d（请替换）" % (i + 1)) for i in range(4)) * 2
    setw = 4 * 190
    cols = "\n".join(_col_html(c) for c in content["cols"])
    code = (PORTAL_TPL
            .replace("__TITLE__", content["title"])
            .replace("__PH_CSS__", PH_CSS)
            .replace("__NAV__", "\n".join(nav))
            .replace("__NEWS__", content["news"])
            .replace("__BANNER_SLIDES__", _banner_slides())
            .replace("__COLS__", cols)
            .replace("__TRACK__", track)
            .replace("__TRACKW__", str(setw * 2))
            .replace("__SETW__", str(setw))
            .replace("__LOGO__", _ph("LOGO（请替换）", "width:200px;height:64px"))
            .replace("__OWNER__", _owner(topic)))
    return code, []


VUE_TPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>通过不同的核心特性来完成视图与数据的交互</title>
<style>
* { box-sizing: border-box; }
__PH_CSS__
body { margin: 0; padding: 0; background: #f4f4f9; font-family: "Microsoft YaHei", Arial, sans-serif; color: #333; font-size: 14px; }
.wrap { width: 1024px; margin: 0 auto; background: #fff; padding: 20px; }
h1 { margin: 0 0 16px; font-size: 24px; color: #1a4f8b; }
.tip { margin: 0 0 16px; padding: 8px 12px; background: #eef3fb; color: #1a4f8b; }
.list { list-style: none; margin: 0 0 16px; padding: 0; display: flex; }
.list li { flex: 1; text-align: center; }
.list a { display: block; padding: 10px 0; color: #1a4f8b; text-decoration: none; border: 1px solid #9cc7ee; }
.list a.on { background: #1f6feb; color: #fff; }
.detail { display: flex; margin-bottom: 16px; }
.detail .ph { width: 260px; height: 160px; margin-right: 16px; }
.detail h2 { margin: 0 0 8px; font-size: 18px; }
.detail p { margin: 0 0 8px; line-height: 24px; }
.btn { padding: 6px 14px; margin-right: 8px; border: 1px solid #9cc7ee; background: #fff; cursor: pointer; }
.stat { margin: 0 0 8px; color: #1a4f8b; }
.search { margin: 0 0 16px; }
.search input { width: 200px; height: 28px; padding: 0 8px; border: 1px solid #9cc7ee; }
</style>
</head>
<body>
<div id="app" class="wrap">
<h1>{{ title }}</h1>
<p class="tip">{{ msg }}</p>
<!-- 章节列表：v-for 渲染，v-on 切换当前章节，v-bind 绑定 class -->
<ul class="list">
<li v-for="(item, i) in chapters" :key="i">
<a href="#" :class="{ on: current === i }" @click.prevent="select(i)">{{ item.name }}</a>
</li>
</ul>
<!-- 详情区：v-if / v-else 控制显示，v-bind 绑定链接 -->
<div class="detail" v-if="current >= 0">
<div class="ph">{{ chapters[current].name }}配图（请替换）</div>
<div>
<h2>{{ chapters[current].name }}</h2>
<p>{{ chapters[current].desc }}</p>
<p><a :href="chapters[current].link">{{ chapters[current].linkText }}</a></p>
</div>
</div>
<p v-else>请选择上方章节查看详情。</p>
<!-- 按钮区：v-on 绑定事件 -->
<p>
<button class="btn" v-on:click="prev">上一章</button>
<button class="btn" v-on:click="next">下一章</button>
<button class="btn" @click="toggleTip">显示/隐藏提示</button>
</p>
<!-- v-show 控制显示隐藏 -->
<p class="tip" v-show="showTip">提示：current 变化时，watch 会把章节名写进 document.title。</p>
<!-- 计算属性 -->
<p class="stat">共 {{ total }} 章，已读 {{ readCount }} 章，完成度 {{ percent }}%。</p>
<!-- v-model 双向绑定 -->
<form class="search" action="#" method="get">
<input type="text" v-model="keyword" placeholder="输入关键词筛选章节">
<button class="btn" type="submit">筛选</button>
</form>
<!-- v-for 渲染筛选结果 -->
<ul class="list">
<li v-for="(item, i) in filtered" :key="i">
<a href="#" @click.prevent="select(item.index)">{{ item.name }}</a>
</li>
</ul>
</div>
<script src="./__RUNTIME__"></script>
<script>
var app = new Vue({
    el: "#app",
    data: {
        title: "通过不同的核心特性来完成视图与数据的交互",
        msg: "本页用 Vue 2 演示数据驱动视图：双大括号、v-bind、v-on、v-if、v-show、v-for、computed、watch。",
        chapters: [
__CHAPTERS__
        ],
        current: 0,
        readList: [0],
        showTip: true,
        keyword: ""
    },
    computed: {
        total: function () { return this.chapters.length; },
        readCount: function () { return this.readList.length; },
        percent: function () { return Math.round(this.readCount * 100 / this.total); },
        filtered: function () {
            var kw = this.keyword;
            var out = [];
            for (var i = 0; i < this.chapters.length; i++) {
                if (kw === "" || this.chapters[i].name.indexOf(kw) >= 0) {
                    out.push({ name: this.chapters[i].name, index: i });
                }
            }
            return out;
        }
    },
    methods: {
        select: function (i) {
            this.current = i;
            if (this.readList.indexOf(i) < 0) { this.readList.push(i); }
        },
        prev: function () {
            if (this.current > 0) { this.current = this.current - 1; }
        },
        next: function () {
            if (this.current < this.total - 1) { this.current = this.current + 1; }
        },
        toggleTip: function () { this.showTip = !this.showTip; }
    },
    watch: {
        current: function (v) {
            var self = this;
            document.title = this.chapters[v].name + " - Vue 核心特性";
            setTimeout(function () {
                console.log("异步：已切换到 " + self.chapters[v].name);
            }, 300);
        }
    }
});
</script>
</body>
</html>
"""


def _runtime(names):
    """运行库路径：优先用清单里真实存在的那份 vue-2.7.16.min.js"""
    for n in (names or []):
        if n.rpartition("/")[2].lower() == "vue-2.7.16.min.js":
            return n
    return VUE_RUNTIME


def build_vue(topic, names=None):
    rows = []
    for (name, desc) in CHAPTERS:
        rows.append('            { name: "%s", desc: "%s", '
                    'link: "#", linkText: "查看示例" }' % (name, desc))
    runtime = _runtime(names)
    code = (VUE_TPL
            .replace("__PH_CSS__", PH_CSS)
            .replace("__RUNTIME__", runtime)
            .replace("__CHAPTERS__", ",\n".join(rows)))
    return code, [runtime]


LAST_PATH = ""


def try_build(mode, text, names=None, base=None, mockup=None, boxspec=None, stack=None):
    """命中就返回 (代码, 用到的文件清单)，不命中返回 ("", [])

    base 只用来找 内容.json；监听目录里的效果图不再自动套用。
    mockup 是显式给的效果图路径（截屏识别时浮窗传上来的），量得出版式就直接按它拼，
    不再要求题面里出现「门户」字样；题面明确要 Vue 时不覆盖，仍按 Vue 页拼。
    boxspec 是盒模型规格（字典，或放 boxes.json 的目录/文件路径），给了就按盒模型渲染：
    骨架照抄规格，内容仍走 _content；stack 显式指定优先，否则按 detect() 的规则定。
    """
    global LAST_PATH
    LAST_PATH = ""
    if mode != "web":
        return "", []
    text = text if boxspec else topic_only(text)
    kind = detect(text)
    spec = None
    try:
        import mockup_layout
        if mockup:
            spec = mockup_layout.analyze(mockup)
    except Exception:
        spec = None
    dirs = []
    if base:
        dirs.append(base)
    if mockup:
        dirs.append(os.path.dirname(os.path.abspath(mockup)))
    content = _content(text, dirs)
    if boxspec:
        import box_render
        bspec = boxspec if isinstance(boxspec, dict) else box_render.load_spec(str(boxspec))
        if bspec:
            requirement = str(bspec.get("requirement") or "")[:8000]
            if requirement and requirement not in text:
                text += "\n"+requirement
            if bspec.get("brand"):
                text = "企业名称："+str(bspec["brand"])[:32]+"。"+text
            content = _content(text, dirs)
            st = stack if stack in ("html", "vue") else ("vue" if kind == "vue" else "html")
            built, used = box_render.build(bspec, text, content, names, stack=st)
            if built:
                LAST_PATH = "boxspec"
                return built, used
    if spec and kind != "vue":
        LAST_PATH = "mockup"
        return build_portal_spec(spec, text, names, content)
    if kind == "vue":
        if re.search(r"vue\s*3|Vue\.createApp", text, re.I):
            return "", []  # 不把 Vue 3 自定义页面交给 Vue 2 拼装器
        return build_vue(text, names)
    if kind == "portal":
        return build_portal(text, names, content)
    return "", []


# ---------------------------------------------------------------- 效果图驱动
# 感知层（mockup_layout.perceive）只出「哪里有什么」，这里按它量出来的尺寸、颜色、
# 列数、导航项数拼页面；量不出来（spec 为 None）时调用方退回上面的固定模板。

SPEC_TPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<style>
* { box-sizing: border-box; }
__PH_CSS__
body { margin: 0; padding: 0; background: #f4f4f9; font-family: "Microsoft YaHei", Arial, sans-serif; color: #333; font-size: 12px; }
.wrap { width: __W__px; margin: 0 auto; background: #fff; }
.header { position: relative; height: __HEAD_H__px; background: linear-gradient(__HEAD_TOP__, __HEAD_BOTTOM__); }
.logo { position: absolute; left: __LOGO_X__px; top: __LOGO_Y__px; width: __LOGO_W__px; height: __LOGO_H__px; line-height: __LOGO_H__px; color: __LOGO_C__; font-size: 46px; font-weight: bold; text-align: center; }
.search { position: absolute; left: __SEARCH_X__px; top: __SEARCH_Y__px; width: __SEARCH_W__px; height: __SEARCH_H__px; margin: 0; display: flex; background: #fff; border: 1px solid #9cc7ee; border-radius: __SEARCH_R__px; overflow: hidden; }
.search input { flex: 1; min-width: 0; border: 0; outline: 0; padding: 0 8px; font-size: 12px; }
.search button { flex: none; border: 0; background: #fff; padding: 0 8px; cursor: pointer; color: #1a4f8b; }
.nav { position: absolute; left: __NAV_X__px; top: __NAV_Y__px; width: __NAV_W__px; height: __NAV_H__px; }
.nav ul { list-style: none; margin: 0; padding: 0; display: flex; height: 100%; }
.nav li { flex: 1; text-align: center; }
.nav a { display: block; height: 100%; line-height: __NAV_H__px; font-size: 14px; color: __NAV_C__; text-decoration: none; border: 1px solid #6f9fd6; margin-left: -1px; background: linear-gradient(#f6faff, #cfe2f7); }
.nav li:first-child a { color: __NAV_ON__; margin-left: 0; }
.nav a:hover { color: blue; }
.news { position: absolute; left: 0; top: __NEWS_Y__px; width: 100%; height: __NEWS_H__px; line-height: __NEWS_H__px; display: flex; background: #eef6ff; border-top: 1px solid #9cc7ee; color: #1a4f8b; }
.news strong { flex: none; padding: 0 10px; }
.news marquee { flex: 1; }
.banner { position: relative; height: __BANNER_H__px; overflow: hidden; background: #eef3fb; }
.banner .ph { position: absolute; left: 0; top: 0; width: 100%; height: 100%; display: none; }
.banner .ph.on { display: flex; }
.sep { background: #9cc7ee; }
.cols { display: flex; height: __COLS_H__px; background: __COLS_BG__; }
.col { position: relative; flex: none; }
.col:last-child { flex: 1; }
.vsep { flex: none; }
.col h2 { position: absolute; margin: 0; font-size: 14px; line-height: 14px; color: __TITLE_C__; }
.col .body { position: absolute; }
.col p { margin: 0; line-height: 22px; text-align: justify; }
.col ul { list-style: none; margin: 0; padding: 0; }
.col li { line-height: 22px; }
.col a { color: #333; text-decoration: none; }
.col a:hover { color: blue; }
.col .more { position: absolute; color: __MORE_C__; text-decoration: none; }
.scroll { height: __SCROLL_H__px; overflow: hidden; background: __SCROLL_BG__; }
.scroll .track { display: flex; width: __TRACK_W__px; animation: scrollimg 14s linear infinite; }
.scroll .set { position: relative; flex: none; width: __W__px; height: 100%; }
.scroll .set .ph { position: absolute; }
@keyframes scrollimg { from { transform: translateX(0); } to { transform: translateX(-__W__px); } }
.footer { height: __FOOT_H__px; line-height: __FOOT_H__px; text-align: center; background: __FOOT_BG__; color: __FOOT_C__; font-size: 28px; }
</style>
</head>
<body>
<div class="wrap">
<!-- LOGO 区：换成自己用 PS 做的 logo 图片（logo.psd 导出的那张） -->
<div class="header">
<div class="logo">__LOGO__</div>
<form class="search" action="#" method="get">
<input type="text" name="keyword" placeholder="请输入搜索信息">
<button type="submit">搜索</button>
</form>
<nav class="nav">
<ul>
__NAV__
</ul>
</nav>
<!-- 新闻栏：滚动文字 -->
<div class="news"><strong>新闻栏：</strong><marquee behavior="scroll" scrollamount="6">__NEWS__</marquee></div>
</div>
<!-- 内容栏：轮播图 + 四列 + 滚动图片 -->
__BODY__
</div>
<script>
var n = 3, i = 0;
setInterval(function () {
    document.getElementById("banner" + i).className = "ph banner-slide";
    i = i + 1;
    if (i >= n) { i = 0; }
    document.getElementById("banner" + i).className = "ph banner-slide on";
}, 2000);
</script>
</body>
</html>
"""


def _px(v):
    return "%dpx" % int(round(v))


def _sep_between(seps, y_top, y_bottom):
    """两段之间的那条分隔线：取落在两段之间的那条，量不到就给一条默认的"""
    for s in seps:
        if y_top < s["y"] <= y_bottom:
            return s
    return {"y": 0, "h": 1, "color": "#9cc7ee"}


def _col_body(cdef, col):
    """一列的正文：按效果图量出的位置放占位块 / 文字 / 列表"""
    kind, title = cdef["kind"], cdef["title"]
    band_y0 = col["_band_y0"]
    band_h = col["_band_y1"] - band_y0 + 1
    body = col.get("body")
    img = col.get("image")
    out = []
    top = (body["y0"] - band_y0) if body else 0
    if kind == "img":
        if img:
            out.append(_ph("%s图片（请替换）" % title,
                           "position:absolute;left:%s;top:%s;width:%s;height:%s"
                           % (_px(img["x"] - col["x0"]), _px(img["y"] - band_y0),
                              _px(img["w"]), _px(img["h"]))))
        else:                                   # 效果图里这列没量到图：给默认占位框
            out.append(_ph("%s图片（请替换）" % title,
                           "position:absolute;left:15px;top:34px;width:%s;height:%s"
                           % (_px(col["w"] - 30), _px(max(40, band_h - 64)))))
        return "\n".join(out)
    left = (img["x"] - col["x0"]) if img else 15
    if kind == "text":
        if img:
            out.append(_ph("%s配图（请替换）" % title,
                           "position:absolute;left:%s;top:%s;width:%s;height:%s"
                           % (_px(left), _px(img["y"] - band_y0),
                              _px(img["w"]), _px(img["h"]))))
            out.append('<div class="body" style="left:%s;top:%s;width:%s;padding-left:%s">'
                       % (_px(left), _px(top), _px(col["w"] - left - 8), _px(img["w"] + 8)))
        else:
            out.append('<div class="body" style="left:%s;top:%s;width:%s">'
                       % (_px(left), _px(top), _px(col["w"] - left - 8)))
        out.append("<p>%s</p>" % (cdef.get("text") or INTRO_TEXT))
        out.append("</div>")
        return "\n".join(out)
    out.append('<div class="body" style="left:%s;top:%s;width:%s">'
               % (_px(left), _px(top), _px(col["w"] - left - 8)))
    out.append("<ul>")
    for it in (cdef.get("items") or SERVICE_LIST):
        out.append('<li><a href="#">%s</a></li>' % it)
    out.append("</ul>")
    out.append("</div>")
    return "\n".join(out)


def build_portal_spec(spec, topic, names=None, content=None):
    """效果图规格 → 门户页代码；返回 (代码, 用到的文件清单)"""
    content = content or _content(topic)
    W = spec["w"]
    head = spec["header"]
    nav = head["nav"]
    logo_box = head.get("logo") or {"x": 20, "y": 10, "w": 200, "h": 60, "color": "#e60039"}
    search_box = head.get("search") or {"x": max(0, W - 240), "y": 12, "w": 200, "h": 28}
    cols = spec["columns"]
    scroll = spec["scroll"]
    foot = spec["footer"]
    seps = spec.get("seps") or []

    nav_html = _portal_nav(topic, len(nav["items"]))
    col_html = []
    ccols = content["cols"]
    for i, col in enumerate(cols["cols"]):
        cdef = ccols[i % len(ccols)]
        title, kind = cdef["title"], cdef["kind"]
        col["_band_y0"] = cols["y0"]
        col["_band_y1"] = cols["y1"]
        t = col.get("title") or {"x": col["x0"] + 15, "y0": cols["y0"] + 10, "y1": cols["y0"] + 22,
                                 "color": "#000000"}
        m = col.get("more") or {"x": col["x1"] - 80, "y0": cols["y1"] - 30, "y1": cols["y1"] - 20,
                                "w": 80, "color": "#333333"}
        body = _col_body(cdef, col)
        col_html.append(
            '<div class="col" style="width:%s">\n'
            '<h2 style="left:%s;top:%s">%s</h2>\n%s\n'
            '<a class="more" href="#" style="right:%s;top:%s">&gt;&gt;%s</a>\n</div>'
            % (_px(col["w"]), _px(t["x"] - col["x0"]), _px(t["y0"] - cols["y0"]), title, body,
               _px(col["x1"] - (m["x"] + m["w"] - 1)), _px(m["y0"] - cols["y0"]),
               "More" if kind == "img" else "Read more"))
    vseps = cols.get("vsep") or []
    body_parts = []
    for i in range(len(col_html)):
        body_parts.append(col_html[i])
        if i < len(vseps):
            body_parts.append('<div class="vsep" style="width:%s;background:%s"></div>'
                              % (_px(vseps[i]["w"]), vseps[i]["color"]))
    cols_html = ('<div class="cols">\n%s\n</div>' % "\n".join(body_parts)) if col_html else ""

    sets = []
    for _ in range(2):
        items_html = []
        for j, it in enumerate(scroll["items"]):
            items_html.append(_ph("滚动图片 %d（请替换）" % (j + 1),
                                  "position:absolute;left:%s;top:%s;width:%s;height:%s"
                                  % (_px(it["x"]), _px(it["y"] - scroll["y0"]),
                                     _px(it["w"]), _px(it["h"]))))
        sets.append('<div class="set">\n%s\n</div>' % "\n".join(items_html))
    scroll_html = '<div class="scroll">\n<div class="track">\n%s\n</div>\n</div>' % "\n".join(sets)

    bands = [("banner", spec["banner"]), ("cols", cols), ("scroll", scroll), ("footer", foot)]
    bands.sort(key=lambda b: b[1]["y0"])
    out, prev_y1 = [], None
    for name, band in bands:
        if prev_y1 is not None:
            s = _sep_between(seps, prev_y1, band["y0"])
            out.append('<div class="sep" style="height:%s;background:%s"></div>' % (_px(s["h"]), s["color"]))
        if name == "banner":
            out.append('<div class="banner">\n%s\n</div>' % _banner_slides())
        elif name == "cols":
            out.append(cols_html)
        elif name == "scroll":
            out.append(scroll_html)
        else:
            out.append('<footer class="footer">版权信息：%s</footer>' % _owner(topic))
        prev_y1 = band["y1"]

    code = (SPEC_TPL
            .replace("__W__", str(W))
            .replace("__HEAD_H__", str(head["h"]))
            .replace("__HEAD_TOP__", head["bg_top"])
            .replace("__HEAD_BOTTOM__", head["bg_bottom"])
            .replace("__LOGO_X__", str(logo_box["x"]))
            .replace("__LOGO_Y__", str(logo_box["y"]))
            .replace("__LOGO_W__", str(logo_box["w"]))
            .replace("__LOGO_H__", str(logo_box["h"]))
            .replace("__LOGO_C__", logo_box["color"])
            .replace("__SEARCH_X__", str(search_box["x"]))
            .replace("__SEARCH_Y__", str(search_box["y"]))
            .replace("__SEARCH_W__", str(search_box["w"]))
            .replace("__SEARCH_H__", str(search_box["h"]))
            .replace("__SEARCH_R__", str(search_box["h"] // 2))
            .replace("__NAV_X__", str(nav["x"]))
            .replace("__NAV_Y__", str(nav["y0"]))
            .replace("__NAV_W__", str(nav["w"]))
            .replace("__NAV_H__", str(nav["y1"] - nav["y0"] + 1))
            .replace("__NAV_C__", nav["items"][-1]["color"])
            .replace("__NAV_ON__", nav["items"][0]["color"])
            .replace("__NEWS_Y__", str(head["h"] - 22))
            .replace("__NEWS_H__", "22")
            .replace("__BANNER_H__", str(spec["banner"]["h"]))
            .replace("__COLS_H__", str(cols["h"]))
            .replace("__COLS_BG__", cols["bg"])
            .replace("__TITLE_C__", (cols["cols"][0].get("title") or {}).get("color", "#000000"))
            .replace("__MORE_C__", (cols["cols"][0].get("more") or {}).get("color", "#333333"))
            .replace("__SCROLL_H__", str(scroll["h"]))
            .replace("__SCROLL_BG__", scroll["bg"])
            .replace("__TRACK_W__", str(W * 2))
            .replace("__FOOT_H__", str(foot["h"]))
            .replace("__FOOT_BG__", foot["bg"])
            .replace("__FOOT_C__", foot["text"]["color"])
            .replace("__PH_CSS__", PH_CSS)
            .replace("__LOGO__", _ph("LOGO（请替换）", "width:100%;height:100%"))
            .replace("__TITLE__", content["title"])
            .replace("__NAV__", "\n".join(nav_html))
            .replace("__NEWS__", content["news"])
            .replace("__BODY__", "\n".join(out)))
    return code, []
