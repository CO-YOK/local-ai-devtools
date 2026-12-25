# -*- coding: utf-8 -*-
"""轮播图圆点（小圆点/指示器）的位置识别与调整。

只使用标准库，供浮窗和离线回归测试共用：
- 自动识别生成的“企业模板”经典的 .c-dots 和现代版的 .hero-dots，
  也兼容常见的 carousel-indicators / slider-dots / swiper-pagination 容器；
- 识别“把轮播图片下面那个点放到中间去”这一类追加要求；
- 在页面 <head> 末尾插入一段带标记的覆盖样式，不改动原模板规则，
  所以偏移量、颜色、点大小、间距、点击切换逻辑都原样保留。
"""
import re


POSITION_LABELS = {"left": "左侧", "center": "中间", "right": "右侧"}
POSITIONS = ("left", "center", "right")
_CYCLE_NEXT = {"right": "center", "center": "left", "left": "right"}
_MARKER_ATTR = "data-ai-floater-dots"
_MARKER_STYLE_RE = re.compile(
    r'<style\b[^>]*\bdata-ai-floater-dots\b[^>]*>.*?</style\s*>', re.I | re.S)
_ALIGN_ATTR_RE = re.compile(
    r'\bdata-ai-dots-align\s*=\s*["\']?(left|center|right)\b', re.I)
_TAG_RE = re.compile(r'<([a-zA-Z][\w:-]*)\b([^>]*)>', re.S)
_DROP_SCRIPT_STYLE_RE = re.compile(
    r'<(script|style)\b[^>]*>.*?</\1\s*>', re.I | re.S)
_STYLE_BLOCK_RE = re.compile(
    r'<style\b([^>]*)>(.*?)</style\s*>', re.I | re.S)
_CSS_COMMENT_RE = re.compile(r'/\*.*?\*/', re.S)
_CSS_RULE_RE = re.compile(r'([^{}]+)\{([^{}]*)\}')
_IMPORTANT_RE = re.compile(r'\s*!important\s*$', re.I)
_LENGTH_RE = re.compile(
    r'^(?:0|auto|-?(?:\d+(?:\.\d+)?|\.\d+)(?:px|%|em|rem|vw|vh|vmin|vmax|ch|ex|cm|mm|in|pt|pc))$',
    re.I)


# 容器类名的优先级：本工具自己生成的两种模板排最前，其次才是通用轮播组件名。
_KNOWN_CONTAINER_TOKENS = {
    "c-dots": 1000,
    "hero-dots": 960,
    "hero-dots-container": 955,
    "hero-indicators": 930,
    "hero-pagination": 925,
    "carousel-indicators": 900,
    "carousel-dots": 895,
    "slider-dots": 890,
    "slider-indicators": 885,
    "slider-pagination": 880,
    "banner-dots": 875,
    "banner-indicators": 870,
    "banner-pagination": 865,
    "swiper-pagination": 860,
    "slide-dots": 855,
    "slides-dots": 850,
    "slide-indicators": 845,
    "slides-indicators": 840,
    "carousel-bullets": 835,
    "hero-bullets": 830,
    "dot-nav": 820,
    "dotnav": 815,
    "dots-nav": 810,
    "nav-dots": 805,
    "indicator-dots": 800,
    "indicators": 790,
    "dots": 780,
    "pagination-dots": 775,
}
_GENERIC_CONTAINER_RE = re.compile(
    r'(?:^|[-_])(?:dots|indicators|pagination|bullets)(?:$|[-_])', re.I)


def _attrs_dict(attrs):
    out = {}
    for m in re.finditer(
            r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', attrs or ""):
        val = m.group(2)
        if val is None:
            val = m.group(3) if m.group(3) is not None else m.group(4)
        out[m.group(1).lower()] = val or ""
    return out


def _token_score(token):
    low = token.strip().lower()
    if not low:
        return 0
    if low in _KNOWN_CONTAINER_TOKENS:
        return _KNOWN_CONTAINER_TOKENS[low]
    # 只认表示“一组圆点”的复数/容器词，避免把单个 .dot 当成容器。
    if _GENERIC_CONTAINER_RE.search(low):
        return 300
    if low in ("slider-controls", "carousel-controls", "hero-controls"):
        return 180
    return 0


def _id_score(id_value):
    low = (id_value or "").strip().lower()
    if not low:
        return 0
    if low in _KNOWN_CONTAINER_TOKENS:
        return _KNOWN_CONTAINER_TOKENS[low] - 10
    if re.search(r'(?:^|[-_])(?:dots|indicators|pagination|bullets)(?:$|[-_])', low):
        return 240
    # heroDots / carouselIndicators 这类驼峰转小写后没有分隔符
    if re.search(r'(?:dots|indicators|pagination|bullets)$', low):
        return 235
    return 0


def _selector_for_id(id_value):
    if re.match(r'^[A-Za-z_][\w-]*$', id_value or ""):
        return "#" + id_value
    escaped = (id_value or "").replace("\\", "\\\\").replace('"', '\\"')
    return '[id="' + escaped + '"]'


def _find_dots_targets(html):
    """返回按优先级排好的候选 [(selector, attrs_dict), ...]。"""
    skeleton = _DROP_SCRIPT_STYLE_RE.sub("", html or "")
    ranked = []
    for order, m in enumerate(_TAG_RE.finditer(skeleton)):
        attrs_raw = m.group(2)
        # 自闭合标签/注释不会带 class 或 id，直接跳过
        if not re.search(r'\b(?:class|id)\s*=', attrs_raw, re.I):
            continue
        attrs = _attrs_dict(attrs_raw)
        classes = (attrs.get("class") or "").split()
        id_value = (attrs.get("id") or "").strip()
        best_score, best_tokens = 0, []
        for token in classes:
            score = _token_score(token)
            if score > best_score:
                best_score, best_tokens = score, [token]
            elif score == best_score and score:
                best_tokens.append(token)
        if _id_score(id_value) > best_score:
            best_score = _id_score(id_value)
            best_tokens = []
        if best_score:
            ranked.append((best_score, -order, classes, id_value, attrs))
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
    out = []
    for _score, _order, classes, id_value, attrs in ranked:
        seen = set()
        for token in classes:
            selector = "." + token
            if selector not in seen:
                out.append((selector, attrs))
                seen.add(selector)
        if id_value:
            selector = _selector_for_id(id_value)
            if selector not in seen:
                out.append((selector, attrs))
    return out


def _style_blocks(html):
    """现有页面里的普通 <style> 块（排除本模块自己插入的覆盖块）。"""
    out = []
    for m in _STYLE_BLOCK_RE.finditer(html or ""):
        if re.search(r'\b' + re.escape(_MARKER_ATTR) + r'\b', m.group(1) or "", re.I):
            continue
        out.append(m.group(2) or "")
    return out


def _normalize_selector(sel):
    sel = re.sub(r'\s+', ' ', sel.strip())
    sel = re.sub(r'\s*([>+~])\s*', r'\1', sel)
    return sel


def _rule_declarations(html, selector):
    """找 selector 的原始规则声明；多个规则时取第一个（通常是基础规则，媒体查询在后）。"""
    target = _normalize_selector(selector)
    for block in _style_blocks(html):
        css = _CSS_COMMENT_RE.sub("", block)
        for m in _CSS_RULE_RE.finditer(css):
            sels = [_normalize_selector(s) for s in m.group(1).split(",")]
            if target in sels:
                return _parse_decls(m.group(2))
    return None


def _parse_decls(body):
    out = {}
    for part in (body or "").split(";"):
        if ":" not in part:
            continue
        key, val = part.split(":", 1)
        key = key.strip().lower()
        if key:
            out[key] = val.strip()
    return out


def _plain(value):
    return _IMPORTANT_RE.sub("", str(value or "")).strip()


def _alignment_from_decls(decls):
    def v(name):
        return _plain((decls or {}).get(name, "")).lower().replace(" ", "")

    left, right, transform = v("left"), v("right"), v("transform")
    justify, text_align = v("justify-content"), v("text-align")
    if (("translatex(-50%)" in transform or "translate(-50%" in transform)
            and left not in ("", "auto")):
        return "center"
    if left.startswith("50%") or left in ("calc(50%)", "calc(50% - 0px)"):
        return "center"
    if justify == "center" or text_align == "center":
        if (not left and not right) or (left in ("0", "0px") and right in ("0", "0px")):
            return "center"
    if right and right != "auto" and left in ("", "auto"):
        return "right"
    if left and left != "auto" and right in ("", "auto"):
        return "left"
    if right and right != "auto":
        return "right"
    if left and left != "auto":
        return "left"
    return ""


def _safe_css_value(value, default=""):
    value = _plain(value)
    if not value or any(ch in value for ch in "{};<>"):
        return default
    return value


def _base_info(html, selector, attrs):
    """返回原规则里的对齐方向、垂直锚点/偏移和左右安全边距。"""
    decls = _rule_declarations(html, selector)
    if decls is None:
        decls = _parse_decls((attrs or {}).get("style", ""))
    decls = decls or {}
    raw_left, raw_right = _plain(decls.get("left", "")), _plain(decls.get("right", ""))
    raw_top, raw_bottom = _plain(decls.get("top", "")), _plain(decls.get("bottom", ""))
    anchor, offset = "bottom", "14px"
    if raw_bottom and raw_bottom.lower() != "auto":
        anchor, offset = "bottom", _safe_css_value(raw_bottom, "14px")
    elif raw_top and raw_top.lower() != "auto":
        anchor, offset = "top", _safe_css_value(raw_top, "20px")
    # 居中规则的 left/right 可能是 auto/50%，不能拿来当靠左或靠右的边距。
    inset = "16px"
    for raw in (raw_right, raw_left):
        candidate = _safe_css_value(raw)
        low = candidate.lower()
        if candidate and low not in ("auto", "50%", "0", "0px") and _LENGTH_RE.match(candidate):
            inset = candidate
            break
    return {
        "align": _alignment_from_decls(decls),
        "anchor": anchor,
        "offset": offset,
        "inset": inset,
    }


def _pick_target(html):
    """选一个能真正生效的轮播圆点容器，返回 (selector, attrs, base_info)。"""
    targets = _find_dots_targets(html)
    if not targets:
        return "", {}, {}
    # 先选“页面上有对应 CSS 规则”的候选，保证知道它原来是左/中/右和上下偏移。
    for selector, attrs in targets:
        if _rule_declarations(html, selector) is not None:
            return selector, attrs, _base_info(html, selector, attrs)
    selector, attrs = targets[0]
    return selector, attrs, _base_info(html, selector, attrs)


def _marker_alignment(html):
    for m in _STYLE_BLOCK_RE.finditer(html or ""):
        if not re.search(r'\b' + re.escape(_MARKER_ATTR) + r'\b', m.group(1) or "", re.I):
            continue
        a = _ALIGN_ATTR_RE.search(m.group(1) or "")
        if a and a.group(1).lower() in POSITIONS:
            return a.group(1).lower()
    return ""


def find_dots_selector(html):
    """返回轮播圆点容器的 CSS 选择器；找不到返回空串。"""
    return _pick_target(html or "")[0]


def get_dot_position(html):
    """读当前圆点位置：left / center / right；没有圆点返回空串。"""
    selector, _attrs, _info = _pick_target(html or "")
    if not selector:
        return ""
    marked = _marker_alignment(html or "")
    if marked:
        return marked
    return _info.get("align", "")


def next_dot_position(position):
    """「更换位置」按钮的循环顺序：右 → 中 → 左 → 右。"""
    return _CYCLE_NEXT.get(position or "", "center")


def _build_override_style(selector, info, position, nl):
    anchor = info.get("anchor") or "bottom"
    offset = _safe_css_value(info.get("offset"), "14px")
    inset = _safe_css_value(info.get("inset"), "16px")
    other = "top" if anchor == "bottom" else "bottom"
    if position == "center":
        place = "left:50% !important;right:auto !important;transform:translateX(-50%) !important"
    elif position == "left":
        place = "left:%s !important;right:auto !important;transform:none !important" % inset
    elif position == "right":
        place = "left:auto !important;right:%s !important;transform:none !important" % inset
    else:
        raise ValueError("不支持的圆点位置：" + str(position))
    rule = (selector + "{" + place + ";" + anchor + ":" + offset
            + " !important;" + other + ":auto !important}")
    return ('<style %s="1" data-ai-dots-align="%s">/* AI浮窗轮播圆点位置：%s */%s%s%s</style>'
            % (_MARKER_ATTR, position, POSITION_LABELS[position], nl, rule, nl))


def set_dot_position(html, position):
    """把圆点覆盖样式设为指定位置，返回 (新 HTML, 实际选中的选择器)。
    页面没有轮播圆点容器时抛 ValueError，原 HTML 不返回。"""
    html = html or ""
    if position not in POSITIONS:
        raise ValueError("不支持的圆点位置：" + str(position))
    selector, attrs, info = _pick_target(html)
    if not selector:
        raise ValueError("当前页面没有找到轮播圆点")
    nl = "\r\n" if "\r\n" in html else "\n"
    style = _build_override_style(selector, info, position, nl)
    m = _MARKER_STYLE_RE.search(html)
    if m:
        tail = _MARKER_STYLE_RE.sub("", html[m.end():], count=0)
        return html[:m.start()] + style + tail, selector
    m = re.search(r'</head\s*>', html, re.I)
    if m:
        return html[:m.start()] + style + nl + html[m.start():], selector
    m = re.search(r'</body\s*>', html, re.I)
    if m:
        return html[:m.start()] + style + nl + html[m.start():], selector
    return html + (nl if html and not html.endswith(("\n", "\r")) else "") + style + nl, selector


def cycle_dot_position(html):
    """把页面圆点换到下一种位置，返回 (新 HTML, 原位置, 新位置, 选择器)。"""
    selector, _attrs, _info = _pick_target(html or "")
    if not selector:
        raise ValueError("当前页面没有找到轮播圆点")
    old = get_dot_position(html or "")
    new = next_dot_position(old)
    new_html, _ = set_dot_position(html or "", new)
    return new_html, old, new, selector


# ---------------------------------------------------------------------------
# 追加要求（“把轮播图片下面那个点放到中间去”）的识别
# ---------------------------------------------------------------------------
_CAROUSEL_RE = re.compile(r'轮播|幻灯片|走马灯|banner|carousel|slider|swiper', re.I)
_EXPLICIT_DOT_RE = re.compile(
    r'小?圆点|指示点|指示器|分页(?:点|器)?|导航点|轮播点|'
    r'(?:dot|indicator|bullet)s?\b|pagination', re.I)
_CAROUSEL_BARE_DOT_RE = re.compile(
    r'(?:轮播(?:图片|图|展示)?|幻灯片|走马灯|banner|carousel|slider|swiper)'
    r'[的下面上里中底部方底下]{0,8}'
    r'(?:那个|这个|那些|这排|那排|所有|小|圆|指示|导航|分页)*点', re.I)
_THAT_DOT_RE = re.compile(
    r'(?:轮播|幻灯片|滑条|banner|carousel|slider|swiper)[^。；\n]{0,24}?'
    r'(?:下面|下方|底部|底下|上面|上方)[^。；\n]{0,12}?'
    r'(?:那个|这个|那排|这排)\s*[.。•·]', re.I)
_PRONOUN_DOT_RE = re.compile(
    r'(?:轮播|幻灯片|banner|carousel|slider|swiper)[^。；\n]{0,24}?'
    r'(?:下面|下方|底部|底下|上面|上方)[^。；\n]{0,8}?'
    r'(?:那个|这个)(?=\s*(?:给|放|移|调|挪|摆|去|到|往|向|$|[，,；;]))', re.I)
_CENTER_RE = re.compile(r'正?中间|正?中央|居中|中心|(?<![一有差])中点')
_LEFT_RE = re.compile(r'最?左(?:边|侧|面|方)?|靠左|偏左|往左|向左')
_RIGHT_RE = re.compile(r'最?右(?:边|侧|面|方)?|靠右|偏右|往右|向右')


def requested_dot_position(text):
    """从中间/附加要求识别想让轮播圆点去的位置。
    返回 center / left / right；没有明确要求返回空串。"""
    raw = re.sub(r'\s+', ' ', str(text or "")).strip()
    if not raw or not _CAROUSEL_RE.search(raw):
        return ""
    has_dot = bool(_EXPLICIT_DOT_RE.search(raw)
                   or _CAROUSEL_BARE_DOT_RE.search(raw)
                   or _THAT_DOT_RE.search(raw)
                   or _PRONOUN_DOT_RE.search(raw))
    if not has_dot:
        return ""
    # “左右箭头”“两侧箭头”是在描述箭头，不是给圆点选方向
    cleaned = re.sub(r'左右|两侧|两边|二者', '', raw)
    if _CENTER_RE.search(cleaned):
        return "center"
    has_left, has_right = bool(_LEFT_RE.search(cleaned)), bool(_RIGHT_RE.search(cleaned))
    if has_left and not has_right:
        return "left"
    if has_right and not has_left:
        return "right"
    return ""


def position_label(position):
    return POSITION_LABELS.get(position or "", "未知")
