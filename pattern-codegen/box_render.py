# -*- coding: utf-8 -*-
"""盒模型规格（boxes.json）→ 网页代码。

骨架完全照抄 JSON：坐标、层级、每个盒模型的 type 结构都不交给模型。
内容走 assembler 的文案三级回退（题面 > 内容.json > 内置默认）。
盒模型自带 ai 字段（编辑器里逐个下指令生成的内容）时优先用它：文字=text、列表=items、导航=nav、滚动文字=news。
技术栈由 stack 决定：html（默认）或 vue（同一副骨架换 Vue 外衣）。
图片位/轮播图/滚动图片默认输出预留好的 <img class="ph" src="">，导出后只需在 src 里填图片路径；显式传 images 时按映射直接填好路径。
有子级的盒模型按容器渲染：只输出子级，不输出自身的类型内容。
盒模型给了 bg 就写进内联 background（颜色或渐变），编辑器读入保存会原样保留。
列表项前缀取内容里的 marker（如 ">>"），默认不加。
导航超链接按题面点名区分：空链接 href="#"、新窗口 target="_blank"、刷新当前页 href=""。
标题/搜索框/分隔线/页脚是结构件：标题用盒模型名，页脚用 assembler 的学号姓名，都不占内容列。
ai 字段还能调细节：轮播图 slides、滚动图片 track、搜索框 placeholder/button、页脚 text，没给就用缺省值。
vue 栈把题面点名的 Vue 特性一次做齐：搜索框 v-model + v-on:submit、watch 限长、computed 出提示、轮播图 v-on:click 手动切换。
凡是导出后还要自己动手的地方，代码里都留了一行「怎么改」的注释。
"""
import json
import re
import os
import shutil

import assembler

TYPES = ("图片位", "文字", "导航", "列表", "轮播图", "滚动文字", "滚动图片",
         "标题", "搜索框", "分隔线", "页脚")
SLIDES = 3
TRACK = 6


def _esc(s):
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _fill_attr(b):
    f = b.get("fill") or {}
    if f.get("mode") == "auto":
        return "auto"
    return ",".join(k for k in ("up", "down", "left", "right") if f.get(k))


def _marker(col):
    """列表项前缀：内容里给了 marker 才输出，默认不加"""
    mk = str(col.get("marker") or "").strip()
    return '<span class="mk">%s</span>' % _esc(mk) if mk else ""


def _nav_count(w):
    return max(2, min(7, int(round(w / 100.0))))


def _nav_li(ctx, name):
    href, target = ctx.nav_link(name)
    extra = ' target="%s"' % _esc(target) if target else ""
    return '<li><a href="%s"%s>%s</a></li>' % (_esc(href), extra, _esc(name))


def _pick_images(images, b, boxid):
    """映射按盒模型名或 id 取；值可以是路径，也可以是路径列表"""
    if not images:
        return []
    for k in (b.get("name"), boxid):
        v = images.get(k)
        if v:
            got = [v] if isinstance(v, str) else list(v)
            return [str(x).strip() for x in got if str(x).strip()]
    return []


def _ai(b):
    """盒模型自带的 AI 内容（编辑器里逐个下指令生成的结构化内容）；没有就返回 None"""
    a = b.get("ai")
    return a if isinstance(a, dict) else None


def _ai_list(a, key):
    if not a or not isinstance(a.get(key), list):
        return []
    return [str(x).strip() for x in a[key] if str(x).strip()]


def _ai_text(a, key):
    return str((a or {}).get(key) or "").strip()


def _ai_num(a, key, lo, hi):
    """ai 里的数字项（张数之类）：不是整数或超出范围就当没给"""
    try:
        v = int(str((a or {}).get(key)).strip())
    except (TypeError, ValueError):
        return 0
    return v if lo <= v <= hi else 0


STATIC_TYPES = ("标题", "搜索框", "分隔线", "页脚")
SLIDES_TIP = ('<!-- 轮播图 %d 张：要改张数就在 boxes.json 的这个盒模型里加 "ai": {"slides": 4} 重新导出，'
              '或照下面的标签增删并同步改脚本里的张数 -->\n')
SCROLL_TIP = ('<!-- 滚动图片 %d 张：张数在 boxes.json 的这个盒模型里加 "ai": {"track": 8} 改；'
              '这里只排了一份，滚到末尾会跳回开头，要无缝就把下面这行标签整段复制一份接在后面 -->\n')
SEARCH_TIP_HTML = ('<!-- 改提示文字/按钮文字：在 boxes.json 的这个盒模型里加 '
                   '"ai": {"placeholder": "…", "button": "…"} 重新导出 -->\n')
SEARCH_TIP_VUE = ('<!-- 表单已绑 Vue：v-model 接 keyword、watch 限 12 字、computed 出 searchTip'
                  '（鼠标停在输入框上可见）、回车走 doSearch；'
                  '改文案在 boxes.json 的这个盒模型里加 "ai": {"placeholder": "…", "button": "…"} -->\n')
FOOT_TIP = ('<!-- 改版权文字：直接改下面这行，或在 boxes.json 的这个盒模型里加 '
            '"ai": {"text": "版权信息：×××"} 重新导出 -->\n')


def _search_form(b, ctx, vue=False):
    a = _ai(b)
    ph = _ai_text(a, "placeholder") or "请输入搜索信息"
    btn = _ai_text(a, "button") or "搜索"
    if vue:
        ctx.search_used = True
        return (SEARCH_TIP_VUE
                + '<form class="search" action="#" method="get" v-on:submit.prevent="doSearch">'
                  '<input type="text" name="keyword" placeholder="%s" v-model="keyword" v-bind:title="searchTip">'
                  '<button type="submit">%s</button></form>' % (_esc(ph), _esc(btn)))
    return (SEARCH_TIP_HTML
            + '<form class="search" action="#" method="get">'
              '<input type="text" name="keyword" placeholder="%s">'
              '<button type="submit">%s</button></form>' % (_esc(ph), _esc(btn)))


def _static_block(b, ctx, vue=False):
    """结构性小件：两套技术栈共用同一段静态标记，不占内容列"""
    t = b.get("type")
    if t == "标题":
        return '<h2 class="hd">%s</h2>' % _esc(b.get("name"))
    if t == "搜索框":
        return _search_form(b, ctx, vue)
    if t == "分隔线":
        return '<div class="sep"></div>'
    txt = _ai_text(_ai(b), "text")
    if txt:
        return '<footer class="foot">%s</footer>' % _esc(txt)
    return (FOOT_TIP + '<footer class="foot">版权信息：%s</footer>'
            % _esc(assembler._owner(ctx.topic)))


class _Ctx(object):
    def __init__(self, content, topic, names):
        self.content = content
        self.topic = topic
        self.names = names or []
        self.cols = content.get("cols") or []
        self.col_i = 0
        self.banners = []
        nav = content.get("nav")
        self.nav_explicit = isinstance(nav, list) and bool(nav)
        if self.nav_explicit:
            self.nav_items = [str(x).strip() for x in nav if str(x).strip()]
        else:
            self.nav_items = assembler._nav_items(topic)[0]
        import re
        self.model = 'model.html' if 'model.html' in (topic or '').lower() else ''
        labels = re.search(r'导航(?:栏|菜单)?[：:]\s*([^。；\n]+)', topic or '')
        if labels:
            items = [n.strip() for n in re.split('[、，,|]', labels[1]) if n.strip()]
            if len(items) >= 2 and all(len(n) <= 16 for n in items):
                self.nav_items, self.nav_explicit = items, True
        from site_template import exam_links
        self.rules = exam_links(topic or "")
        self.nav_newwin, self.nav_reload = assembler._special_links(topic)[1:]
        self.nav_used = False
        self.search_used = False
        self.ai = {}

    def nav_link(self, name):
        """按题面要求给 (href, target)：空链接 / 新窗口 / 刷新当前页"""
        if name in self.rules:
            href, attrs = self.rules[name]
            return href, "_blank" if "_blank" in attrs else "_self"
        if name and name == self.nav_newwin:
            return self.model or "#", "_blank"
        if name and name == self.nav_reload:
            return self.model, ""
        return "#", ""

    def nav_links(self):
        """Vue 用：只把有特殊要求的导航项写成映射，其余走默认空链接"""
        out = {}
        for name in (self.nav_newwin, self.nav_reload, *self.rules):
            if name:
                href, target = self.nav_link(name)
                out[name] = {"href": href, "target": target}
        return out

    def next_col(self):
        if not self.cols:
            return 0, {}
        i = self.col_i % len(self.cols)
        self.col_i += 1
        return i, self.cols[i]

    def nav_n(self, b):
        return len(self.nav_items) if self.nav_explicit else _nav_count(b.get("w") or 0)


def _outer(b, boxid, z):
    pos = b.get("pos") or "static"
    style = "left:%dpx;top:%dpx;width:%dpx;height:%dpx;z-index:%d" % (
        int(b.get("x") or 0), int(b.get("y") or 0), int(b.get("w") or 0), int(b.get("h") or 0), z)
    attrs = (' class="bx bx-%s" id="%s" data-name="%s" data-type="%s" data-pos="%s"'
             % (_esc(pos), boxid, _esc(b.get("name")), _esc(b.get("type")), _esc(pos)))
    fill = _fill_attr(b)
    if fill:
        attrs += ' data-fill="%s"' % fill
    bg = str(b.get("bg") or "").strip()
    if bg:
        style += ";background:" + _esc(bg)
        attrs += ' data-bg="%s"' % _esc(bg)
    note = ("<!-- 盒模型 %s（%s） %d,%d %d×%d -->"
            % (_esc(b.get("name")), _esc(b.get("type")), int(b.get("x") or 0), int(b.get("y") or 0),
               int(b.get("w") or 0), int(b.get("h") or 0)))
    return "%s\n<div%s style=\"%s\">" % (note, attrs, style)


def _img(src, alt):
    return '<img class="ph-img" src="%s" alt="%s">' % (_esc(src), _esc(alt))


def _scroll_cells(b, imgs):
    """滚动图片按张数均分盒模型宽度；两遍是为了让 -50% 的循环无缝"""
    n = len(imgs)
    w = max(1, int((b.get("w") or 0) / n))
    cells = "".join('<div class="cell" style="width:%dpx">%s</div>'
                    % (w, _img(imgs[k], "滚动图片 %d" % (k + 1))) for k in range(n))
    return cells + cells


def _inner_html(b, ctx, boxid, imgs):
    t = b.get("type")
    if t in STATIC_TYPES:
        return _static_block(b, ctx)
    if t == "图片位":
        if imgs:
            return '<div class="ph-wrap">%s</div>' % _img(imgs[0], b.get("name"))
        return '<img class="ph" src="" alt="%s">' % _esc(b.get("name") or "图片位")
    if t == "文字":
        txt = _ai_text(_ai(b), "text")
        if txt:
            return '<div class="tx"><p>%s</p></div>' % _esc(txt)
        _, col = ctx.next_col()
        return '<div class="tx"><p>%s</p></div>' % _esc(col.get("text") or assembler.INTRO_TEXT)
    if t == "列表":
        mine = _ai_list(_ai(b), "items")
        if mine:
            return '<div class="list"><ul>%s</ul></div>' % "".join(
                "<li>%s</li>" % _esc(x) for x in mine)
        _, col = ctx.next_col()
        items = col.get("items") or list(assembler.SERVICE_LIST)
        mk = _marker(col)
        return '<div class="list"><ul>%s</ul></div>' % "".join(
            "<li>%s%s</li>" % (mk, _esc(x)) for x in items)
    if t == "导航":
        mine = _ai_list(_ai(b), "nav")
        ctx.nav_used = True
        items = mine or ctx.nav_items[:ctx.nav_n(b)]
        return '<nav class="nav"><ul>%s</ul></nav>' % "".join(
            _nav_li(ctx, x) for x in items)
    if t == "轮播图":
        n = len(imgs) or _ai_num(_ai(b), "slides", 1, 12) or SLIDES
        cls = "ph-img" if imgs else "ph"
        ctx.banners.append((boxid, n, cls, imgs))
        if imgs:
            slides = "".join('<img class="ph-img%s" id="%s-%d" src="%s" alt="轮播图 %d">'
                             % (" on" if k == 0 else "", boxid, k, _esc(imgs[k]), k + 1)
                             for k in range(n))
        else:
            slides = "".join(
                '<img class="ph%s" id="%s-%d" src="" alt="轮播图 %d">'
                % (" on" if k == 0 else "", boxid, k, k + 1) for k in range(n))
        return (SLIDES_TIP % n if not imgs else "") + '<div class="banner">%s</div>' % slides
    if t == "滚动文字":
        news = _ai_text(_ai(b), "news") or ctx.content.get("news") or assembler.NEWS_TEXT
        return ('<div class="news"><strong>新闻栏：</strong>'
                '<marquee behavior="scroll" scrollamount="6">%s</marquee></div>'
                % _esc(news))
    if t == "滚动图片":
        if imgs:
            return '<div class="scroll"><div class="track">%s</div></div>' % _scroll_cells(b, imgs)
        n = _ai_num(_ai(b), "track", 1, 20) or TRACK
        return (SCROLL_TIP % n + '<div class="scroll"><div class="track">%s</div></div>'
                % "".join('<img class="ph" src="" alt="滚动图片 %d">' % (k + 1) for k in range(n)))
    return '<div class="ph" style="width:100%%;height:100%%">%s</div>' % _esc(t or "未知类型")


def _inner_vue(b, ctx, boxid, imgs):
    t = b.get("type")
    if t in STATIC_TYPES:
        return _static_block(b, ctx, vue=True)
    if t == "图片位":
        if imgs:
            return '<div class="ph-wrap">%s</div>' % _img(imgs[0], b.get("name"))
        return '<img class="ph" src="" alt="%s">' % _esc(b.get("name") or "图片位")
    if t == "文字":
        txt = _ai_text(_ai(b), "text")
        if txt:
            ctx.ai[boxid] = {"text": txt}
            return '<div class="tx"><p>{{ ai[\'%s\'].text }}</p></div>' % boxid
        i, col = ctx.next_col()
        return '<div class="tx"><p>{{ cols[%d].text }}</p></div>' % i
    if t == "列表":
        mine = _ai_list(_ai(b), "items")
        if mine:
            ctx.ai[boxid] = {"items": mine}
            return ('<div class="list"><ul><li v-for="(item, k) in ai[\'%s\'].items" :key="k">'
                    '{{ item }}</li></ul></div>' % boxid)
        i, col = ctx.next_col()
        return ('<div class="list"><ul><li v-for="(item, k) in cols[%d].items" :key="k">'
                '%s{{ item }}</li></ul></div>' % (i, _marker(col)))
    if t == "导航":
        ctx.nav_used = True
        mine = _ai_list(_ai(b), "nav")
        if mine:
            ctx.ai[boxid] = {"nav": mine}
            return ('<nav class="nav"><ul><li v-for="(item, k) in ai[\'%s\'].nav" :key="k">'
                    '<a :href="navHref(item)" :target="navTarget(item)">{{ item }}</a>'
                    '</li></ul></nav>' % boxid)
        n = ctx.nav_n(b)
        return ('<nav class="nav"><ul><li v-for="(item, k) in nav.slice(0, %d)" :key="k">'
                '<a :href="navHref(item)" :target="navTarget(item)">{{ item }}</a>'
                '</li></ul></nav>' % n)
    if t == "轮播图":
        n = len(imgs) or _ai_num(_ai(b), "slides", 1, 12) or SLIDES
        ctx.banners.append((boxid, n, "ph-img" if imgs else "ph", imgs))
        if imgs:
            return ('<div class="banner"><img class="ph-img" v-for="(src, k) in banner_%s" :key="k" '
                    ':src="src" v-show="slide_%s === k" alt="轮播图" v-on:click="next_%s"></div>'
                    % (boxid, boxid, boxid))
        slides = "".join(
            '<img class="ph" id="%s-%d" src="" alt="轮播图 %d" v-show="slide_%s === %d"'
            ' v-on:click="next_%s">' % (boxid, k, k + 1, boxid, k, boxid) for k in range(n))
        return (SLIDES_TIP % n if not imgs else "") + '<div class="banner">%s</div>' % slides
    if t == "滚动文字":
        news = _ai_text(_ai(b), "news")
        if news:
            ctx.ai[boxid] = {"news": news}
            return ('<div class="news"><strong>新闻栏：</strong>'
                    '<marquee behavior="scroll" scrollamount="6">{{ ai[\'%s\'].news }}</marquee></div>'
                    % boxid)
        return ('<div class="news"><strong>新闻栏：</strong>'
                '<marquee behavior="scroll" scrollamount="6">{{ news }}</marquee></div>')
    if t == "滚动图片":
        if imgs:
            return '<div class="scroll"><div class="track">%s</div></div>' % _scroll_cells(b, imgs)
        n = _ai_num(_ai(b), "track", 1, 20) or TRACK
        return (SCROLL_TIP % n + '<div class="scroll"><div class="track">%s</div></div>'
                % "".join('<img class="ph" src="" alt="滚动图片 %d">' % (k + 1)
                          for k in range(n)))
    return '<div class="ph" style="width:100%%;height:100%%">%s</div>' % _esc(t or "未知类型")


CSS = """* { box-sizing: border-box; }
__PH_CSS__
body { margin: 0; padding: 0; background: #f4f4f9; font-family: "Microsoft YaHei", Arial, sans-serif; color: #333; font-size: 14px; }
.page { position: relative; width: __W__px; height: __H__px; margin: 0 auto; background: #fff; overflow: hidden; }
.bx { position: absolute; }
.tx { width: 100%; height: 100%; overflow: hidden; line-height: 24px; text-align: justify; }
.tx p { margin: 0; }
.list { width: 100%; height: 100%; overflow: hidden; }
.list ul { list-style: none; margin: 0; padding: 0; }
.list li { line-height: 26px; }
.list .mk { color: #1a4f8b; margin-right: 4px; }
.nav { width: 100%; height: 100%; background: #eef6ff; border: 1px solid #9cc7ee; }
.nav ul { list-style: none; margin: 0; padding: 0; display: flex; height: 100%; }
.nav li { flex: 1; }
.nav a { display: flex; align-items: center; justify-content: center; height: 100%; color: #1a4f8b; text-decoration: none; border-right: 1px solid #9cc7ee; }
.nav li:last-child a { border-right: 0; }
.nav a:hover { color: blue; }
.banner { position: relative; width: 100%; height: 100%; overflow: hidden; background: #eef3fb; }
.banner .ph { position: absolute; left: 0; top: 0; width: 100%; height: 100%; }
__BANNER_CSS__
__IMG_CSS__
.news { display: flex; align-items: center; width: 100%; height: 100%; padding: 0 10px; background: #f7fbff; color: #1a4f8b; }
.news strong { flex: none; margin-right: 10px; }
.news marquee { flex: 1; }
.scroll { width: 100%; height: 100%; overflow: hidden; }
.scroll .track { display: flex; height: 100%; animation: scrollimg 14s linear infinite; }
.scroll .track .ph { flex: none; width: 180px; height: 100%; margin-right: 10px; }
@keyframes scrollimg { from { transform: translateX(0); } to { transform: translateX(-50%); } }
.hd { margin: 0; font-size: 16px; line-height: 24px; color: #1a4f8b; }
.search { display: flex; width: 100%; height: 100%; margin: 0; background: #fff; border: 1px solid #9cc7ee; border-radius: 11px; overflow: hidden; }
.search input { flex: 1; min-width: 0; border: 0; outline: 0; padding: 0 8px; font-size: 12px; }
.search button { flex: none; border: 0; background: #fff; padding: 0 8px; cursor: pointer; color: #1a4f8b; }
.sep { width: 100%; height: 100%; background: #75b7fa; }
.foot { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; background: #334e68; color: white; font-size: 14px; }"""

BANNER_CSS_HTML = ".banner .ph { display: none; }\n.banner .ph.on { display: block; }"
BANNER_CSS_VUE = ".banner .ph { display: block; }"
BANNER_IMG_HTML = ".banner .ph-img { display: none; }\n.banner .ph-img.on { display: block; }"
BANNER_IMG_VUE = ".banner .ph-img { display: block; }"
# 有真图时才追加：图片一律等比缩放（不拉伸失真），在盒模型里居中
IMG_CSS = """.ph-wrap { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; overflow: hidden; }
.ph-img { display: block; max-width: 100%; max-height: 100%; }
.banner { display: flex; align-items: center; justify-content: center; }
.banner .ph-img { width: 100%; height: auto; max-width: none; max-height: none; }
.scroll .cell { flex: none; height: 100%; display: flex; align-items: center; justify-content: center; overflow: hidden; }"""

# 预留图片位：填了 src 就是干净图片，src 还空着才显示虚线占位框
PH_IMG_CSS = """img.ph { display: block; width: 100%; height: 100%; object-fit: cover; border: 0; background: none; }
img.ph:not([src]), img.ph[src=""] { border: 1px dashed #6f9fd6; background: #cfe2f7; color: #1a4f8b; font-size: 14px; }"""


def _banner_animation(banners):
    rules = []
    for bid, count, cls, _ in banners:
        if count < 2:
            continue
        rules.append("@keyframes cycle-%s{0%%{opacity:1}%.6f%%,100%%{opacity:0}}" % (bid,100/count))
        rules.append("#%s .banner img{display:block;position:absolute;inset:0;width:100%%;height:100%%;"
                     "object-fit:cover;opacity:0;animation:cycle-%s %ds steps(1,end) infinite}" % (bid,bid,count*3))
        for i in range(1,count):
            rules.append("#%s .banner img:nth-child(%d){animation-delay:%ds}" % (bid,i+1,i*3))
        rules.append("#%s .banner:hover img{animation-play-state:paused}" % bid)
    return "\n".join(rules)


def _fill_layout(spec, topic, names, content, images):
    """只向用户画出的叶节点填内容，保留已有 AI 文案及手动图片映射。"""
    from copy import deepcopy
    from site_plan import SitePlan
    boxes = deepcopy(spec["boxes"])
    media = dict(images or {})
    files = sorted(set(str(n).replace("\\","/") for n in names or []))
    excluded = set(re.findall(r"(?:排除|禁用|不用)[^。；\n]*?([\w.-]+\.(?:jpg|png|webp|jpeg))",topic,re.I))
    pics = [n for n in files if re.match(r"^(?:images?/|img/|assets/)[^/]+\.(?:jpe?g|png|webp|gif|svg)$",n,re.I)
            and os.path.basename(n) not in excluded and not re.search("效果图|参考图",n)]
    logos = sorted([n for n in pics if re.search("logo|标志",n,re.I)],key=lambda n:not n.lower().endswith(".png"))
    banners = [n for n in pics if re.search("banner|hero|轮播|横幅",n,re.I)]
    photos = [n for n in pics if n not in logos+banners]
    brand = content.get("brand","")
    if not brand or brand == assembler.DEFAULT_BRAND:
        brand = next((os.path.splitext(n)[0] for n in files if "/" not in n and re.search(r"公司\.(jpg|png|jpeg)$",n,re.I)), "")
    plan = SitePlan.parse(topic)
    leaves = []
    def walk(rows, prefix=""):
        for i,b in enumerate(rows,1):
            key = prefix+"-"+str(i) if prefix else "bx"+str(i)
            if b.get("children"):
                walk(b["children"],key)
            else:
                leaves.append((key,b))
    walk(boxes)
    sections = [str(b.get("name")) for _,b in leaves if b.get("type") in ("列表","文字","标题")
                and b.get("name") not in ("头部","页头","内容","顶部","LOGO")]
    nav = plan.labels or content.get("nav") or list(dict.fromkeys(["网站首页",*sections,*plan.links]))
    if "model.html" in files:
        nav = plan.labels or content.get("nav") or list(dict.fromkeys(["网站首页","公司简介",*sections,"联系我们"]))
    photo_index=0
    for key,b in leaves:
        title = str(b.get("name") or "")
        kind = b.get("type")
        ai = b.get("ai") or {}
        field = re.search(r"(?:^|[；;。\n])\s*"+re.escape(title)+r"\s*[：:]\s*([^；;。\n]+)",topic) if title else None
        value = field[1].strip() if field else ""
        if kind == "导航" and (plan.labels or not ai.get("nav")) and len(nav)>1:
            b["ai"] = {"nav":plan.navigation(nav)}
        elif kind == "轮播图":
            media.setdefault(key,(banners or photos)[:_ai_num(ai,"slides",1,12) or 8])
        elif kind == "滚动图片":
            media.setdefault(key,photos[:_ai_num(ai,"track",1,20) or 12])
        elif kind == "图片位":
            if re.search("logo|标识",title,re.I) and logos:
                media.setdefault(key,logos[0])
            elif photos:
                media.setdefault(key,photos[photo_index%len(photos)])
                photo_index+=1
        elif kind == "页脚" and not ai.get("text") and (value or brand):
            b["ai"]={"text":value or ("版权所有 © "+brand+" · "+assembler._owner(topic).split("（")[0])}
        elif kind == "列表" and not ai.get("items") and value:
            b["ai"]={"items":re.split("[、，,|]",value)}
        elif kind == "列表" and not ai.get("items") and brand and "新闻" in title:
            b["ai"]={"items":[content.get("news") if content.get("news") != assembler.NEWS_TEXT else brand+" · "+title, *[item for item in nav if item not in ("网站首页",title)]]}
        elif kind == "文字" and not ai.get("text"):
            if value:
                b["ai"]={"text":value}
            elif re.search("头部|页头|顶部|logo",title,re.I):
                b["ai"]={"text":brand or title}
                if logos:
                    media.setdefault(key,logos[0])
            elif brand and photos and title in ("展示","产品展示","精品展示"):
                b["ai"]={"text":brand}
                media.setdefault(key,photos[:4])
    return boxes,media,brand


def _vue_data(ctx):
    cols = []
    for c in ctx.cols:
        cols.append({"title": c.get("title") or "", "text": c.get("text") or assembler.INTRO_TEXT,
                     "items": list(c.get("items") or assembler.SERVICE_LIST)})
    data = {"nav": list(ctx.nav_items), "news": ctx.content.get("news") or assembler.NEWS_TEXT,
            "cols": cols}
    if ctx.nav_used:
        data["navLinks"] = ctx.nav_links()
    if ctx.search_used:
        data["keyword"] = ""
    if ctx.ai:
        data["ai"] = ctx.ai
    for bid, n, cls, imgs in ctx.banners:
        data["slide_" + bid] = 0
        if imgs:
            data["banner_" + bid] = list(imgs)
    return json.dumps(data, ensure_ascii=False)


def _vue_tail(ctx, names):
    runtime = assembler._runtime(names)
    timers = "\n".join(
        "        setInterval(function () { self.next_%s(); }, 2000);" % b[0] for b in ctx.banners)
    mounted = ("    mounted: function () {\n        var self = this;\n%s\n    },\n" % timers) if timers else ""
    meth = []
    if ctx.nav_used:
        meth.append("navHref: function (name) { var l = this.navLinks[name]; return l ? l.href : '#'; }")
        meth.append("navTarget: function (name) { var l = this.navLinks[name];"
                    " return l && l.target ? l.target : null; }")
    if ctx.search_used:
        meth.append('doSearch: function () { if (this.keyword) { this.news = "【搜索】" + this.keyword; } }')
    for bid, n, cls, imgs in ctx.banners:
        meth.append("next_%s: function () { this.slide_%s = (this.slide_%s + 1) %% %d; }" % (bid, bid, bid, n))
    methods = ("\n    methods: {\n" + ",\n".join("        " + m for m in meth) + "\n    },") if meth else ""
    computed = ("""
    computed: {
        searchTip: function () {
            return this.keyword ? '回车搜索：' + this.keyword : '还没输入关键词';
        }
    },""") if ctx.search_used else ""
    watch = ("""
    watch: {
        keyword: function (val) {
            if (val.length > 12) { this.keyword = val.slice(0, 12); }
        }
    },""") if ctx.search_used else ""
    return ("""
<script src="__RUNTIME__"></script>
<!-- 本页依赖同目录 assets/vue-2.7.16.min.js（Vue 2 运行库）：缺这个文件页面不渲染，拷一份到本页同目录的 assets 里 -->
<script>
new Vue({
    el: "#app",
    data: __DATA__,__COMPUTED____METHODS____WATCH__
__MOUNTED__});
</script>""".replace("__RUNTIME__", runtime)
                .replace("__DATA__", _vue_data(ctx))
                .replace("__COMPUTED__", computed)
                .replace("__METHODS__", methods)
                .replace("__WATCH__", watch)
                .replace("__MOUNTED__", mounted)), [runtime]


def _restore_page(spec, topic, content, names, images):
    """编辑只覆盖变化的几何属性，保留原 DOM 关系、事件和样式。"""
    source = spec["source"]
    key = source["key"]
    if not re.fullmatch(r"data-layout-[a-z0-9]+", key):
        raise ValueError("导入网页的区域标识无效")
    pending = {str(i + 1) for i in range(min(500, int(source["count"])))}
    rules, extra = [], []

    def visit(boxes, left=0, top=0):
        for box in boxes:
            old = box.get("origin") or {}
            x, y = left + int(box["x"]), top + int(box["y"])
            idx = old.get("id")
            if idx in pending:
                pending.remove(idx)
                delta = x - int(old["x"]), y - int(old["y"])
                props = []
                if any(delta):
                    props.append("translate:%dpx %dpx!important" % delta)
                for field, css in (("w", "width"), ("h", "height")):
                    if box[field] != old[field]:
                        props.append("%s:%dpx!important" % (css, int(box[field])))
                if props:
                    rules.append('[%s="%s"]{%s}' % (key, idx, ";".join(props)))
            elif not box.get("children"):
                extra.append(dict(box, x=x, y=y))
            visit(box.get("children") or [], x, y)

    visit(spec["boxes"])
    for idx in sorted(pending):
        rules.append('[%s="%s"]{display:none!important}' % (key, idx))
    html = source["html"]
    if rules:
        html = html.replace("</head>", "<style>" + "\n".join(rules) + "</style></head>", 1)
    for b in extra:
        # 新块使用独立的局部坐标与样式，不能用全屏 iframe 遮住原有链接。
        w, h = int(b["w"]), int(b["h"])
        local = dict(page=dict(w=w, h=h), boxes=[dict(b, x=0, y=0)])
        generated, _ = build(local, topic, content, names, "html", images)
        overlay = ('<iframe sandbox="allow-scripts" title="%s" style="position:absolute;top:%dpx;'
                   'left:calc(50%% - %dpx + %dpx);width:%dpx;height:%dpx;border:0" srcdoc="%s"></iframe>'
                   % (_esc(b.get("name")), b["y"], int(spec["page"]["w"])//2, b["x"], w, h, _esc(generated)))
        html = html.replace("</body>", overlay + "</body>", 1)
    return html, []


def build(spec, topic="", content=None, names=None, stack="html", images=None):
    """盒模型规格 → (代码, 用到的文件清单)；规格不成立返回 ("", [])

    images 是可选映射 {盒模型名或 id: 图片路径或路径列表}，给了才把占位块换成 <img>。
    """
    if not isinstance(spec, dict) or not isinstance(spec.get("boxes"), list):
        return "", []
    if spec.get("source"):
        return _restore_page(spec, topic, content, names, images)
    if stack not in ("html", "vue"):
        stack = "html"
    # VS Code 和浮窗共用同一份盒模型。明确填写的题面覆盖保存的题面。
    topic = topic or str(spec.get("requirement") or "")[:8000]
    brand_hint = str(spec.get("brand") or "")[:32]
    if brand_hint:
        topic = "企业名称：" + brand_hint + "。" + topic
    page = spec.get("page") or {}
    W = int(page.get("w") or 1024)
    H = int(page.get("h") or 1000)
    content = content or assembler._content(topic, [])
    ctx = _Ctx(content, topic, names)
    if "model.html" in (names or []):
        ctx.model = "model.html"
    inner = _inner_vue if stack == "vue" else _inner_html
    out = []
    z = [0]
    used_img = [False]

    def walk(boxes, parent):
        for i, b in enumerate(boxes):
            if not isinstance(b, dict):
                continue
            boxid = "%s-%d" % (parent, i + 1) if parent else "bx%d" % (i + 1)
            z[0] += 1
            out.append(_outer(b, boxid, z[0]))
            kids = b.get("children")
            has_kids = isinstance(kids, list) and kids
            if has_kids:
                out.append("<!-- 有子级，按容器渲染：不输出自身的%s内容 -->"
                           % _esc(b.get("type")))
                walk(kids, boxid)
            else:
                imgs = _pick_images(images, b, boxid)
                if imgs:
                    used_img[0] = True
                if imgs and b.get("type") == "文字":
                    label = _esc(_ai_text(_ai(b),"text"))
                    cells = "".join('<img src="%s" alt="%s" style="min-width:0;max-width:100%%;height:100%%;object-fit:contain">' % (_esc(src),label) for src in imgs)
                    out.append('<div style="display:flex;height:100%;align-items:center;justify-content:space-evenly">'+cells+'</div>')
                else:
                    body = inner(b, ctx, boxid, imgs)
                    if b.get("heading"):
                        body = '<section class="panel"><h2>◇ %s</h2>%s</section>' % (_esc(b["heading"]),body)
                    out.append(body)
            out.append("</div>")

    rows, images, layout_brand = _fill_layout(spec, topic, names, content, images)
    walk(rows, "")
    banner_css = BANNER_CSS_VUE if stack == "vue" else BANNER_CSS_HTML
    if any(b[3] for b in ctx.banners):
        banner_css += "\n" + (BANNER_IMG_VUE if stack == "vue" else BANNER_IMG_HTML)
    img_css = PH_IMG_CSS + ("\n" + IMG_CSS if used_img[0] else "")
    css = (CSS.replace("__PH_CSS__", assembler.PH_CSS)
           .replace("__W__", str(W)).replace("__H__", str(H))
           .replace("__BANNER_CSS__", banner_css)
           .replace("__IMG_CSS__", img_css))
    from site_template import _extract_brand, _FALLBACK_BRAND
    brand = _extract_brand(topic)
    title = _esc(brand_hint or layout_brand or (brand if brand != _FALLBACK_BRAND else content.get("title") or assembler.DEFAULT_TITLE))
    root_id = ' id="app"' if stack == "vue" else ""
    files = []
    if stack == "vue":
        tail, files = _vue_tail(ctx, names)
    else:
        css += "\n" + _banner_animation(ctx.banners)
        tail = ""
    markup = "\n".join(out)
    if 'class="panel"' in markup:
        css += """
.panel{height:100%;display:grid;grid-template-rows:32px minmax(0,1fr);padding:10px 12px;color:#123d66;border:1px solid #aed3ee;overflow:hidden}
.panel h2{margin:0;font-size:17px;color:#00538a}
.panel .list li::before{content:"» ";color:#0577c6}
.panel .tx{line-height:1.9}"""

    # 内置样式每行一条规则。只筛选本生成器的规则，不改导入的原网页。
    classes = {"page","on"}
    for value in re.findall(r'\bclass="([^"]*)"',markup):
        classes.update(value.split())
    def needed(line):
        if line.startswith("@keyframes scrollimg"):
            return "track" in classes
        selector = line.partition("{")[0]
        return all(key in classes for key in re.findall(r"\.([a-zA-Z][\w-]*)",selector))
    css = "\n".join(line for line in css.splitlines() if needed(line))
    if 'class="search"' in markup and 'class="list"' not in markup and ctx.model and stack=="html":
        out = [part.replace('class="search" action="#"','class="search" action="model.html"').replace('name="keyword"','name="q"') if 'class="search"' in part else part for part in out]
    elif 'class="search"' in markup and stack=="html":
        tail += """<script>
document.querySelectorAll('form.search').forEach(function(form){
 form.addEventListener('submit',function(event){
  event.preventDefault();
  var q=form.elements.keyword.value.trim().toLowerCase(), count=0;
  document.querySelectorAll('.page .list li').forEach(function(item){
   if(item.closest('nav') || item.querySelector('img') || !item.textContent.trim())return;
   item.hidden=!!q && !item.textContent.toLowerCase().includes(q);
   if(!item.hidden)count++;
  });
  form.querySelector('input').title=q?'匹配 '+count+' 项':'显示全部';
 });
});
</script>"""
    code = ("""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<style>
__CSS__
</style>
</head>
<body>
<!-- 骨架由盒模型规格生成：坐标、层级与各盒模型的类型结构请勿手改 -->
<div class="page"__ROOT__>
__BODY__
</div>__TAIL__
</body>
</html>
""".replace("__TITLE__", title).replace("__CSS__", css).replace("__ROOT__", root_id)
        .replace("__BODY__", "\n".join(out)).replace("__TAIL__", tail))
    return code, files


def load_spec(d):
    p = os.path.abspath(d)
    fp = p if (p.lower().endswith(".json") and os.path.isfile(p)) else os.path.join(p, "boxes.json")
    if not os.path.isfile(fp):
        return None
    with open(fp, encoding="utf-8") as f:
        spec = json.load(f)
    return spec if isinstance(spec, dict) else None


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="盒模型目录 → 网页代码")
    ap.add_argument("dir", help="放 boxes.json 的目录")
    ap.add_argument("--stack", default="html", choices=["html", "vue"])
    ap.add_argument("--topic", default="", help="题面，用来取文案")
    ap.add_argument("--images", default="", help="图片映射 JSON：{盒模型名或 id: 路径或路径列表}")
    ap.add_argument("--out", default="", help="输出文件，缺省写到目录里的 导出.html")
    a = ap.parse_args()
    spec = load_spec(a.dir)
    if spec is None:
        raise SystemExit("读不到 %s\\boxes.json" % a.dir)
    imgs = None
    if a.images:
        with open(a.images, encoding="utf-8-sig") as f:
            imgs = json.load(f)
    code, files = build(spec, a.topic, assembler._content(a.topic, [a.dir]), stack=a.stack, images=imgs)
    out = a.out or os.path.join(os.path.abspath(a.dir), "导出.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(code)
    copied = []
    for name in files:
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
        dst = os.path.join(os.path.dirname(os.path.abspath(out)), name)
        if os.path.isfile(src) and not os.path.exists(dst):
            d = os.path.dirname(dst)
            if d and not os.path.isdir(d):
                os.makedirs(d)
            shutil.copyfile(src, dst)
            copied.append(name)
    print("已生成", out, len(code), "字节", "引用文件:", files or "无")
    if copied:
        print("已一并拷好运行时:", copied)
    if not imgs:
        print("图片位已留 <img src=\"\">：导出后把图片路径填进 src 即可")
