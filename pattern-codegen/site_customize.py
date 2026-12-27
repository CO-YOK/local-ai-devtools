# -*- coding: utf-8 -*-
"""网页可视化换素材 / 改参数（不改网页结构）。

供浮窗的「替换logo」「更换轮播图」「代码修改参数」按钮使用，只依赖标准库。
原则：
- LOGO / 轮播图：把选中的图片复制到站点 images 目录，用内容摘要命名，
  只替换页面里对应 <img> 的 src，不重写整份页面；
- 代码修改参数：只改已有的时间数字、CSS 变量和尺寸规则，
  以独立 <style data-ai-floater-params> 覆盖，不破坏原模板；
- 所有覆盖都可被浮窗备份/撤销。
"""
import base64
import html as html_lib
import json
import os
import tempfile
from html.parser import HTMLParser
import re
import time
import hashlib
import posixpath
import urllib.parse
import zipfile

try:
    import logo_assets
except Exception:      # 兼容旧部署：只有替换 PSD logo 时才需要
    logo_assets = None

try:
    import dot_position
except Exception:
    dot_position = None


IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif")
PARAM_STYLE_ATTR = "data-ai-floater-params"
_PARAM_STYLE_RE = re.compile(
    r'<style\b[^>]*\bdata-ai-floater-params\b[^>]*>.*?</style\s*>', re.I | re.S)
_PARAM_DATA_RE = re.compile(
    r'\bdata-ai-params\s*=\s*["\']([^"\']*)["\']', re.I)

PARAM_FIELDS = [
    ("page_title", "页面标题（浏览器标签）", "text", None, None),
    ("carousel_seconds", "轮播切换间隔（秒）", "float", 0.5, 60),
    ("carousel_height", "轮播图高度（像素）", "int", 80, 1600),
    ("container_width", "页面内容宽度（像素）", "int", 640, 2600),
    ("theme_color", "主题色", "color", None, None),
    ("hover_color", "导航悬停色", "color", None, None),
    ("nav_bg_color", "导航背景色", "color", None, None),
    ("bg_color", "页面背景色", "color", None, None),
    ("text_color", "正文文字色", "color", None, None),
    ("body_font_size", "正文字号（像素）", "float", 10, 28),
    ("nav_font_size", "导航字号（像素）", "float", 8, 48),
    ("scroll_seconds", "滚动字幕时长（秒）", "float", 2, 180),
    ("footer_bg_color", "页脚背景色", "color", None, None),
    ("copyright_text", "版权信息（页脚版权行）", "text", None, None),
    ("footer_note", "页脚说明小字", "text", None, None),
]
PARAM_KEYS = [x[0] for x in PARAM_FIELDS]
PARAM_LABEL = {x[0]: x[1] for x in PARAM_FIELDS}
TEXT_KEYS = ("page_title", "copyright_text", "footer_note")


def _esc(value):
    return html_lib.escape("" if value is None else str(value), quote=True)


def _strip_query(src):
    return urllib.parse.urlsplit((src or "").strip()).path


def _attr(tag, name):
    m = re.search(r'(?<![\w:-])' + re.escape(name) + r'\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', tag, re.I)
    if not m:
        return ""
    return m.group(1) if m.group(1) is not None else (m.group(2) if m.group(2) is not None else (m.group(3) or ""))


def _replace_attr(tag, name, value):
    """只替换一个属性值，保留标签里其它属性与顺序。"""
    pat = re.compile(r'((?<![\w:-])' + re.escape(name) + r'\s*=\s*)(?:"[^"]*"|\'[^\']*\'|[^\s>]+)', re.I)
    return pat.sub(lambda m: m.group(1) + '"' + _esc(value) + '"', tag, count=1)


# ---------------------------------------------------------------------------
# LOGO / 轮播图 路径与替换
# ---------------------------------------------------------------------------

def _is_logo_img_tag(tag):
    if re.search(r'logo|标志|标识', _attr(tag,"alt")+" "+_attr(tag,"id"), re.I):
        return True
    classes = (_attr(tag, "class") or "").split()
    if any("logo" in c.lower() for c in classes):
        return True
    src = _attr(tag, "src")
    base = posixpath.basename(_strip_query(src)).lower()
    return "logo" in base or "标志" in base or "标识" in base


# 仅匹配本项目模板的三种内置标识，保留其他 SVG 图标。
_EMBLEM = re.compile(
    r'<svg class="(c-logo-svg|brand-svg|brand-svg footer-svg)" viewBox="0 0 64 64"([^>]*)>'
    r'.*?</svg>(?P<brand><span class="c-brand">[^<]*</span>)?', re.S)
_EMBLEM_CLASSES = {"c-logo-svg": "c-logo-img", "brand-svg": "brand-logo",
                   "brand-svg footer-svg": "footer-logo"}


def has_logo_image(html):
    if _EMBLEM.search(html or ""):
        return True
    return any(_is_logo_img_tag(m.group(0))
               for m in re.finditer(r'<img\b[^>]*>', html or "", re.I | re.S))


def get_logo_src(html):
    for m in re.finditer(r'<img\b[^>]*>', html or "", re.I | re.S):
        if _is_logo_img_tag(m.group(0)):
            return _strip_query(_attr(m.group(0), "src"))
    return ""


def replace_logo_sources(html, new_src):
    """把所有 LOGO 图片（页头、页脚等）的 src 换成 new_src，返回 (新HTML, 替换数量)。"""
    count = {"n": 0}

    def sub(m):
        tag = m.group(0)
        if not _is_logo_img_tag(tag):
            return tag
        if not re.search(r'\bsrc\s*=', tag, re.I):
            return tag
        count["n"] += 1
        return _replace_attr(tag, "src", new_src)

    out = re.sub(r'<img\b[^>]*>', sub, html or "", flags=re.I | re.S)

    def emblem(m):
        count["n"] += 1
        label = html_lib.unescape(_attr(m.group(2), "aria-label"))
        # 经典模板的文字和图标共同构成占位 Logo，完整图文标识无需重复文字。
        suffix = "" if m.group(1) == "c-logo-svg" else (m.group("brand") or "")
        return '<img class="%s" src="%s" alt="%s">%s' % (
            _EMBLEM_CLASSES[m.group(1)], html_lib.escape(new_src), html_lib.escape(label), suffix)

    return _EMBLEM.sub(emblem, out), count["n"]


def _relative_asset_dir(src, default="images"):
    p = _strip_query(src).replace("\\", "/")
    if not p or p.startswith(("http://", "https://", "//", "data:", "/")):
        return default
    d = posixpath.dirname(p) or ""
    parts = [x for x in d.split("/") if x and x != "."]
    if not parts or ".." in parts:
        return "" if not parts else default
    return "/".join(parts)


def _site_dir_for_assets(site_path, rel_dir):
    base = os.path.dirname(os.path.abspath(site_path))
    rel_dir = (rel_dir or "images").replace("/", os.sep)
    target = os.path.normpath(os.path.join(base, rel_dir))
    if not (target == base or target.startswith(base + os.sep)):
        target = os.path.join(base, "images")
        rel_dir = "images"
    return target, rel_dir.replace(os.sep, "/")


def _logo_target_dir(html, site_path):
    src = get_logo_src(html)
    rel = _relative_asset_dir(src, "images") if src else "images"
    return _site_dir_for_assets(site_path, rel)


def _first_slide_src(html):
    m = re.search(r'<div\b[^>]*\bclass="[^"]*\bc-slide\b[^"]*"[^>]*>.*?<img\b[^>]*\bsrc="([^"]+)"',
                  html or "", re.I | re.S)
    if not m:
        m = re.search(r'<article\b[^>]*\bclass="[^"]*\bhero-slide\b[^"]*"[^>]*>.*?<img\b[^>]*\bsrc="([^"]+)"',
                      html or "", re.I | re.S)
    return m.group(1) if m else ""


def _slide_target_dir(html, site_path):
    src = _first_slide_src(html)
    rel = _relative_asset_dir(src, "images") if src else "images"
    return _site_dir_for_assets(site_path, rel)


def install_replaced_logo(source_path, html, site_path):
    """把选中的图片放进站点目录，返回可直接写进 src 的网页相对路径。支持 PSD 转 PNG。"""
    source = os.path.abspath(str(source_path or ""))
    if not os.path.isfile(source):
        raise ValueError("选择的 LOGO 文件不存在")
    ext = os.path.splitext(source)[1].lower()
    if ext == ".psd":
        if logo_assets is None:
            raise ValueError("当前版本缺少 PSD 转 PNG 组件")
        data = logo_assets.psd_to_png_bytes(source)
        ext = ".png"
    elif ext in IMAGE_EXTS:
        if os.path.getsize(source) > 30 * 1024 * 1024:
            raise ValueError("LOGO 图片太大（超过 30MB）")
        with open(source, "rb") as f:
            data = f.read()
    else:
        raise ValueError("只支持 PNG/JPG/SVG/WebP/GIF/BMP/ICO/PSD 图片")
    if not data:
        raise ValueError("LOGO 图片是空文件")
    target_dir, rel_dir = _logo_target_dir(html, site_path)
    os.makedirs(target_dir, exist_ok=True)
    digest = hashlib.sha1(data).hexdigest()[:10]
    filename = "logo-replaced-" + digest + ext
    target = os.path.join(target_dir, filename)
    if os.path.abspath(source) != os.path.abspath(target):
        with open(target, "wb") as f:
            f.write(data)
    try:
        os.utime(target, None)
    except OSError:
        pass
    web = (rel_dir.strip("/") + "/" if rel_dir else "") + filename
    return web


class _SlideParser(HTMLParser):
    """按图片在源码中的位置替换，避免影响相同路径的正文配图。"""
    def __init__(self, html):
        super().__init__()
        self.offsets = [0] + [m.end() for m in re.finditer("\n", html)]
        self.scopes = []
        self.images = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"div", "section", "ul", "figure", "aside", "header", "main"}:
            names = "%s %s" % (attrs.get("class",""), attrs.get("id",""))
            if re.search(r'\b(?:hero|carousel|banner|slider|slides|swiper)\b', names, re.I):
                self.scopes.append(tag)
            elif self.scopes:
                self.scopes.append(tag)
        if self.scopes and tag == "img" and "src" in attrs and ":src" not in attrs and "v-bind:src" not in attrs:
            line,col = self.getpos()
            raw = self.get_starttag_text()
            if not _is_logo_img_tag(raw):
                self.images.append((self.offsets[line-1]+col,raw))

    def handle_endtag(self, tag):
        if self.scopes and self.scopes[-1] == tag:
            self.scopes.pop()


def count_carousel_slots(html):
    """返回 ('classic'|'modern'|'', 当前可替换的轮播位数)。"""
    if re.search(r'<div\b[^>]*\bclass="[^"]*\bc-slides\b', html or "", re.I):
        return "classic", len(re.findall(r'<div\b[^>]*\bclass="[^"]*\bc-slide\b[^"]*"[^>]*>', html, re.I))
    if re.search(r'<div\b[^>]*\bclass="[^"]*\bhero\b[^"]*"[^>]*\bid="hero"', html or "", re.I) or \
            re.search(r'<article\b[^>]*\bclass="[^"]*\bhero-slide\b', html or "", re.I):
        return "modern", len(re.findall(r'<article\b[^>]*\bclass="[^"]*\bhero-slide\b[^"]*"[^>]*>', html, re.I))
    images = _SlideParser(html or "").images
    return ("inline", len(images)) if images else ("", 0)


def max_carousel_files(html):
    kind, count = count_carousel_slots(html)
    # 经典模板的轮播 DOM 和 JS 都按实际张数动态跑，最多允许 8 张；现代模板按现有位数。
    return (8 if kind == "classic" else count), kind


def get_carousel_srcs(html):
    """读取当前轮播图 src 列表（去掉查询串）。"""
    out = []
    kind, _ = count_carousel_slots(html)
    if kind == "inline":
        return [_strip_query(_attr(tag,"src")) for _,tag in _SlideParser(html).images]
    if kind == "classic":
        m = re.search(r'<div\b[^>]*\bclass="[^"]*\bc-slides\b[^"]*"[^>]*>(.*?)</div>\s*<button\b[^>]*\bc-arrow\b',
                      html, re.I | re.S)
        scope = m.group(1) if m else ""
        out = [_strip_query(_attr(t.group(0), "src")) for t in re.finditer(r'<img\b[^>]*>', scope, re.I | re.S)]
    elif kind == "modern":
        for m in re.finditer(r'<article\b[^>]*\bclass="[^"]*\bhero-slide\b[^"]*"[^>]*>.*?</article>', html, re.I | re.S):
            im = re.search(r'<img\b[^>]*>', m.group(0), re.I | re.S)
            if im:
                out.append(_strip_query(_attr(im.group(0), "src")))
    return out


def install_replaced_carousel(source_paths, html, site_path):
    """复制选中的轮播图到站点目录，返回网页相对路径列表。"""
    target_dir, rel_dir = _slide_target_dir(html, site_path)
    os.makedirs(target_dir, exist_ok=True)
    out = []
    for index, source_path in enumerate(source_paths or [], 1):
        source = os.path.abspath(str(source_path or ""))
        if not os.path.isfile(source):
            raise ValueError("第 %d 张轮播图不存在" % index)
        ext = os.path.splitext(source)[1].lower()
        if ext not in IMAGE_EXTS:
            raise ValueError("轮播图只支持 PNG/JPG/WebP/GIF/SVG/BMP/ICO/AVIF")
        if os.path.getsize(source) > 30 * 1024 * 1024:
            raise ValueError("第 %d 张轮播图太大（超过 30MB）" % index)
        with open(source, "rb") as f:
            data = f.read()
        if not data:
            raise ValueError("第 %d 张轮播图是空文件" % index)
        digest = hashlib.sha1(data).hexdigest()[:10]
        filename = "banner-replaced-%s-%d%s" % (digest, index, ext)
        target = os.path.join(target_dir, filename)
        if os.path.abspath(source) != os.path.abspath(target):
            with open(target, "wb") as f:
                f.write(data)
        try:
            os.utime(target, None)
        except OSError:
            pass
        out.append((rel_dir.strip("/") + "/" if rel_dir else "") + filename)
    return out


def _alt_prefix(html):
    m = re.search(r'<div\b[^>]*\bclass="[^"]*\bc-slide\b[^"]*"[^>]*>.*?<img\b[^>]*\balt="([^"]*)"',
                  html or "", re.I | re.S)
    if not m:
        return ""
    alt = html_lib.unescape(m.group(1))
    if "轮播" in alt:
        return alt.split("轮播", 1)[0]
    return ""


def _replace_classic_carousel(html, srcs):
    nl = "\r\n" if "\r\n" in html else "\n"
    prefix = _alt_prefix(html) or "轮播图"
    slide_parts = []
    for i, src in enumerate(srcs):
        active = " is-active" if i == 0 else ""
        hidden = "false" if i == 0 else "true"
        alt = (prefix + "轮播图 %d" % (i + 1)) if prefix != "轮播图" else ("轮播图 %d" % (i + 1))
        slide_parts.append('<div class="c-slide%s" aria-hidden="%s">' % (active, hidden))
        slide_parts.append('<img src="%s" alt="%s">' % (_esc(src), _esc(alt)))
        slide_parts.append("</div>")
    body = nl.join(slide_parts)
    pat = re.compile(r'(<div\b[^>]*\bclass="[^"]*\bc-slides\b[^"]*"[^>]*>)(.*?)(</div>\s*<button\b[^>]*\bc-arrow\b)',
                     re.I | re.S)
    m = pat.search(html)
    if not m:
        raise ValueError("没有找到经典模板的轮播图容器")
    out = html[:m.start(2)] + nl + body + nl + html[m.end(2):]
    # 重建圆点：数量与轮播图保持一致，JS 会按幻灯片数量自动工作
    dot_parts = []
    for i in range(len(srcs)):
        active = " is-active" if i == 0 else ""
        pressed = "true" if i == 0 else "false"
        dot_parts.append('<button class="c-dot%s" type="button" aria-label="第 %d 张" aria-pressed="%s"></button>'
                         % (active, i + 1, pressed))
    dots_body = nl.join(dot_parts)
    dpat = re.compile(r'(<div\b[^>]*\bclass="[^"]*\bc-dots\b[^"]*"[^>]*>)(.*?)(</div>)', re.I | re.S)
    dm = dpat.search(out)
    if dm:
        out = out[:dm.start(2)] + nl + dots_body + nl + out[dm.end(2):]
    return out


def _replace_modern_carousel(html, srcs):
    nl = "\r\n" if "\r\n" in html else "\n"
    pat = re.compile(r'<article\b[^>]*\bclass="[^"]*\bhero-slide\b[^"]*"[^>]*>.*?</article>', re.I | re.S)
    blocks = list(pat.finditer(html))
    if not blocks:
        raise ValueError("没有找到现代模板的轮播图容器")
    out = html
    used = min(len(blocks), len(srcs))
    # 从后往前改，偏移量不互相影响
    for i in range(used - 1, -1, -1):
        bm = blocks[i]
        block = bm.group(0)
        im = re.search(r'<img\b[^>]*>', block, re.I | re.S)
        if im:
            new_tag = _replace_attr(im.group(0), "src", srcs[i])
            new_block = block[:im.start()] + new_tag + block[im.end():]
        else:
            om = re.search(r'<article\b[^>]*>', block, re.I | re.S)
            new_open = re.sub(r'\s+is-gradient(?:\s+g\d+)?', '', om.group(0))
            new_block = (new_open + nl + '<img src="%s" alt="轮播图 %d">' % (_esc(srcs[i]), i + 1)
                         + block[om.end():])
        out = out[:bm.start()] + new_block + out[bm.end():]
    return out


def replace_carousel_images(html, srcs):
    """替换轮播图：经典模板可改张数并同步圆点；现代模板替换现有轮播位。
    返回 (新HTML, 实际使用张数)。"""
    srcs = [str(x) for x in (srcs or []) if str(x).strip()]
    if not srcs:
        raise ValueError("请至少选择一张轮播图")
    kind, _count = count_carousel_slots(html or "")
    if not kind:
        raise ValueError("当前页面没有找到可更换的轮播图")
    if kind == "classic":
        return _replace_classic_carousel(html, srcs), len(srcs)
    if kind == "inline":
        changes = list(zip(_SlideParser(html).images, srcs))
        for (start, tag), src in reversed(changes):
            html = html[:start] + _replace_attr(tag,"src",src) + html[start+len(tag):]
        return html, len(changes)
    out = _replace_modern_carousel(html, srcs)
    used = min(len(srcs), count_carousel_slots(html)[1])
    return out, used


# ---------------------------------------------------------------------------
# 代码修改参数：轮播时间、尺寸、颜色、滚动字幕等（只覆盖数值/样式，不动结构）
# ---------------------------------------------------------------------------

def _last_css_var(html, name):
    matches = re.findall(r'(?<![\w-])' + re.escape(name) + r'\s*:\s*([^;}{]+)', html or "", re.I)
    return matches[-1].strip().split("!")[0].strip() if matches else ""


def _first_rule_number(html, selector, prop):
    """网页里某选择器第一条含指定属性的规则值；用于参数对话框预填。"""
    pat = re.compile(re.escape(selector) + r'\s*\{([^{}]*)\}', re.I | re.S)
    m = pat.search(html or "")
    if not m:
        return None
    pm = re.search(r'(?:^|;)\s*' + re.escape(prop) + r'\s*:\s*([^;}{]+)', m.group(1), re.I)
    return pm.group(1).strip() if pm else None


def _all_param_override(html):
    m = _PARAM_STYLE_RE.search(html or "")
    if not m:
        return {}
    dm = _PARAM_DATA_RE.search(m.group(0))
    if not dm:
        return {}
    raw = dm.group(1).strip().replace("-", "+").replace("_", "/")
    raw += "=" * (-len(raw) % 4)
    try:
        d = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


_ARROW_TIMER = re.compile(r"(setInterval\(\s*\(\)\s*=>\s*\{?[^{};]{0,120}?\b(?:show|next|slide)\([^;{}]*?\)\s*;?\s*}?\s*,\s*)(\d+)(\s*\))")


def get_carousel_interval_ms(html):
    arrow = _ARROW_TIMER.search(html or "")
    if arrow:
        return int(arrow[2])
    m = re.search(r'\bDURATION\s*=\s*(\d+)\s*;', html or "")
    if m:
        return int(m.group(1))
    m = re.search(r'(?:window\.)?setInterval\(\s*function\s*\(\)\s*\{\s*show\(\s*current\s*\+\s*1\s*\)\s*;\s*\}\s*,\s*(\d+)\s*\)',
                  html or "")
    return int(m.group(1)) if m else None


def set_carousel_interval_ms(html, ms):
    ms = int(ms)
    if ms < 500 or ms > 60000:
        raise ValueError("轮播切换间隔需在 0.5 到 60 秒之间")
    old = get_carousel_interval_ms(html)
    if old is None:
        raise ValueError("当前页面没有找到轮播图自动切换定时器")
    if _ARROW_TIMER.search(html):
        return _ARROW_TIMER.sub(lambda m:m[1]+str(ms)+m[3],html,count=1),old
    out, n = re.subn(r'(\bDURATION\s*=\s*)\d+(\s*;)', lambda m: m.group(1) + str(ms) + m.group(2), html)
    if n == 0:
        out, n = re.subn(
            r'((?:window\.)?setInterval\(\s*function\s*\(\)\s*\{\s*show\(\s*current\s*\+\s*1\s*\)\s*;\s*\}\s*,\s*)\d+(\s*\))',
            lambda m: m.group(1) + str(ms) + m.group(2), html)
    if n == 0:
        raise ValueError("当前页面没有找到轮播图自动切换定时器")
    return out, old


def _safe_color(value):
    v = str(value or "").strip()
    if not v:
        raise ValueError("颜色不能为空")
    if re.fullmatch(r'#[0-9a-fA-F]{3,8}', v):
        return v
    if re.fullmatch(r'(?:rgb|hsl)a?\([0-9.,%\s/+-]+\)', v, re.I):
        return v
    if re.fullmatch(r'[a-zA-Z]{3,24}', v):
        return v.lower()
    raise ValueError("颜色格式不正确：%s（例：#d92d20 或 red）" % v[:30])


def _darken_color(color):
    c = color.strip()
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', c):
        return c
    r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    r, g, b = (max(0, int(x * 0.78)) for x in (r, g, b))
    return "#%02x%02x%02x" % (r, g, b)


def _template_kind(html):
    classic = bool(re.search(r'--c-blue\b', html or "") or re.search(r'\bc-slides\b', html or ""))
    modern = bool(re.search(r'--green\b', html or "") or re.search(r'\bhero-slide\b', html or ""))
    return classic, modern


def normalize_params(raw):
    """把对话框读到的字符串参数校验并转成标准类型；非法时抛 ValueError。"""
    out = {}
    specs = {k: (kind, lo, hi) for k, _label, kind, lo, hi in PARAM_FIELDS}
    for key, val in (raw or {}).items():
        if key not in specs:
            continue
        kind, lo, hi = specs[key]
        text = "" if val is None else str(val).strip()
        if text == "":
            continue
        if kind == "text":
            text = re.sub(r"\s+", " ", text).strip()
            if len(text) > 300:
                raise ValueError(PARAM_LABEL[key] + " 不能超过 300 个字")
            if text:
                out[key] = text
        elif kind == "color":
            out[key] = _safe_color(text)
        elif kind == "int":
            try:
                num = int(float(text))
            except ValueError:
                raise ValueError(PARAM_LABEL[key] + " 需要填写整数")
            if not (lo <= num <= hi):
                raise ValueError("%s 需在 %s 到 %s 之间" % (PARAM_LABEL[key], lo, hi))
            out[key] = num
        else:  # float
            try:
                num = float(text)
            except ValueError:
                raise ValueError(PARAM_LABEL[key] + " 需要填写数字")
            if not (lo <= num <= hi):
                raise ValueError("%s 需在 %s 到 %s 之间" % (PARAM_LABEL[key], lo, hi))
            out[key] = round(num, 3)
    return out


def _inner_html_text(block):
    """去掉标签、反转义，得到可读纯文本（用于预填版权/说明/标题输入框）。"""
    s = re.sub(r"<[^>]+>", "", block or "")
    return re.sub(r"\s+", " ", html_lib.unescape(s)).strip()


def _block_inner(block):
    open_end = block.find(">") + 1
    close_at = block.lower().rfind("</")
    return block[open_end:close_at] if open_end > 0 and close_at >= open_end else ""


def _find_copyright_block(html):
    """返回版权 <p> 的 (start, end, block)，兼容经典页与行业页。"""
    html = html or ""
    m = re.search(r'<p\b[^>]*\bclass="[^"]*\bcopyright-line\b[^"]*"[^>]*>.*?</p\s*>', html, re.I | re.S)
    if m:
        return m.start(), m.end(), m.group(0)
    fm = re.search(r'<footer\b[^>]*\bclass="[^"]*\bc-footer\b[^"]*"[^>]*>.*?</footer\s*>', html, re.I | re.S)
    if fm:
        for pm in re.finditer(r'<p\b[^>]*>.*?</p\s*>', fm.group(0), re.I | re.S):
            cls = _attr(pm.group(0), "class") or ""
            if "c-copy-title" in cls or "c-note" in cls:
                continue
            return fm.start() + pm.start(), fm.start() + pm.end(), pm.group(0)
    return None


def _replace_block_inner(html, block_re, value, choose=None):
    """把匹配块内部 HTML 换成转义后的纯文本；返回 (新HTML, 是否替换)。"""
    for m in re.finditer(block_re, html or "", re.I | re.S):
        block = m.group(0)
        if choose is not None and not choose(block):
            continue
        inner = _block_inner(block)
        text = html_lib.escape(re.sub(r"\s+", " ", str(value)).strip(), quote=False)
        return html[:m.start()] + block[:block.find(">") + 1] + text + html[m.start() + block.lower().rfind("</"):], True
    return html, False


def extract_site_params(html):
    """读当前页面可编辑参数（对话框预填）；没有的参数不放到结果里。"""
    html = html or ""
    classic, modern = _template_kind(html)
    out = {}
    tm = re.search(r'<title\b[^>]*>.*?</title\s*>', html, re.I | re.S)
    if tm:
        value = _inner_html_text(_block_inner(tm.group(0)))
        if value:
            out["page_title"] = value
    cb = _find_copyright_block(html)
    if cb:
        value = _inner_html_text(_block_inner(cb[2]))
        if value:
            out["copyright_text"] = value
    fn = re.search(r'<p\b[^>]*\bclass="[^"]*\b(?:footer-note|c-note)\b[^"]*"[^>]*>.*?</p\s*>',
                   html, re.I | re.S)
    if fn:
        value = _inner_html_text(_block_inner(fn.group(0)))
        if value:
            out["footer_note"] = value
    ms = get_carousel_interval_ms(html)
    if ms is not None:
        out["carousel_seconds"] = round(ms / 1000.0, 3)
    if classic:
        if _last_css_var(html, "--c-blue"):
            out["theme_color"] = _last_css_var(html, "--c-blue")
        if _last_css_var(html, "--c-red"):
            out["hover_color"] = _last_css_var(html, "--c-red")
        if _last_css_var(html, "--c-bg"):
            out["bg_color"] = _last_css_var(html, "--c-bg")
        if _last_css_var(html, "--c-ink"):
            out["text_color"] = _last_css_var(html, "--c-ink")
        h = _first_rule_number(html, ".c-slides", "height")
        if h and re.match(r'^\d', h):
            out["carousel_height"] = int(float(h.replace("px", "")))
        w = _first_rule_number(html, ".c-container", "width")
        wm = re.search(r'min\(\s*(\d+)px', w or "", re.I)
        if wm:
            out["container_width"] = int(wm.group(1))
        sc = _first_rule_number(html, ".c-marquee span", "animation-duration")
        scm = re.search(r'([\d.]+)s', sc or "")
        if not scm:
            anim = _first_rule_number(html, ".c-marquee span", "animation")
            scm = re.search(r'([\d.]+)s', anim or "")
        if scm:
            out["scroll_seconds"] = float(scm.group(1))
        nf = _first_rule_number(html, ".c-nav a", "font-size")
        nfm = re.search(r'([\d.]+)px', nf or "")
        if nfm:
            out["nav_font_size"] = float(nfm.group(1))
        nbc = _first_rule_number(html, ".c-nav", "background")
        try:
            if nbc:
                out["nav_bg_color"] = _safe_color(nbc)
        except ValueError:
            pass
        fbc = _first_rule_number(html, ".c-footer", "background")
        try:
            if fbc:
                out["footer_bg_color"] = _safe_color(fbc)
        except ValueError:
            pass
    if modern:
        if _last_css_var(html, "--green"):
            out["theme_color"] = _last_css_var(html, "--green")
        if _last_css_var(html, "--purple"):
            out["hover_color"] = _last_css_var(html, "--purple")
        if _last_css_var(html, "--bg"):
            out["bg_color"] = _last_css_var(html, "--bg")
        if _last_css_var(html, "--ink"):
            out["text_color"] = _last_css_var(html, "--ink")
        w = _first_rule_number(html, ".container", "max-width")
        wm = re.search(r'(\d+)px', w or "")
        if wm:
            out["container_width"] = int(wm.group(1))
        sc = _first_rule_number(html, ".roll-track", "animation-duration")
        scm = re.search(r'([\d.]+)s', sc or "")
        if not scm:
            anim = _first_rule_number(html, ".roll-track", "animation")
            scm = re.search(r'([\d.]+)s', anim or "")
        if scm:
            out["scroll_seconds"] = float(scm.group(1))
        nf = _first_rule_number(html, ".nav-list a", "font-size")
        nfm = re.search(r'([\d.]+)px', nf or "")
        if nfm:
            out["nav_font_size"] = float(nfm.group(1))
        nbc = _first_rule_number(html, ".main-nav", "background")
        try:
            if nbc:
                out["nav_bg_color"] = _safe_color(nbc)
        except ValueError:
            pass
    bfs = _first_rule_number(html, "body", "font-size")
    bfm = re.search(r'([\d.]+)px', bfs or "")
    if bfm:
        out["body_font_size"] = float(bfm.group(1))
    out.update({k: v for k, v in _all_param_override(html).items() if k in PARAM_KEYS})
    return out


def _build_param_style(values, classic, modern):
    css = []
    vals = {k: v for k, v in values.items() if k in PARAM_KEYS}

    def has(k):
        return k in vals and vals[k] not in (None, "")

    if has("theme_color"):
        c = _safe_color(vals["theme_color"])
        dark = _darken_color(c)
        if classic:
            css.append("--c-blue:%s !important;--c-blue-dark:%s !important" % (c, dark))
        if modern:
            css.append("--green:%s !important;--green-dark:%s !important" % (c, dark))
    if has("hover_color"):
        c = _safe_color(vals["hover_color"])
        if classic:
            css.append("--c-red:%s !important" % c)
        if modern:
            css.append("--purple:%s !important" % c)
    if has("nav_bg_color"):
        c = _safe_color(vals["nav_bg_color"])
        if classic:
            rules_nav = ".c-nav{background:%s !important}" % c
        else:
            rules_nav = ".main-nav{background:%s !important}" % c
    else:
        rules_nav = ""
    if has("footer_bg_color"):
        c = _safe_color(vals["footer_bg_color"])
        if classic:
            rules_foot = ".c-footer{background:%s !important}" % c
        else:
            rules_foot = ".site-footer{background:%s !important}" % c
    else:
        rules_foot = ""
    if has("bg_color"):
        c = _safe_color(vals["bg_color"])
        if classic:
            css.append("--c-bg:%s !important" % c)
        if modern:
            css.append("--bg:%s !important" % c)
    if has("text_color"):
        c = _safe_color(vals["text_color"])
        if classic:
            css.append("--c-ink:%s !important" % c)
        if modern:
            css.append("--ink:%s !important" % c)
    rules = []
    if css:
        rules.append(":root{" + ";".join(css) + "}")
    if has("container_width"):
        w = str(int(vals["container_width"]))
        if classic:
            rules.append(".c-container{width:min(%spx,calc(100%% - 32px)) !important}" % w)
        if modern:
            rules.append(".container{max-width:%spx !important}" % w)
    if has("carousel_height"):
        h = str(int(vals["carousel_height"]))
        if classic:
            rules.append(".c-slides{height:%spx !important}" % h)
        if modern:
            rules.append(".hero{height:%spx !important;aspect-ratio:auto !important;min-height:0 !important}" % h)
    if has("scroll_seconds"):
        s = str(vals["scroll_seconds"])
        if classic:
            rules.append(".c-marquee span{animation-duration:%ss !important}" % s)
        if modern:
            rules.append(".roll-track{animation-duration:%ss !important}" % s)
    if has("nav_font_size"):
        s = str(vals["nav_font_size"])
        if classic:
            rules.append(".c-nav a{font-size:%spx !important}" % s)
        if modern:
            rules.append(".nav-list a{font-size:%spx !important}" % s)
    if has("body_font_size"):
        rules.append("body{font-size:%spx !important}" % str(vals["body_font_size"]))
    if rules_nav:
        rules.append(rules_nav)
    if rules_foot:
        rules.append(rules_foot)
    return "\n".join(rules)


def _encode_param_data(values):
    raw = json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def apply_site_params(html, raw_params):
    """应用参数（轮播时间直接改 JS 数字；视觉参数用覆盖样式），返回新HTML。"""
    html = html or ""
    params = normalize_params(raw_params)
    if not params:
        return html
    classic, modern = _template_kind(html)
    out = html
    old_values = _all_param_override(html)
    values = dict(old_values)
    values.update(params)
    # 文本类参数只替换现有节点的文字，不新增/删除网页结构
    if "page_title" in params:
        out, _ = _replace_block_inner(out, r"<title\b[^>]*>.*?</title\s*>", params["page_title"])
    if "copyright_text" in params:
        cb = _find_copyright_block(out)
        if cb:
            block = cb[2]
            open_end = block.find(">") + 1
            close_at = block.lower().rfind("</")
            text = html_lib.escape(params["copyright_text"], quote=False)
            out = out[:cb[0] + open_end] + text + out[cb[0] + close_at:]
    if "footer_note" in params:
        out, _ok = _replace_block_inner(
            out, r'<p\b[^>]*\bclass="[^"]*\b(?:footer-note|c-note)\b[^"]*"[^>]*>.*?</p\s*>',
            params["footer_note"])
    if "carousel_seconds" in params:
        out, _old = set_carousel_interval_ms(out, int(round(float(params["carousel_seconds"]) * 1000)))
    style_keys = [k for k in values if k in PARAM_KEYS
                  and k != "carousel_seconds" and k not in TEXT_KEYS]
    if classic or modern:
        css = _build_param_style(values, classic, modern)
    else:
        rules = {
            "bg_color":"body{background:%s!important}",
            "text_color":"body{color:%s!important}",
            "theme_color":":root{--primary:%s!important}a,button{color:var(--primary)!important}",
            "container_width":".wrap,.container,.page{max-width:%spx!important;margin-inline:auto}",
            "body_font_size":"body{font-size:%spx!important}",
            "nav_font_size":"nav a,.nav a{font-size:%spx!important}",
            "nav_bg_color":"nav,.nav{background:%s!important}",
            "hover_color":"nav a:hover,.nav a:hover{color:%s!important}",
            "footer_bg_color":"footer,.footer{background:%s!important}",
            "carousel_height":".hero,.banner,.carousel,.slider{height:%spx!important}",
            "scroll_seconds":".track,.ticker,.news span{animation-duration:%ss!important}",
        }
        css = "\n".join(rules[k] % values[k] for k in style_keys if k in rules)
    if not css:
        return out
    marker_values = {k: values[k] for k in PARAM_KEYS if k in values and values[k] not in (None, "")}
    style = ('<style %s="1" data-ai-params="%s">/* AI浮窗代码修改参数：%s */\n%s\n</style>'
             % (PARAM_STYLE_ATTR, _encode_param_data(marker_values),
                "、".join(PARAM_LABEL.get(k, k) for k in params.keys()), css))
    nl = "\r\n" if "\r\n" in out else "\n"
    m = _PARAM_STYLE_RE.search(out)
    if m:
        return out[:m.start()] + style + out[m.end():]
    m = re.search(r'</head\s*>', out, re.I)
    if m:
        return out[:m.start()] + style + nl + out[m.start():]
    m = re.search(r'</body\s*>', out, re.I)
    if m:
        return out[:m.start()] + style + nl + out[m.start():]
    return out + (nl if out and not out.endswith(("\n", "\r")) else "") + style + nl


def has_params_override(html):
    return bool(_PARAM_STYLE_RE.search(html or ""))


def apply_site_custom(html, entry):
    """把已保存的换图/参数设置套到新生成的结果上，返回 (新HTML, 实际应用的说明列表)。"""
    entry = entry if isinstance(entry, dict) else {}
    out = html or ""
    notes = []
    if entry.get("params"):
        try:
            out2 = apply_site_params(out, entry.get("params"))
            if out2 != out:
                out = out2
                notes.append("代码修改参数")
        except Exception:
            pass
    if entry.get("logo"):
        out2, n = replace_logo_sources(out, entry.get("logo"))
        if n:
            out = out2
            notes.append("已选LOGO")
    if entry.get("carousel"):
        try:
            out2, _used = replace_carousel_images(out, entry.get("carousel"))
            if out2 != out:
                out = out2
                notes.append("已选轮播图")
        except Exception:
            pass
    return out, notes


# ---------------------------------------------------------------------------
# 完整离线小工具：离线自检 / 导出网页成品包
# ---------------------------------------------------------------------------

def audit_offline_page(site_path):
    """检查当前网页能否离线直接使用，返回 (通过数, 提示行列表)。不访问网络。"""
    path = os.path.abspath(str(site_path or ""))
    base = os.path.dirname(path)
    if not os.path.isfile(path):
        return 0, ["找不到当前网页文件"]
    raw = open(path, "rb").read()
    html = ""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            html = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not html:
        html = raw.decode("utf-8", errors="replace")
    lines, passed, warns = [], 0, 0
    blanks = sum(1 for tag in re.findall(r"<img\b[^>]*>", html, re.I)
                 if not _attr(tag,"src") and not re.search(r":src\s*=",tag))
    placeholders = len(re.findall(r"""class=["']ph(?:\s|["'])""", html))
    if blanks or placeholders:
        warns += 1
        lines.append("✗ 图片未完成：%d 个空路径，%d 个占位块" % (blanks, placeholders))
    refs, remote = [], []
    for m in re.finditer(r'\b(?:src|href)\s*=\s*["\']([^"\']+)["\']|url\(\s*["\']?([^"\')]+)', html, re.I):
        url = html_lib.unescape(m.group(1) or m.group(2) or "").strip()
        if not url or url.startswith(("#", "data:", "javascript:", "mailto:", "tel:")):
            continue
        if url.startswith(("http://", "https://", "//")):
            remote.append(url)
            continue
        refs.append(url)
    if remote:
        warns += 1
        lines.append("✗ 离线外链：发现 %d 个需联网地址（%s）" % (len(remote), "、".join(remote[:2])[:80]))
    else:
        passed += 1
        lines.append("✓ 完全离线：HTML 中没有 http(s) 外链资源")
    missing = []
    for url in refs:
        part = urllib.parse.unquote(urllib.parse.urlsplit(url).path).replace("/", os.sep)
        if not part:
            continue
        fp = os.path.normpath(os.path.join(base, part))
        if not (fp == base or fp.startswith(base + os.sep)):
            missing.append(url)
            continue
        if not os.path.exists(fp):
            missing.append(url)
    if missing:
        warns += 1
        lines.append("✗ 本地资源缺失：%d 个文件找不到（%s）" % (
            len(missing), "、".join(sorted(set(missing))[:4])[:100]))
    else:
        passed += 1
        lines.append("✓ 本地资源齐全：图片 / 样式 / 脚本引用都能在本目录找到")
    required = {
        "HTML5 文档结构": bool(re.search(r'<!doctype\s+html', html, re.I) and re.search(r'</html\s*>', html, re.I)),
        "页面标题": bool(re.search(r'<title[^>]*>\s*\S', html, re.I)),
        "移动端适配": bool(re.search(r'name=["\']viewport["\']', html, re.I)),
    }
    for name, good in required.items():
        if good:
            passed += 1
            lines.append("✓ " + name)
        else:
            warns += 1
            lines.append("! 建议补上：" + name)
    kind, slots = count_carousel_slots(html)
    if kind:
        has_arrow = bool(re.search(r'class="[^"]*(?:c-arrow|hero-arrow)', html))
        has_dots = bool(re.search(r'class="[^"]*(?:c-dots|hero-dots)', html))
        timed = get_carousel_interval_ms(html) is not None
        sub = slots > 0 and has_arrow and has_dots and timed
        from assist import carousel_evidence
        method, _ = carousel_evidence(html)
        if slots >= 2 and method:
            passed += 1
            lines.append(f"✓ 轮播：{slots} 张图片，检测到 {method} 切换逻辑，请预览验证")
        elif kind == "inline" and slots >= 2 and timed:
            passed += 1
            lines.append("✓ 发现 %d 张轮播图和定时器，请预览检查实际切换" % slots)
        elif sub:
            passed += 1
            lines.append("✓ 轮播功能：%d 张、左右切换、圆点指示、自动切换（%s 秒）" % (
                slots, ("%.2f" % (get_carousel_interval_ms(html) / 1000.0)).rstrip("0").rstrip(".")))
        else:
            warns += 1
            lines.append("! 轮播功能有缺项：图片/箭头/圆点/自动切换请逐项核对")
    local_images = 0
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("ai浮窗_backup", "node_modules", "__pycache__")]
        local_images += sum(1 for n in filenames if n.lower().endswith(IMAGE_EXTS))
    if local_images:
        passed += 1
        lines.append("✓ 本地素材：站点目录里找到 %d 张图片（离线可用）" % local_images)
    else:
        warns += 1
        lines.append("! 没有找到本地图片素材，当前可能是纯色/渐变占位")
    lines.append("—— 共 %d 项通过，%d 项需留意 ——" % (passed, warns))
    return passed, lines


def audit_site_pages(site_path):
    base = os.path.dirname(os.path.abspath(site_path))
    pages = [site_path] + [os.path.join(base, name) for name in sorted(os.listdir(base))
        if name.lower().endswith((".html",".htm")) and name != os.path.basename(site_path)
        and os.path.isfile(os.path.join(base,name))]
    total, report = 0, []
    for page in pages:
        count, lines = audit_offline_page(page)
        total += count
        report.append("【%s】" % os.path.basename(page))
        report.extend(lines)
    return total, report


def export_site_bundle(site_path, output_path, *, submission=False):
    """默认只打包网站资源。作业模式额外保留根目录 Logo PSD 和答题卡。"""
    site = os.path.abspath(str(site_path or ""))
    base = os.path.dirname(site)
    if not site or not os.path.isfile(site):
        raise ValueError("当前没有可导出的网页文件")
    out = os.path.abspath(str(output_path or ""))
    if not out.lower().endswith(".zip"):
        out += ".zip"
    allowed = {".html", ".htm", ".css", ".js", ".mjs", ".json",
               ".woff", ".woff2", ".ttf", ".otf", ".eot"} | set(IMAGE_EXTS)
    skip_dirs = {"ai浮窗_backup", "node_modules", ".git", "__pycache__", ".vscode", ".idea"}
    files = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in skip_dirs]
        for name in sorted(filenames):
            fp = os.path.abspath(os.path.join(dirpath, name))
            if name.startswith(".") or name.lower() in {"boxes.json","内容.json"} or os.path.islink(fp):
                continue
            if submission and dirpath == base and name.lower() in {"logo.psd","答题卡.doc","答题卡.docx"}:
                files.append(fp)
                continue
            if fp == out or os.path.splitext(name)[1].lower() not in allowed:
                continue
            try:
                if os.path.getsize(fp) > 60 * 1024 * 1024:
                    raise ValueError("网页资源超过 60 MB，请检查：" + name)
            except OSError as exc:
                raise ValueError("无法读取站点资源：" + name) from exc
            files.append(fp)
    if site not in files:
        files.insert(0, site)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(out),suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for fp in files:
                zf.write(fp, os.path.relpath(fp, base).replace(os.sep, "/"))
        with zipfile.ZipFile(tmp) as zf:
            if zf.testzip():
                raise ValueError("压缩包校验失败")
        os.replace(tmp,out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return len(files), os.path.getsize(out)
