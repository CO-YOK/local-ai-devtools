# -*- coding: utf-8 -*-
"""企业门户模板生成器（离线、确定性、无外部依赖）。

对外只暴露 ``build_site_page(topic, assets, files=None)``：
根据中文需求文本解析品牌与导航，再严格使用调用方提供的本地图片清单，
生成一份自包含的企业门户首页 HTML（内联 CSS / JS，无任何远程资源）。

本模块不读取磁盘、不访问网络；行业内容来自同目录的 industry_templates.py。
"""

import html
import re

from industry_templates import is_transport as _is_transport_topic
from industry_templates import pick_profile as _pick_industry_profile

__all__ = ["build_site_page"]

_FALLBACK_BRAND = "企业门户"
_FALLBACK_NAV = ["首页", "企业概况", "新闻中心", "产品服务", "联系我们"]
_USEDCAR_NAV = ["首页", "在售车源", "我要卖车", "购车指南", "二手车资讯", "关于我们", "联系我们"]
_USEDCAR_RE = re.compile(r"二手车|车源|买车|卖车|购车|车行|汽车交易|二手车平台")
_IMAGE_EXTS = {"png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "ico", "avif"}


def _is_usedcar(text):
    return bool(_USEDCAR_RE.search(str(text or "")))

# ---------------------------------------------------------------------------
# 品牌解析
# ---------------------------------------------------------------------------

_BRAND_SUFFIXES = ("快客", "集团", "公司", "商城", "平台", "科技", "物流", "酒店", "银行", "学院", "医院", "旅游", "航空", "网站")
_BRAND_LABELS = (
    "网站名称|网站名|站点名称|站点名|公司名称|公司名|品牌名称|品牌名|企业名称|企业名|"
    "平台名称|平台名|商城名称|商城名|项目名称|系统名称|店铺名称|机构名称|集团名称|官网名称|"
    "产品名称|服务名称|名称"
)
_BRAND_SEP = r"(?:设置为|设为|定为|命名为|取名为|为|是|叫|叫做|名为|[:：])"
_BRAND_VALUE = r"[^「」『』“”\"'《》，,。；;、\s:：\n\r]{2,24}"

_LABEL_RE = re.compile(r"(?:" + _BRAND_LABELS + r")\s*" + _BRAND_SEP + r"\s*[「『“\"'《]?\s*(" + _BRAND_VALUE + r")")
_LABEL_QUOTE_RE = re.compile(r"(?:" + _BRAND_LABELS + r")\s*[「『“\"'《]\s*([^」』”\"'》\n\r]{2,24})")
_CUE_RE = re.compile(
    r"(?:(?:品牌|网站|站点|公司|企业|集团|平台|商城|店铺|机构)(?:名称|名)?\s*"
    + _BRAND_SEP
    + r"|(?:名为|叫做|命名为|取名为)\s*)"
    r"\s*[「『“\"'《]?\s*(" + _BRAND_VALUE + r")"
)
_QUOTE_PAIRS = (("“", "”"), ("「", "」"), ("『", "』"), ("《", "》"), ("‘", "’"), ('"', '"'), ("'", "'"))

_BRAND_GENERIC = {
    "企业门户", "企业门户网站", "门户网站", "企业网站", "公司网站", "官方网站", "企业官网", "公司官网",
    "网站", "公司", "集团", "商城", "平台", "科技", "物流", "酒店", "银行", "学院", "医院", "旅游",
    "航空", "服务", "产品", "新闻", "资讯", "首页", "导航", "我们公司", "本公司", "该公司", "贵公司",
    "我的公司", "他的公司", "一家公司", "一个网站", "个人网站", "我的网站", "科技有限公司",
    "网络科技有限公司", "信息科技有限公司", "企业管理有限公司", "有限公司", "企业", "门户", "模板",
    "网站模板", "企业模板", "公司名称", "网站名称", "品牌名称", "项目名称", "示例网站", "演示网站",
    "教学网站", "课程作业", "作业", "考试", "测试", "案例", "项目", "科技公司", "网络公司", "平台网站",
    "商城网站", "服务网站", "官网", "企业门户首页", "公司首页", "网站首页", "主站", "站点",
}
_BRAND_META_CONTAINS = (
    "导航", "要求", "页面", "轮播", "表单", "版权", "页脚", "配色", "风格", "模板", "教程", "作业",
    "课程", "考试", "测试", "演示", "示例", "案例", "按钮", "输入框", "新窗口", "新标签", "响应式",
    "居中", "布局", "字体", "主色", "制作", "生成", "创建", "企业门户", "门户网站", "官方网站",
    "企业网站", "公司网站", "网站模板", "科技感", "简约", "清新", "大气", "简洁", "美观",
)
_BRAND_REJECT_WORDS = {
    "绿色", "白色", "橙色", "蓝色", "红色", "紫色", "黄色", "黑色", "灰色", "粉色", "清新", "简洁",
    "大气", "现代", "商务", "响应式", "自适应", "单页", "多页", "静态", "动态", "中文", "英文", "简体",
    "美观", "漂亮", "专业", "免费", "在线", "本地", "离线", "通用", "标准", "基础", "简单", "实用",
    "高级", "酷炫", "国际化", "企业风", "简约", "员工", "客户", "用户", "会员", "旅客", "乘客", "消费者",
    "游客", "大家", "课程作业", "教学演示", "演示站点", "示例数据", "模板演示", "HTML", "CSS", "JS",
    "Vue", "http", "https", "www", "model.html", "首页", "导航", "导航栏", "网站", "企业", "公司",
    "品牌", "官网", "页面", "模板", "设计", "要求", "功能", "内容", "信息", "服务", "产品", "新闻",
    "资讯", "关于", "联系", "首页栏目", "导航菜单", "主导航", "顶部导航", "菜单栏",
}
_BRAND_STOP_WORDS = (
    "网站名称", "公司名称", "品牌名称", "企业名称", "平台名称", "项目名称", "导航栏", "导航条", "导航菜单",
    "主导航", "顶部导航", "网站导航", "欢迎访问", "版权所有", "版权所属", "联系我们", "关于我们",
    "包含", "包括", "含有", "设有", "设置", "依次", "分别", "要求", "页面", "网站", "首页", "制作",
    "生成", "创建", "设计", "打造", "建设", "开发", "实现", "搭建", "新建", "欢迎", "访问", "走进",
    "了解", "聚焦", "品牌", "公司", "企业", "集团", "门户", "模板", "主题", "风格", "配色", "颜色",
    "使用", "采用", "需要", "支持", "功能", "模块", "内容", "展示", "体现", "突出", "选择", "推荐",
    "本次", "这里", "我们", "我的", "以及", "并且", "其中", "版权", "所有", "提供", "服务", "产品",
    "项目", "平台", "商城", "站点", "官方", "在线", "一个", "一家", "这款", "这个", "咱们", "建立",
    "开设", "运营", "品牌名", "网站名", "公司名", "名为", "叫做", "称为", "请", "帮", "帮我", "给",
    "为", "是", "叫", "的", "和", "与", "及", "并", "以", "把", "将", "在", "对", "向", "从", "到",
    "由", "用", "做", "看", "选", "找", "这", "那", "个", "家", "款", "套", "份", "等", "了", "吗",
    "呢", "吧", "某", "本", "该", "共", "还", "也", "就", "才", "都", "很", "更", "最", "可", "能",
    "会", "要", "想", "让", "使", "于", "之", "其", "此", "他", "她", "它",
)
_BRAND_STOP_RE = re.compile("|".join(re.escape(word) for word in sorted(set(_BRAND_STOP_WORDS), key=len, reverse=True)))
_BRAND_SUFFIX_RE = re.compile("|".join(re.escape(word) for word in sorted(_BRAND_SUFFIXES, key=len, reverse=True)))
_BRAND_SEGMENT_SPLIT_RE = re.compile(r"[。；;，,、！!？?\n\r：:（(【\[「『“\"'《》<>|/—–\s]")

_NAV_NOISE = {
    "首页", "关于我们", "关于集团", "关于公司", "公司简介", "企业概况", "集团概况", "走进我们",
    "企业文化", "新闻中心", "新闻资讯", "公司新闻", "行业动态", "产品中心", "产品服务", "业务范围",
    "服务网络", "服务指南", "客户服务", "旅客中心", "会员中心", "出行咨询", "联系我们", "人才招聘",
    "商务合作", "在线留言", "帮助中心", "网站地图", "下载中心", "案例展示", "合作伙伴", "关于虎跃",
    "虎跃资讯", "导航", "导航栏", "菜单", "栏目", "页面", "网站", "轮播图", "快速查询", "订阅",
    "三栏内容", "版权", "页脚",
}


def _clean_brand(raw):
    """清理品牌候选词；返回合法品牌或空字符串。"""
    if not isinstance(raw, str):
        return ""
    if re.search('学号|姓名|例如|压缩包', raw):
        return ''
    cand = raw.strip()
    cand = cand.strip(" \t\u3000“”\"'‘’「」『』《》〈〉()（）【】[]<>。，、；：!?…·—–-|/\\")
    cand = re.sub(r"[（(][^（）()]{0,20}[）)]", "", cand).strip()
    cand = re.sub(r"^(?:一个|一家|这个|那个|这家|那家|本次|我们的|我的|咱们的|贵方|贵)\s*", "", cand)
    cand = re.sub(r"(?:的)?(?:官方网站|官网)$", "", cand).strip()
    if cand.endswith("企业门户") or cand.endswith("门户网站"):
        rest = re.sub(r"(?:企业门户|门户网站)$", "", cand).strip()
        if len(rest) >= 2:
            cand = rest
    cand = cand.strip(" \t\u3000“”\"'‘’「」『』《》〈〉()（）【】[]<>。，、；：!?…·—–-|/\\")
    cand = re.sub(r"^[的之\s]+|[的之\s]+$", "", cand)
    cand = re.sub(r"\s+", " ", cand).strip()
    if len(cand) < 2 or len(cand) > 20:
        return ""
    if re.search(r"<|>|\{|\}|\\|/|[\x00-\x1f]", cand):
        return ""
    if not re.search(r"[\u4e00-\u9fffA-Za-z]", cand):
        return ""
    if cand in _BRAND_GENERIC or cand in _BRAND_REJECT_WORDS:
        return ""
    low = cand.lower()
    if low in {"html", "css", "js", "javascript", "vue", "http", "https", "www", "model.html"}:
        return ""
    if any(word in cand for word in _BRAND_META_CONTAINS):
        return ""
    if any(word in cand for word in ("绿色", "白色", "橙色", "蓝色", "红色", "紫色", "黄色", "黑色", "灰色")):
        return ""
    if re.match(r"^[绿白橙蓝红紫黄黑灰粉]色", cand):
        return ""
    if re.search(r"(?:共|约)?\d+\s*(?:项|个|条|页|张|套)", cand):
        return ""
    if re.search(r"^(?:关于|走进|了解|聚焦|点击|包含|包括|需要|要求|整体|页面|导航|联系|加入)", cand):
        return ""
    if cand.startswith(("http", "www.")):
        return ""
    return cand


def exam_brand(text):
    """题头公司名优先于超链接引号和压缩包命名示例。"""
    direct = re.search(r'(?:企业名称|公司名称|品牌名称)\s*[：:]\s*[“「"]?([\w·]{2,32})',text)
    if direct and not re.search('学号|姓名|例如',direct[1]) and not re.search('改为|改成|替换为',text):
        return direct[1]
    heading = re.search(r'(?:企业门户网站|网站首页|企业官网|公司网站)\s*[（(「“]([^()（）”」\n]{2,22})[）)」”]',text)
    if heading and not re.search('学号|姓名|例如|页面居中|居中显示|效果图|要求|布局',heading[1]) and not re.search('改为|改成|替换为',text):
        return heading[1].strip()
    if re.search(r'(?:改成|改为|替换为|企业名称[：:]|公司名称[：:]|品牌名称[：:])', text):
        return ''
    m = re.match(r'^\s*(?:请为|为)?([\u4e00-\u9fffA-Za-z0-9·]{2,20}?公司)(?=二手车|网站|官网|[，。；\s]|$)', text)
    if m and not re.search('学号|姓名|制作|设计|首页|要求', m[1]):
        return m[1]
    if '学号姓名' in text and 'model.html' in text.lower() and not re.search('(?:集团|有限公司|贸易公司|客运公司)', text):
        return '企业名称待确认'
    return ''


def _extract_brand(topic):
    """从需求文本中提取品牌；失败返回默认品牌。"""
    text = topic if isinstance(topic, str) else ""
    if not text.strip():
        return _FALLBACK_BRAND

    if exam_brand(text):
        return exam_brand(text)
    # 0) “把 A 改成 B”“将 A 替换为 B”的品牌替换指令
    for m in re.finditer(
            r"(?:把|将)\s*[^，,。；;\n]{1,24}?(?:改成|改为|换成|替换成|替换为|更换成|更换为)\s*"
            r"[「『“\"'《]?\s*([^」』”\"'》\s，,。；;\n]{2,20})", text):
        brand = _clean_brand(m.group(1))
        if brand:
            return brand

    # 1) 显式名称标签（网站名称 / 公司名称 / 品牌名称 / 名称 等）
    label_matches = []
    for m in _LABEL_RE.finditer(text):
        label_matches.append((m.start(), m.group(1)))
    for m in _LABEL_QUOTE_RE.finditer(text):
        label_matches.append((m.start(), m.group(1)))
    for _, raw in sorted(label_matches, key=lambda item: item[0]):
        brand = _clean_brand(raw)
        if brand:
            return brand

    # 2) 品牌/网站/公司 + 为/是/叫/： 等提示语
    for m in _CUE_RE.finditer(text):
        brand = _clean_brand(m.group(1))
        if brand:
            return brand

    # 3) 中文引号（或英文引号）中的名称
    quoted = []
    for open_q, close_q in _QUOTE_PAIRS:
        pattern = re.escape(open_q) + r"([^" + re.escape(open_q) + re.escape(close_q) + r"\n\r]{2,24})" + re.escape(close_q)
        for m in re.finditer(pattern, text):
            raw = m.group(1)
            brand = _clean_brand(raw)
            if not brand:
                continue
            if brand in _NAV_NOISE:
                continue
            before = text[max(0, m.start() - 24):m.start()]
            ends_suffix = brand.endswith(_BRAND_SUFFIXES)
            near_cue = bool(re.search(r"品牌|名称|名为|叫做|命名|取名|网站|公司|企业|平台|商城|项目", before))
            if ends_suffix:
                score = 0
            elif near_cue:
                score = 1
            elif len(brand) <= 8:
                score = 2
            else:
                continue
            quoted.append((score, m.start(), brand))
    if quoted:
        quoted.sort(key=lambda item: (item[0], item[1]))
        return quoted[0][2]

    # 4) 以常见后缀结尾的词组
    suffix_candidates = []
    seen_candidates = set()
    for m in _BRAND_SUFFIX_RE.finditer(text):
        suffix = m.group(0)
        start = m.start()
        left = text[:start]
        last_boundary = -1
        for bm in _BRAND_SEGMENT_SPLIT_RE.finditer(left):
            last_boundary = bm.end()
        before = left[last_boundary + 1:]
        if not before:
            continue
        markers = list(_BRAND_STOP_RE.finditer(before))
        prefix = ""
        for mk in reversed(markers):
            rest = before[mk.end():].strip("的之 ")
            if 2 <= len(rest) <= 6:
                prefix = rest
                break
        if not prefix:
            rest = before.strip("的之 ")
            if 2 <= len(rest) <= 6:
                prefix = rest
        if not prefix:
            continue
        brand = _clean_brand(prefix + suffix)
        if not brand or brand in seen_candidates:
            continue
        if not brand.endswith(_BRAND_SUFFIXES):
            continue
        if len(brand) > 12:
            continue
        seen_candidates.add(brand)
        suffix_candidates.append((abs(len(brand) - 4), start, brand))
    if suffix_candidates:
        suffix_candidates.sort(key=lambda item: (item[0], item[1], len(item[2])))
        return suffix_candidates[0][2]

    return _FALLBACK_BRAND


# ---------------------------------------------------------------------------
# 导航解析与链接规则
# ---------------------------------------------------------------------------

_NAV_KEYWORD_RE = re.compile(r"(?:导航栏|导航条|导航菜单|主导航|顶部导航|网站导航|栏目导航|导航|菜单栏|菜单|栏目)")
_NAV_INTRO_RE = re.compile(
    r"(?:依次|分别|主要)?(?:包含|包括|含有|设有|设置|列出|分为|如下|分别是|依次为|依次是|含)\s*[：:]?\s*"
    r"|(?:导航栏|导航条|导航菜单|主导航|顶部导航|网站导航|菜单栏|菜单|栏目|依次|分别|主要)?\s*[：:]\s*"
    r"|(?:设为|设置为|为|是|有)\s*"
)
_NAV_STOP_START = (
    "其中", "同时", "另外", "此外", "并且", "而且", "要求", "整体", "页面", "导航栏", "导航条",
    "点击", "配色", "风格", "主色", "包含", "包括", "需要", "还需", "还要", "以及", "随后", "然后",
    "具体", "其他", "其余", "左栏", "右栏", "三栏", "两栏", "轮播", "表单", "版权", "页脚",
)
_NAV_WEAK_START = ("使用", "采用", "支持", "实现", "设置", "配备", "具备", "提供", "展示", "体现", "突出", "打造", "设计", "制作", "生成", "创建", "响应", "适配", "注意", "备注", "说明")
_NAV_META_CONTAINS = (
    "要求", "居中", "显示", "窗口", "标签", "新开", "跳转", "样式", "配色", "颜色", "字体", "响应式",
    "自动", "轮播", "表单", "版权", "页脚", "模板", "生成", "制作", "创建", "采用", "风格", "主题",
    "主色", "布局", "包含", "包括", "需要", "支持", "点击", "悬停", "动画", "交互", "按钮", "输入框",
    "滚动", "三栏", "两栏", "左侧", "右侧", "中间", "底部", "头部", "整体", "绿色", "白色", "橙色",
    "蓝色", "红色", "紫色", "黄色", "黑色", "灰色", "导航栏", "导航条", "导航菜单", "主导航",
    "顶部导航", "菜单栏", "实现", "展示", "体现", "突出", "响应", "自适应", "快速查询", "订阅",
)
_NAV_META_EXACT = {
    "导航", "菜单", "栏目", "页面", "网站", "要求", "居中", "显示", "设计", "制作", "生成", "模板",
    "版权", "页脚", "轮播", "表单", "订阅", "按钮", "输入框", "新窗口", "新标签", "绿色", "白色",
    "橙色", "蓝色", "红色", "紫色", "配色", "风格", "布局", "整体", "等", "三栏内容", "快速查询",
}
_NAV_ALLOW = {
    "产品展示", "案例展示", "成果展示", "项目展示", "作品展示", "品牌展示", "服务展示",
}
_KNOWN_NAV = [
    "网站首页", "首页", "关于我们", "关于集团", "关于公司", "公司简介", "企业概况", "集团概况",
    "走进我们", "企业文化", "新闻中心", "新闻资讯", "公司新闻", "新闻动态", "行业动态", "产品中心",
    "产品展示", "产品服务", "业务范围", "解决方案", "服务网络", "服务指南", "客户服务", "旅客中心", "会员中心",
    "出行咨询", "联系我们", "人才招聘", "商务合作", "在线留言", "帮助中心", "网站地图", "下载中心",
    "案例展示", "合作伙伴", "社会责任", "投资者关系", "加入我们", "招贤纳士", "服务支持", "客户中心",
    "在售车源", "我要卖车", "购车指南", "二手车资讯", "卖车估价", "车源中心", "置换服务",
]


def _clean_nav_token(token):
    t = token.strip()
    t = t.strip(" \t\u3000“”\"'‘’「」『』《》〈〉()（）【】[]<>。，、；：!?…·—–-|/")
    if re.search(r"[：:]", t):
        t = re.split(r"[：:]", t)[-1].strip()
    t = re.sub(r"^(?:导航栏|导航条|导航菜单|主导航|顶部导航|网站导航|菜单栏|包含|包括|含有|设有|依次为|依次是|分别是|分为|如下)\s*", "", t)
    t = re.sub(r"[（(][^（）()]{0,24}[）)]\s*$", "", t).strip()
    t = re.sub(r"^[（(][^（）()]{0,24}[）)]\s*", "", t).strip()
    if "等" in t[2:]:
        t = re.sub(r"等[^、，,。；;]{0,12}$", "", t).strip()
    t = re.sub(r"^(?:以及|并且|同时)\s*", "", t).strip()
    t = t.strip(" \t\u3000“”\"'‘’「」『』《》〈〉()（）【】[]<>。，、；：!?…·—–-|/")
    return t


def _nav_token_ok(token):
    if not token or token in _NAV_META_EXACT:
        return False
    if token in _NAV_ALLOW:
        return True
    if len(token) < 2:
        return False
    max_len = 14 if re.fullmatch(r"[A-Za-z0-9 &.'-]+", token) else 10
    if len(token) > max_len:
        return False
    if not re.search(r"[\u4e00-\u9fffA-Za-z]", token):
        return False
    if re.search(r"[\s:：。，、；;!?！？<>\"“”{}|/\\]", token):
        return False
    if any(word in token for word in _NAV_META_CONTAINS):
        return False
    if re.search(r"(?:共|约)?\d+\s*(?:项|个|条|页|张|套)", token):
        return False
    if token.startswith(("http", "www.")):
        return False
    return True


def _scan_known_nav(raw, brand):
    labels = list(_KNOWN_NAV)
    if brand and len(brand) >= 2:
        labels.extend([
            "关于" + brand[:2], brand[:2] + "资讯", brand[:2] + "新闻",
            brand + "资讯", brand + "新闻", brand + "商城",
        ])
    labels = sorted(set(labels), key=lambda item: (-len(item), item))
    pattern = re.compile("|".join(re.escape(item) for item in labels))
    found = []
    visited = set()
    pos = 0
    while pos < len(raw):
        m = pattern.search(raw, pos)
        if not m:
            break
        label = m.group(0)
        if label not in visited:
            visited.add(label)
            found.append(label)
        pos = m.end()
    return found


def _parse_nav(topic, brand, profile=None):
    text = topic if isinstance(topic, str) else ""
    labels = re.search(r'导航(?:项|栏|菜单)?(?:为)?[：:]\s*([^。；\n]+)',text)
    if labels:
        items = [v.strip() for v in re.split('[、，,|]',labels[1]) if v.strip()]
        if len(items)>=2 and all(len(v)<=16 for v in items):
            return items
    if profile:
        default_nav = list(profile.get("nav") or _FALLBACK_NAV)
    elif _is_usedcar(text + " " + (brand or "")):
        default_nav = list(_USEDCAR_NAV)
    else:
        default_nav = list(_FALLBACK_NAV)
    if not text.strip():
        return default_nav
    best_items = None
    best_score = None
    for keyword in _NAV_KEYWORD_RE.finditer(text):
        before = text[:keyword.start()].rstrip()
        tail = text[keyword.end():]
        after = tail.lstrip()
        # 关键字若出现在枚举列表中（如“LOGO、导航栏、新闻栏、内容栏”），跳过，避免误把
        # 结构清单当成导航项；同时兼容“导航栏，包含：……”这类逗号后紧跟引导语的写法。
        if before.endswith(("、", "/", "|", "｜")):
            continue
        if after.startswith(("、", "/", "|", "｜")):
            continue
        if after.startswith(("，", ",")) and not re.match(r"[，,]\s*(?:包含|包括|依次|分别|设为|为|是|有|：|:)", after):
            continue
        end_match = re.search(r"[。；;！!？?\n\r]", tail)
        seg = tail[:end_match.start()] if end_match else tail
        seg = seg[:220].strip()
        if not seg:
            continue
        # 以第一个顿号（或斜杠）之前的文本判断列表引导语；没有顿号时再参考逗号/空白
        strong_sep = re.search(r"[、/|｜]", seg)
        if strong_sep:
            prefix = seg[:strong_sep.start()]
        else:
            weak_sep = re.search(r"[,，\s]", seg)
            prefix = seg[:weak_sep.start()] if weak_sep else seg
        markers = list(_NAV_INTRO_RE.finditer(prefix))
        start = max((m.end() for m in markers), default=0)
        raw = seg[start:].strip()
        if not raw:
            continue

        if re.search(r"[\u4e00-\u9fff]", raw):
            parts = re.split(r"[、,，/|｜;；\s]+", raw)
        else:
            parts = re.split(r"[、,，/|｜;；]+", raw)
            if len(parts) == 1 and len(parts[0].split()) > 1:
                parts = parts[0].split()

        items = []
        for part in parts:
            raw_token = part.strip()
            if not raw_token:
                continue
            if raw_token.startswith(_NAV_STOP_START):
                break
            if len(raw_token) > 4 and raw_token.startswith(_NAV_WEAK_START):
                break
            token = _clean_nav_token(raw_token)
            if _nav_token_ok(token) and token not in items:
                items.append(token)
                if len(items) >= 10:
                    break
        if len(items) < 2:
            known = _scan_known_nav(raw, brand)
            items = []
            for token in known:
                token = _clean_nav_token(token)
                if _nav_token_ok(token) and token not in items:
                    items.append(token)
                if len(items) >= 10:
                    break
        if 2 <= len(items) <= 10:
            score = (len(items), 1 if markers else 0, -keyword.start())
            if best_score is None or score > best_score:
                best_score = score
                best_items = items
    if best_items:
        return list(best_items)
    return default_nav


_NEW_WINDOW_RE = re.compile(r"新窗口|新标签|新页面|新选项卡|新开窗口|另开(?:一个)?(?:窗口|标签|页面)?|_blank|\bblank\b", re.I)


def _wants_new_window(topic):
    """判断需求是否要求“出行咨询”在新窗口打开。"""
    text = topic if isinstance(topic, str) else ""
    if not text:
        return False
    for m in re.finditer("出行咨询", text):
        window = text[max(0, m.start() - 26):min(len(text), m.end() + 34)]
        if _NEW_WINDOW_RE.search(window):
            return True
    if re.search(r"(?:导航|菜单|链接)[^。；;\n]{0,18}(?:新窗口|新标签|新页面|新选项卡|_blank)", text, re.I):
        return True
    return False


# ---------------------------------------------------------------------------
# 图片清单处理与选图
# ---------------------------------------------------------------------------

def _to_int(value):
    try:
        if isinstance(value, bool):
            return 0
        if isinstance(value, (int, float)):
            number = int(value)
        elif isinstance(value, str):
            number = int(float(value.strip()))
        else:
            return 0
    except (TypeError, ValueError, OverflowError):
        return 0
    return number if number > 0 else 0


def _normalize_assets(assets):
    result = []
    seen = set()
    if not assets or isinstance(assets, (str, bytes, dict)):
        return result
    try:
        iterator = iter(assets)
    except TypeError:
        return result
    for item in iterator:
        try:
            if not isinstance(item, dict):
                continue
            raw_path = item.get("path")
            if not isinstance(raw_path, str) or not raw_path.strip():
                continue
            if any(ord(ch) < 32 for ch in raw_path):
                continue
            if re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*:", raw_path) or raw_path.startswith(("//", "/", "\\")):
                continue
            normalized = raw_path.replace("\\", "/")
            basename = normalized.rsplit("/", 1)[-1]
            if not basename or "." not in basename:
                continue
            stem, ext = basename.rsplit(".", 1)
            ext = ext.lower()
            if ext not in _IMAGE_EXTS or not stem.strip():
                continue
            if raw_path in seen:
                continue
            seen.add(raw_path)
            width = _to_int(item.get("w"))
            height = _to_int(item.get("h"))
            size = _to_int(item.get("bytes"))
            lower_stem = stem.lower()
            lower_base = basename.lower()
            result.append({
                "path": raw_path,
                "basename": basename,
                "stem": stem,
                "ext": ext,
                "w": width,
                "h": height,
                "bytes": size,
                "area": width * height if width and height else 0,
                "is_logo": ("logo" in lower_base) or any(key in lower_base for key in ("标志", "标识")),
                "is_banner": any(key in lower_stem for key in ("banner", "hero", "slide", "carousel", "slider", "轮播", "横幅")),
            })
        except Exception:
            continue
    return result


_REFERENCE_IMAGE_WORDS = ("样稿", "效果图", "参考图", "样图", "示意图", "预览图", "题目要求", "题目截图", "参考效果")


def _is_reference_asset(asset, brand):
    """题目效果图/参考图不参与页面配图，避免把整张参考截图贴进网站。"""
    path = asset.get("path","").replace("\\","/").lower()
    stem = (asset.get("stem") or path.split("/")[-1].rsplit(".",1)[0]).strip().lower()
    if re.search(r'(?:^|/)(?:ref(?:erence)?s?|mockups?|screenshots?|参考图|效果图|样稿)(?:[/_. -]|$)',path):
        return True
    if not stem:
        return False
    if any(word in stem for word in _REFERENCE_IMAGE_WORDS):
        return True
    if brand and brand != _FALLBACK_BRAND and stem == brand.strip().lower():
        return True
    return False


# 模块级去重变量仅用于类型检查占位；实际去重局部管理
def _pick_logo(assets):
    logos = [a for a in assets if a["is_logo"]]

    def rank(asset):
        stem = asset["stem"].lower()
        if stem == "logo-mark":
            return (0, 0, asset["path"])
        if stem == "logo":
            return (1, 0, asset["path"])
        if "logo-mark" in stem:
            return (2, 0, asset["path"])
        return (3, 0, asset["path"])

    if not logos:
        return None
    logos.sort(key=rank)
    return logos[0]


def _pick_hero(assets):
    pool = [a for a in assets if not a["is_logo"]]

    def desc_key(asset):
        return (-asset["area"], -asset["w"], -asset["bytes"], asset["path"])

    chosen = sorted([a for a in pool if a["is_banner"]], key=desc_key)[:3]
    if not chosen:
        used = {a["path"] for a in chosen}
        landscapes = [
            a for a in pool
            if a["path"] not in used and not a["is_banner"] and a["w"] > 0 and a["h"] > 0 and a["w"] > a["h"]
        ]
        landscapes.sort(key=desc_key)
        chosen.extend(landscapes[:3 - len(chosen)])
    slides = [{"image": asset} for asset in chosen]
    while len(slides) < 3:
        slides.append({"image": None})
    return slides


def _pick_promos(assets, hero_assets):
    hero_paths = {a["path"] for a in hero_assets if a}
    remaining = [
        a for a in assets
        if not a["is_logo"] and not a["is_banner"] and a["path"] not in hero_paths
    ]
    count = 4 if len(remaining) < 4 else min(6, len(remaining))
    return remaining[:count], count


# ---------------------------------------------------------------------------
# HTML 片段辅助
# ---------------------------------------------------------------------------

def _esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def _compact_css(css):
    """去掉 CSS 的行首缩进与空行，保留中文分区注释，压缩输出体积。"""
    return "".join(line.strip() for line in css.splitlines() if line.strip())


def _compact_js(script):
    """去掉 JS 注释、行首缩进与空行；脚本内不含依赖换行的语句。"""
    text = re.sub(r"/\*.*?\*/", "", script, flags=re.S)
    return "".join(line.strip() for line in text.splitlines() if line.strip())


def _img_tag(asset, alt, cls=""):
    attrs = [f'src="{_esc(asset["path"])}"', f'alt="{_esc(alt)}"']
    if cls:
        attrs.append(f'class="{_esc(cls)}"')
    return "<img " + " ".join(attrs) + ">"


def _emblem_svg(cls, label=None):
    if label:
        aria = f' role="img" aria-label="{_esc(label)}"'
    else:
        aria = ' aria-hidden="true"'
    return (
        f'<svg class="{_esc(cls)}" viewBox="0 0 64 64"{aria}>'
        '<rect width="64" height="64" rx="16" fill="#0b7a52"></rect>'
        '<path d="M13 41 27 22l8.5 11.5L41 27l10 14Z" fill="#ffffff" opacity=".93"></path>'
        '<circle cx="46" cy="18" r="5" fill="#f4a126"></circle>'
        '<path d="M14 48h36" stroke="#f4a126" stroke-width="3" stroke-linecap="round" opacity=".95"></path>'
        '</svg>'
    )


def _logo_header(logo, brand):
    if logo:
        return _img_tag(logo, f"{brand}标识", "brand-logo")
    return _emblem_svg("brand-svg", f"{brand}标识")


def _logo_footer(logo, brand):
    if logo:
        return f'<span class="footer-logo-box">{_img_tag(logo, f"{brand}标识", "footer-logo")}</span>'
    return f'<span class="footer-logo-box">{_emblem_svg("brand-svg footer-svg", None)}</span>'


def _nav_link(label, index, model_exists, new_window, footer=False, rules=None):
    href = "#"
    extra = ""
    if label == "首页":
        href = "#"
    elif label == "出行咨询":
        href = "model.html" if model_exists else "#"
        if new_window:
            extra = ' target="_blank" rel="noopener"'
    elif label == "旅客中心":
        href = "model.html" if model_exists else ""
    elif label == "会员中心" and model_exists:
        href = "model.html"
    elif label in ("二手车资讯", "二手车咨询", "汽车资讯") and model_exists:
        href = "model.html"
    elif label == "联系我们" and model_exists:
        href = "model.html"
        extra = ' target="_blank" rel="noopener"'
    if rules and label in rules:
        href, extra = rules[label]
    attrs = []
    if index == 0 and not footer:
        attrs.append('class="is-active"')
    attrs.append(f'href="{_esc(href)}"')
    if extra:
        attrs.append(extra.strip())
    if index == 0 and not footer:
        attrs.append('aria-current="page"')
    return "<a " + " ".join(attrs) + ">" + _esc(label) + "</a>"


# ---------------------------------------------------------------------------
# 样式与脚本（全部内联，无远程资源）
# ---------------------------------------------------------------------------

_CSS = r"""
:root{--green:#0b7a52;--green-dark:#073f2e;--green-soft:#eaf5ef;--orange:#f4a126;--purple:#7b3db9;--ink:#172b23;--muted:#63756c;--bg:#f1f5f3;--shadow:0 16px 40px rgba(8,54,38,.10)}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",Arial,sans-serif;color:var(--ink);background:var(--bg);font-size:14px;line-height:1.7}
img{display:block;max-width:100%}
a{color:inherit;text-decoration:none;transition:color .22s,background-color .22s,border-color .22s,box-shadow .22s,transform .22s}
ul{list-style:none}
button,input,select{font:inherit}
button{cursor:pointer}
[hidden]{display:none !important}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
.container{width:100%;max-width:1232px;margin:0 auto;padding-left:24px;padding-right:24px}
a:focus-visible,button:focus-visible{outline:2px solid var(--purple);outline-offset:2px}
/* 页头 */
.site-header{position:relative;z-index:30;background:#fff;border-bottom:1px solid #e9f0ec}
.header-inner{position:relative;display:flex;align-items:center;justify-content:center;min-height:118px;padding-top:14px;padding-bottom:14px}
.brand{display:flex;align-items:center;gap:14px;min-width:0;max-width:calc(100% - 320px)}
.brand-logo{height:64px;width:auto;max-width:190px;object-fit:contain;border-radius:14px;flex:none}
.brand-svg{width:64px;height:64px;flex:none}
.brand-text{min-width:0}
.brand-text strong{display:block;font-size:clamp(24px,2.8vw,34px);line-height:1.15;font-weight:800;letter-spacing:2.5px;color:var(--green-dark);word-break:break-word}
.header-tools{position:absolute;right:24px;top:50%;transform:translateY(-50%);display:flex;flex-direction:column;align-items:flex-end;gap:5px;width:min(280px,32%)}
.header-search{display:flex;align-items:center;width:100%;height:44px;padding:4px 4px 4px 16px;background:#f5f9f7;border:1px solid #e0eae5;border-radius:24px}
.header-search:focus-within{background:#fff;border-color:#9fc9b5;box-shadow:0 0 0 4px rgba(11,122,82,.08)}
.header-search input{flex:1;min-width:0;border:0;outline:0;background:transparent;font-size:13px;color:var(--ink)}
.header-search button{flex:none;height:34px;padding:0 16px;border:0;border-radius:18px;background:linear-gradient(135deg,var(--green),#0f9466);color:#fff;font-size:13px;font-weight:700}
.search-tip{font-size:11.5px;line-height:1.45;color:#9a6a12;text-align:right}
.main-nav{background:#f7faf8;border-top:1px solid #eef3f0;border-bottom:1px solid #e4ece8}
.nav-list{display:flex;justify-content:center;width:100%;max-width:1120px;margin:0 auto;padding:0 8px}
.nav-list li{flex:1 1 0;min-width:0}
.nav-list a{position:relative;display:flex;align-items:center;justify-content:center;height:54px;font-size:15.5px;color:#293f35;letter-spacing:.4px;white-space:nowrap}
.nav-list a.is-active{color:var(--green);font-weight:700}
.nav-list a.is-active::after{content:"";position:absolute;left:50%;bottom:0;width:28px;height:3px;border-radius:3px 3px 0 0;background:var(--orange);transform:translateX(-50%)}
.main-nav a:hover,.main-nav a.is-active:hover{color:#7b3db9}
/* 轮播图 */
.hero{position:relative;overflow:hidden;aspect-ratio:1232/520;min-height:280px;border-radius:0 0 18px 18px;background:#073f2e;box-shadow:0 20px 44px rgba(6,48,34,.16)}
.hero-slide{position:absolute;inset:0;opacity:0;visibility:hidden;transition:opacity .7s,visibility .7s;background:#073f2e}
.hero-slide.is-active{opacity:1;visibility:visible;z-index:1}
.hero-slide img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.hero-shade{position:absolute;inset:0;background:linear-gradient(90deg,rgba(4,35,26,.74),rgba(4,35,26,.28) 50%,rgba(4,35,26,.05)),linear-gradient(180deg,rgba(4,35,26,0) 42%,rgba(4,35,26,.56))}
.hero-slide.is-gradient{background:radial-gradient(circle at 82% 22%,rgba(255,255,255,.16),transparent 42%),linear-gradient(120deg,#062f24,#0a5f45 54%,#0f8a63)}
.hero-copy{position:absolute;left:44px;bottom:42px;z-index:3;max-width:600px;color:#fff;text-shadow:0 2px 18px rgba(0,0,0,.28)}
.hero-eyebrow{display:inline-block;margin-bottom:10px;color:#ffd27a;font-size:12px;font-weight:700;letter-spacing:2.2px}
.hero-copy h2{font-size:40px;line-height:1.2;font-weight:800;letter-spacing:1.2px}
.hero-copy p{margin-top:10px;font-size:14.5px;line-height:1.7;color:rgba(255,255,255,.88)}
.hero-cta{display:inline-flex;align-items:center;gap:8px;margin-top:18px;padding:10px 22px;border-radius:26px;background:linear-gradient(135deg,#ffc45d,#f4a126);color:#173326;font-size:13.5px;font-weight:800;letter-spacing:.6px;box-shadow:0 10px 22px rgba(0,0,0,.20)}
.hero-cta::after{content:"→"}
.hero-cta:hover{background:#fff;color:var(--green-dark)}
.hero-arrow{position:absolute;top:50%;z-index:6;width:44px;height:64px;margin-top:-32px;display:flex;align-items:center;justify-content:center;border:0;border-radius:10px;background:rgba(5,38,28,.32);color:#fff;font-size:30px;line-height:1;opacity:.82}
.hero-arrow.prev{left:18px}
.hero-arrow.next{right:18px}
.hero-dots{position:absolute;right:26px;top:22px;z-index:7;display:flex;gap:8px}
.hero-dot{width:9px;height:9px;padding:0;border:0;border-radius:50%;background:rgba(255,255,255,.6)}
.hero-dot.is-active{width:26px;border-radius:5px;background:#ffc45d}
.hero-pause{position:absolute;right:24px;bottom:20px;z-index:7;height:32px;padding:0 14px;border:1px solid rgba(255,255,255,.34);border-radius:18px;background:rgba(5,38,28,.34);color:#fff;font-size:12px}
.hero-pause[aria-pressed="true"]{background:rgba(244,161,38,.94);border-color:transparent;color:#173326;font-weight:700}
/* 快速查询 */
.quickbar{margin-top:22px;padding:18px 24px;background:#fff;border:1px solid #e6eee9;border-top:3px solid var(--orange);border-radius:14px;box-shadow:var(--shadow);display:grid;grid-template-columns:minmax(200px,.72fr) minmax(0,1.28fr);gap:14px 26px;align-items:center}
.quick-head{display:flex;align-items:center;gap:12px;min-width:0}
.qb-icon{flex:none;width:42px;height:42px;border-radius:12px;display:flex;align-items:center;justify-content:center;background:var(--green-soft);color:var(--green);font-size:22px;font-weight:700;line-height:1}
.quick-head b{display:block;font-size:16px;color:var(--green-dark);line-height:1.35}
.quick-form{display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) auto;gap:12px;align-items:end}
.field{display:block;min-width:0}
.field>span{display:block;margin-bottom:5px;font-size:11.5px;color:var(--muted)}
.field select,.field input{width:100%;height:42px;padding:0 11px;border:1px solid #dfe9e4;border-radius:8px;background:#f8faf9;color:#20362b;outline:none;font-size:13.5px}
.field select:focus,.field input:focus{border-color:#8fc3ab;background:#fff;box-shadow:0 0 0 3px rgba(11,122,82,.08)}
.quick-submit{height:42px;padding:0 22px;border:0;border-radius:8px;background:linear-gradient(135deg,var(--green),#0f9466);color:#fff;font-size:14px;font-weight:800;letter-spacing:.8px;box-shadow:0 8px 18px rgba(11,122,82,.20);white-space:nowrap}
.form-status{font-size:12px;line-height:1.65;color:var(--muted)}
.form-status.is-ok{color:var(--green)}
.form-status.is-error{color:#b8432f}
.quickbar .form-status{grid-column:1/-1;margin-top:-2px}
/* 三栏内容 */
.portal{background:#fff;border-top:1px solid #e8efeb;border-bottom:1px solid #e8efeb;padding:48px 0 40px;margin-top:36px}
.portal-grid{display:grid;grid-template-columns:minmax(0,.82fr) minmax(0,1.08fr) minmax(0,1.28fr);gap:40px;align-items:start}
.col{min-width:0}
.col-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding-bottom:12px;margin-bottom:14px;border-bottom:2px solid #eef3f0}
.col-head h2{display:flex;align-items:center;gap:9px;font-size:22px;line-height:1.3;font-weight:800;color:#15291f}
.col-head h2::before{content:"";flex:none;width:5px;height:21px;border-radius:4px;background:var(--green)}
.col-tag{font-size:11px;font-weight:700;color:#91a198;padding:2px 8px;border:1px solid #e4ede8;border-radius:20px;background:#f7faf8;white-space:nowrap}
.roll-window{position:relative;height:456px;overflow:hidden}
.roll-track{animation:rollUp 26s linear infinite;will-change:transform}
.roll-window:hover .roll-track,.roll-window:focus-within .roll-track{animation-play-state:paused}
.roll-list li{border-bottom:1px dashed #e6eeea}
.roll-list a{display:flex;align-items:center;justify-content:space-between;gap:12px;height:58px;padding:0 4px;font-size:16.5px;color:#21372c}
.roll-list a::after{content:"›";font-family:Arial,sans-serif;font-size:22px;line-height:1;color:#b7c6bd}
.roll-list a:hover{color:var(--purple)}
@keyframes rollUp{to{transform:translateY(-50%)}}
.promo-list{display:flex;flex-direction:column;gap:10px}
.promo-card{display:flex;align-items:center;gap:13px;padding:9px;background:#fbfdfc;border:1px solid #eaf0ed;border-radius:12px;transition:border-color .22s,box-shadow .22s,transform .22s}
.promo-card:hover{border-color:#cfe3d8;background:#fff;box-shadow:0 10px 24px rgba(9,54,38,.08);transform:translateY(-2px)}
.promo-thumb{position:relative;flex:none;width:88px;height:66px;border-radius:9px;overflow:hidden;background:#eaf2ed;display:flex;align-items:center;justify-content:center}
.promo-thumb img{width:100%;height:100%;object-fit:cover}
.promo-thumb.is-ph{background:linear-gradient(135deg,#0b7a52,#12956a)}
.promo-thumb.is-ph span{font-size:26px;font-weight:800;color:rgba(255,255,255,.92)}
.promo-info{min-width:0}
.promo-info h3{margin-bottom:3px;font-size:15px;line-height:1.4;font-weight:800;color:#1b3125}
.promo-info p{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:12px;line-height:1.6;color:var(--muted)}
.news-list li{border-bottom:1px dashed #e6eeea}
.news-item{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;padding:13px 2px}
.news-main{min-width:0}
.news-item h3{position:relative;padding-left:16px;font-size:15.5px;line-height:1.45;font-weight:800;color:#1b3125}
.news-item h3::before{content:"";position:absolute;left:0;top:8px;width:6px;height:6px;border-radius:50%;background:var(--orange)}
.news-item p{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;margin:4px 0 0 16px;font-size:12.5px;line-height:1.65;color:var(--muted)}
.news-item time{flex:none;margin-top:2px;font-size:11.5px;color:#899b91;white-space:nowrap}
.news-item:hover h3{color:var(--purple)}
/* 订阅 */
.subscribe{position:relative;overflow:hidden;display:flex;align-items:center;justify-content:space-between;gap:22px 30px;flex-wrap:wrap;margin-top:44px;padding:28px 32px;border:1px solid #e0ede6;border-radius:18px;background:linear-gradient(115deg,#eaf5ef,#f6faf8 52%,#fff5e6)}
.subscribe-copy{min-width:220px}
.subscribe-copy h2{font-size:23px;line-height:1.35;font-weight:800;color:var(--green-dark)}
.subscribe-copy p{margin-top:5px;font-size:12.5px;color:var(--muted)}
.subscribe-form{display:flex;flex-wrap:wrap;align-items:center;justify-content:flex-end;gap:10px;flex:1 1 560px;max-width:780px}
.subscribe-form input[type="email"]{flex:1 1 190px;min-width:170px;height:44px;padding:0 14px;border:1px solid #d7e5dd;border-radius:9px;background:#fff;color:#20362b;outline:none;font-size:13px}
.subscribe-form select{flex:0 1 118px;min-width:104px;height:44px;padding:0 8px;border:1px solid #d7e5dd;border-radius:9px;background:#fff;color:#20362b;font-size:13px;outline:none}
.subscribe-form input[type="email"]:focus,.subscribe-form select:focus{border-color:#8fc3ab;box-shadow:0 0 0 3px rgba(11,122,82,.08)}
.subscribe-form button{flex:none;height:44px;padding:0 22px;border:0;border-radius:9px;background:linear-gradient(135deg,#f7b24a,#ee9718);color:#183024;font-size:13.5px;font-weight:800}
.consent{flex:1 1 100%;display:flex;align-items:flex-start;justify-content:flex-end;gap:6px;font-size:11.5px;line-height:1.6;color:#72847b;cursor:pointer}
.consent input{margin-top:3px;accent-color:var(--green);width:14px;height:14px;flex:none}
.consent a{color:var(--green);text-decoration:underline}
.subscribe-status{flex:1 1 100%;text-align:right}
/* 页脚 */
.site-footer{position:relative;overflow:hidden;background:linear-gradient(120deg,#052f23,#0a5d41 56%,#0b7a52);color:#fff}
.footer-main{display:flex;align-items:center;justify-content:space-between;gap:22px 36px;flex-wrap:wrap;padding-top:34px;padding-bottom:26px}
.footer-brand{display:flex;align-items:center;gap:13px;min-width:0}
.footer-logo-box{display:flex;align-items:center;justify-content:center;flex:none;height:60px;min-width:60px;max-width:190px;padding:6px 8px;border-radius:14px;background:#fff}
.footer-logo{height:46px;width:auto;max-width:170px;object-fit:contain}
.footer-svg{width:46px;height:46px}
.footer-brand b{display:block;font-size:22px;line-height:1.2;letter-spacing:2px}
.footer-brand span{display:block;margin-top:3px;font-size:11px;letter-spacing:1.8px;color:#a8d9c2}
.footer-nav{display:flex;flex-wrap:wrap;gap:8px 22px;font-size:12.5px;color:#c7e4d6}
.footer-nav a:hover{color:#ffd27a}
.copyright{padding:16px 0 22px;border-top:1px solid rgba(255,255,255,.13);text-align:center}
.copyright-line{font-size:12.5px;line-height:1.9;color:#d5eee2}
.footer-note{margin-top:3px;font-size:11.5px;line-height:1.8;color:#a3c8b7}
/* 响应式 */
@media (max-width:1100px){
.header-inner{flex-direction:column;gap:12px;min-height:auto;padding-top:18px;padding-bottom:18px}
.header-tools{position:static;transform:none;width:min(420px,100%);align-items:center}
.brand{max-width:100%}
}
@media (max-width:1080px){
.portal{padding:40px 0 34px;margin-top:28px}
.portal-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:32px}
.col-news{grid-column:1/-1}
.news-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:30px}
.subscribe{margin-top:36px}
.quickbar{grid-template-columns:1fr;gap:14px}
}
@media (max-width:760px){
.container{padding-left:16px;padding-right:16px}
.brand-logo{height:56px;max-width:160px}
.brand-svg{width:56px;height:56px}
.nav-list{flex-wrap:wrap;justify-content:center;max-width:560px;padding:4px 8px}
.nav-list li{flex:0 0 25%}
.nav-list a{height:42px;font-size:13.5px;padding:0 4px}
.nav-list a.is-active::after{bottom:2px;width:22px}
.hero{aspect-ratio:auto;height:auto;min-height:300px;border-radius:0 0 14px 14px}
.hero-copy{left:20px;right:20px;bottom:52px;max-width:none}
.hero-copy h2{font-size:25px;letter-spacing:.4px}
.hero-copy p{font-size:12.5px;margin-top:6px;line-height:1.6;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.hero-eyebrow{font-size:10px;letter-spacing:1.5px;margin-bottom:7px}
.hero-cta{margin-top:11px;padding:8px 16px;font-size:12px}
.hero-arrow{width:34px;height:48px;margin-top:-24px;font-size:24px}
.hero-arrow.prev{left:8px}
.hero-arrow.next{right:8px}
.hero-dots{right:14px;top:12px;gap:6px}
.hero-dot{width:7px;height:7px}
.hero-dot.is-active{width:20px}
.hero-pause{right:12px;bottom:10px;height:28px;padding:0 10px;font-size:11px}
.quickbar{padding:16px;margin-top:16px}
.quick-form{grid-template-columns:1fr 1fr;gap:10px}
.quick-submit{grid-column:1/-1}
.portal-grid{grid-template-columns:1fr;gap:34px}
.col-news{grid-column:auto}
.news-list{display:block}
.roll-window{height:400px}
.col-head h2{font-size:20px}
.subscribe{align-items:flex-start;flex-direction:column;padding:22px 18px;gap:16px}
.subscribe-form{width:100%;justify-content:flex-start;max-width:none;flex-basis:auto}
.consent,.subscribe-status{justify-content:flex-start;text-align:left}
.subscribe-copy h2{font-size:20px}
.footer-main{padding-top:28px;padding-bottom:20px}
}
@media (max-width:560px){
.subscribe-form{flex-direction:column;align-items:stretch}
.subscribe-form input[type="email"],.subscribe-form select,.subscribe-form button{flex:1 1 100%;width:100%}
.quick-form{grid-template-columns:1fr}
.promo-thumb{width:78px;height:62px}
.hero-copy{left:16px;right:16px}
.hero-copy h2{font-size:23px}
.footer-nav{gap:8px 16px}
}
@media (prefers-reduced-motion:reduce){
*,*::before,*::after{animation-duration:.01ms !important;animation-iteration-count:1 !important;transition-duration:.01ms !important}
.roll-track{animation:none}
}
"""

_JS = r"""
(function () {
  'use strict';
  var reduce = false;
  try { reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (e) { reduce = false; }
  var byId = function (id) { return document.getElementById(id); };

  /* 轮播图：自动播放、左右切换、圆点、暂停/继续、键盘与减少动态效果 */
  var hero = byId('hero');
  if (hero) {
    var slides = [].slice.call(hero.querySelectorAll('.hero-slide'));
    var dots = [].slice.call(hero.querySelectorAll('.hero-dot'));
    var prevBtn = byId('heroPrev'), nextBtn = byId('heroNext'), pauseBtn = byId('heroPause');
    var current = 0, playing = !reduce, timer = null, DURATION = 5500;
    var show = function (n) {
      if (!slides.length) return;
      current = (n + slides.length) % slides.length;
      for (var i = 0; i < slides.length; i++) {
        var on = i === current;
        slides[i].classList.toggle('is-active', on);
        slides[i].setAttribute('aria-hidden', on ? 'false' : 'true');
        if (dots[i]) { dots[i].classList.toggle('is-active', on); dots[i].setAttribute('aria-pressed', on ? 'true' : 'false'); }
      }
    };
    var stop = function () { if (timer) { window.clearInterval(timer); timer = null; } };
    var start = function () { stop(); if (!playing || slides.length < 2) return; timer = window.setInterval(function () { show(current + 1); }, DURATION); };
    var setPlaying = function (v) {
      playing = !!v;
      if (pauseBtn) { pauseBtn.setAttribute('aria-pressed', playing ? 'false' : 'true'); pauseBtn.textContent = playing ? '暂停轮播' : '播放轮播'; }
      if (playing) start(); else stop();
    };
    var go = function (n) { show(n); if (playing) start(); };
    if (prevBtn) prevBtn.addEventListener('click', function () { go(current - 1); });
    if (nextBtn) nextBtn.addEventListener('click', function () { go(current + 1); });
    if (pauseBtn) pauseBtn.addEventListener('click', function () { setPlaying(!playing); });
    for (var k = 0; k < dots.length; k++) { (function (i) { dots[i].addEventListener('click', function () { go(i); }); })(k); }
    hero.addEventListener('mouseenter', stop);
    hero.addEventListener('mouseleave', function () { if (playing) start(); });
    document.addEventListener('keydown', function (e) {
      var t = e.target, tag = t && t.tagName ? t.tagName.toLowerCase() : '';
      if (tag === 'input' || tag === 'select' || tag === 'textarea' || (t && t.isContentEditable) || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key === 'ArrowLeft') go(current - 1); else if (e.key === 'ArrowRight') go(current + 1);
    });
    if (reduce) { if (pauseBtn) { pauseBtn.setAttribute('aria-pressed', 'true'); pauseBtn.textContent = '播放轮播'; } } else { start(); }
  }

  var setMessage = function (el, text, kind) {
    if (!el) return;
    el.textContent = text;
    el.classList.remove('is-ok', 'is-error');
    if (kind) el.classList.add(kind);
    el.hidden = false;
  };

  /* 站内搜索：没有 model.html 时阻止刷新并给出演示提示 */
  var searchForm = byId('headerSearchForm'), searchTip = byId('headerSearchTip'), searchInput = byId('headerSearch');
  if (searchForm && searchForm.getAttribute('data-model') === '0') {
    searchForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var q = searchInput ? searchInput.value.trim() : '';
      if (searchTip) { searchTip.textContent = q ? '演示模式：搜索「' + q + '」将在接入 model.html 后生效。' : '请输入要搜索的关键词。'; searchTip.hidden = false; }
      if (!q && searchInput) searchInput.focus();
    });
  }

  /* 快速查询：没有 model.html 时拦截提交并展示查询条件 */
  var queryForm = byId('queryForm');
  if (queryForm && queryForm.getAttribute('data-model') === '0') {
    queryForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var fromEl = byId('qFrom'), toEl = byId('qTo'), dateEl = byId('qDate'), statusEl = byId('queryStatus');
      var selects = [fromEl, toEl];
      var labels = [];
      var fieldLabels = queryForm.querySelectorAll('.field > span');
      for (var fi = 0; fi < fieldLabels.length; fi++) labels.push(fieldLabels[fi].textContent.trim());
      var values = [];
      for (var si = 0; si < selects.length; si++) values.push(selects[si] ? selects[si].value : '');
      if (!values[0] || !values[1]) { setMessage(statusEl, '请先完善查询条件后再查询。', 'is-error'); return; }
      var date = dateEl && dateEl.value ? dateEl.value : '日期待定';
      var parts = [];
      for (var pi = 0; pi < values.length; pi++) parts.push((labels[pi] || ('条件' + (pi + 1))) + '：' + values[pi]);
      parts.push((labels[2] || '日期') + '：' + date);
      setMessage(statusEl, '已收到查询条件：' + parts.join('，') + '（仅本地预览，未联网）。', 'is-ok');
    });
  }

  /* 订阅表单：纯前端校验与反馈，不发起网络请求 */
  var subscribeForm = byId('subscribeForm');
  if (subscribeForm) {
    subscribeForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var emailEl = byId('subEmail'), agreeEl = byId('subAgree'), statusEl = byId('subscribeStatus');
      var email = emailEl ? emailEl.value.trim() : '';
      if (!email) { setMessage(statusEl, '请先填写邮箱地址。', 'is-error'); if (emailEl) emailEl.focus(); return; }
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { setMessage(statusEl, '邮箱格式不正确，请检查后重试。', 'is-error'); if (emailEl) emailEl.focus(); return; }
      if (agreeEl && !agreeEl.checked) { setMessage(statusEl, '请勾选同意接收资讯后再订阅。', 'is-error'); agreeEl.focus(); return; }
      setMessage(statusEl, '已在本页记录订阅意向，尚未发送邮件：' + email + '。', 'is-ok');
      subscribeForm.reset();
    });
  }

  /* 页脚年份随当前年份更新 */
  var yearEl = byId('copyYear');
  if (yearEl) yearEl.textContent = String(new Date().getFullYear());
})();
"""

_CLASSIC_CSS = r"""
*{margin:0;padding:0;box-sizing:border-box}
:root{--c-blue:#1b6ca8;--c-blue-dark:#124c7a;--c-ink:#1f2937;--c-muted:#5b6776;--c-bg:#f3f5f7;--c-border:#e2e7ec;--c-red:#d92d20}
body{font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",Arial,sans-serif;background:var(--c-bg);color:var(--c-ink);font-size:14px;line-height:1.7}
a{color:inherit;text-decoration:none;transition:color .2s}
img{display:block;max-width:100%}
button,input{font:inherit}
.c-container{width:min(1180px,calc(100% - 32px));margin:0 auto}
.c-header{background:#fff;border-bottom:1px solid var(--c-border)}
.c-top{display:flex;align-items:center;justify-content:space-between;gap:18px;min-height:108px}
.c-logo{display:flex;align-items:center;gap:12px;min-width:0}
.c-logo-img{max-height:72px;max-width:360px;width:auto;object-fit:contain}
.c-logo-svg{width:64px;height:64px;border-radius:12px;flex:none}
.c-brand{font-size:32px;font-weight:800;letter-spacing:2px;color:#111827;white-space:nowrap}
.c-hotline{text-align:right;color:var(--c-muted);line-height:1.55;font-size:13px;flex:none}
.c-hotline-label{display:block;font-size:12px;letter-spacing:1.5px;color:#9aa3ad}
.c-hotline-num{font-size:22px;font-weight:700;color:var(--c-blue-dark);letter-spacing:.5px;white-space:nowrap}
.c-nav{border-top:1px solid #eef1f4;background:#fff}
.c-nav ul{display:flex;list-style:none;justify-content:center;margin:0 auto}
.c-nav li{flex:1 1 0;max-width:170px;text-align:center;border-left:1px solid #eef1f4;min-width:0}
.c-nav li:first-child{border-left:0}
.c-nav a{display:block;padding:14px 6px;font-size:15px;color:#2f3b48;white-space:nowrap}
.c-nav a:hover,.c-nav a:focus{color:var(--c-red);outline:0}
.c-banner{position:relative;overflow:hidden;margin:20px 0;background:#d8dde3}
.c-slides{position:relative;height:360px;background:#e3e7eb}
.c-slide{position:absolute;inset:0;opacity:0;transition:opacity .55s ease;pointer-events:none}
.c-slide.is-active{opacity:1;pointer-events:auto}
.c-slide img{width:100%;height:100%;object-fit:cover}
.c-slide-ph{display:flex;align-items:center;justify-content:center;height:100%;font-size:42px;font-weight:800;color:rgba(255,255,255,.8);background:linear-gradient(135deg,#48566a,#7b8797);letter-spacing:14px}
.c-arrow{position:absolute;top:50%;transform:translateY(-50%);width:38px;height:56px;border:0;background:rgba(0,0,0,.26);color:#fff;font-size:28px;line-height:1;cursor:pointer;z-index:2}
.c-arrow:hover,.c-arrow:focus{background:rgba(0,0,0,.48);outline:0}
.c-arrow.prev{left:0}
.c-arrow.next{right:0}
.c-dots{position:absolute;right:16px;bottom:14px;display:flex;gap:7px;z-index:2}
.c-dot{width:9px;height:9px;border-radius:50%;border:0;background:rgba(255,255,255,.58);cursor:pointer;padding:0}
.c-dot.is-active{width:20px;border-radius:5px;background:#fff}
.c-columns{display:grid;grid-template-columns:1fr 1.65fr 1fr;gap:18px;align-items:start;margin:24px 0 26px}
.c-col{background:#fff;border:1px solid var(--c-border);padding:16px;min-width:0}
.c-col-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;border-bottom:1px solid var(--c-border);padding-bottom:10px;margin-bottom:12px}
.c-col-head h2{font-size:17px;color:var(--c-blue-dark);letter-spacing:1px;font-weight:800}
.c-col-head a{font-size:11px;color:#98a2ae;white-space:nowrap}
.c-col-head a:hover{color:var(--c-blue)}
.c-about-body{display:flex;gap:12px;align-items:flex-start}
.c-about-img{flex:none;width:44%;max-width:180px;aspect-ratio:200/108;object-fit:cover;border:1px solid #e8edf2;background:#edf2f7}
.c-about-ph{flex:none;width:44%;max-width:180px;aspect-ratio:200/108;display:flex;align-items:center;justify-content:center;background:#edf2f7;color:#8a98a8;font-size:12px;text-align:center;padding:6px}
.c-about-text{font-size:12.5px;color:#4b5563;line-height:1.9;text-align:justify;min-width:0}
.c-detail{display:inline-block;margin-top:8px;font-size:12px;color:var(--c-blue)}
.c-marquee{overflow:hidden;background:#f8fafc;border:1px dashed #dbe3ec;margin-bottom:8px;padding:5px 8px;font-size:12px;color:#6b7280;white-space:nowrap}
.c-marquee span{display:inline-block;padding-left:100%;animation:c-scroll 18s linear infinite}
@keyframes c-scroll{from{transform:translateX(0)}to{transform:translateX(-100%)}}
.c-news-list{list-style:none}
.c-news-list li{display:flex;justify-content:space-between;gap:10px;padding:7px 0;border-bottom:1px dotted #e5e9ee;font-size:13px}
.c-news-list li a{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#374151}
.c-news-list li a:hover{color:var(--c-blue)}
.c-news-list time{flex:none;color:#9aa3ad;font-size:11.5px;white-space:nowrap}
.c-contact-img{width:100%;max-width:233px;aspect-ratio:233/100;object-fit:cover;margin:0 auto 10px;border:1px solid #e8edf2;background:#edf2f7}
.c-contact-ph{width:100%;max-width:233px;aspect-ratio:233/100;display:flex;align-items:center;justify-content:center;background:#edf2f7;color:#8a98a8;font-size:12px;margin:0 auto 10px}
.c-contact-list{list-style:none;font-size:12.5px;color:#4b5563;line-height:1.85}
.c-contact-list li{padding:2px 0;word-break:break-all}
.c-qq{display:inline-block;margin-top:8px;padding:5px 14px;border-radius:3px;background:#3b82c4;color:#fff;font-size:12px}
.c-qq:hover{background:#2c6da8}
.c-friend{margin:0 0 24px;background:#fff;border:1px solid var(--c-border);padding:12px 16px;display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
.c-links{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;font-size:12.5px;color:#6b7280;min-width:0}
.c-links b{color:#374151;font-weight:700}
.c-links a{color:#4b5563}
.c-links a:hover{color:var(--c-red)}
.c-search{display:flex;align-items:center;flex:none}
.c-search input{height:34px;width:210px;border:1px solid #cfd8e3;border-right:0;padding:0 10px;outline:none;font-size:12.5px;border-radius:2px 0 0 2px}
.c-search input:focus{border-color:var(--c-blue)}
.c-search button{height:34px;padding:0 18px;border:0;background:#7cb342;color:#fff;font-size:13px;cursor:pointer;border-radius:0 2px 2px 0}
.c-search button:hover{background:#689f38}
.c-search-tip{flex-basis:100%;text-align:right;font-size:11.5px;color:var(--c-red)}
.c-footer{background:#4b5563;color:#e5e7eb;text-align:center;padding:22px 0 16px;margin-top:8px}
.c-footer .c-copy-title{font-size:20px;letter-spacing:6px;font-weight:700;margin-bottom:6px;color:#fff}
.c-footer p{font-size:12px;color:#d1d5db}
.c-footer .c-note{font-size:11px;color:#b8c0c9;margin-top:4px}
@media (max-width:980px){
.c-columns{grid-template-columns:1fr 1fr}
.c-col.c-contact{grid-column:1/-1}
.c-slides{height:300px}
.c-nav{overflow-x:auto}
.c-nav ul{min-width:760px}
.c-logo-img{max-height:56px}
.c-brand{font-size:26px}
}
@media (max-width:640px){
.c-top{flex-direction:column;align-items:flex-start;padding:14px 0;gap:8px;min-height:0}
.c-hotline{text-align:left}
.c-hotline-num{font-size:18px}
.c-columns{grid-template-columns:1fr}
.c-slides{height:220px}
.c-news-list li a{white-space:normal}
.c-friend{flex-direction:column;align-items:stretch}
.c-search input{flex:1;width:auto}
.c-search-tip{text-align:left}
.c-brand{font-size:22px}
.c-about-img,.c-about-ph{width:40%}
.c-slide-ph{font-size:28px;letter-spacing:8px}
}
@media (prefers-reduced-motion:reduce){
.c-marquee span{animation:none;padding-left:0}
.c-slide{transition:none}
}
"""

_CLASSIC_JS = r"""
(function () {
  'use strict';
  var byId = function (id) { return document.getElementById(id); };
  var reduce = false;
  try { reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (e) { reduce = false; }
  var hero = byId('hero');
  if (hero) {
    var slides = [].slice.call(hero.querySelectorAll('.c-slide'));
    var dots = [].slice.call((hero.parentNode || document).querySelectorAll('.c-dot'));
    var prev = byId('heroPrev'), next = byId('heroNext');
    var current = 0, timer = null;
    var show = function (n) {
      if (!slides.length) return;
      current = (n + slides.length) % slides.length;
      for (var i = 0; i < slides.length; i++) {
        slides[i].classList.toggle('is-active', i === current);
        if (dots[i]) dots[i].classList.toggle('is-active', i === current);
      }
    };
    var stop = function () { if (timer) { window.clearInterval(timer); timer = null; } };
    var start = function () { stop(); if (reduce || slides.length < 2) return; timer = window.setInterval(function () { show(current + 1); }, 5500); };
    var go = function (n) { show(n); start(); };
    if (prev) prev.addEventListener('click', function () { go(current - 1); });
    if (next) next.addEventListener('click', function () { go(current + 1); });
    for (var k = 0; k < dots.length; k++) { (function (i) { dots[i].addEventListener('click', function () { go(i); }); })(k); }
    hero.addEventListener('mouseenter', stop);
    hero.addEventListener('mouseleave', start);
    start();
  }
  var searchForm = byId('classicSearchForm'), searchTip = byId('classicSearchTip'), searchInput = byId('classicSearch');
  if (searchForm && searchForm.getAttribute('data-model') === '0') {
    searchForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var q = searchInput ? searchInput.value.trim() : '';
      if (searchTip) { searchTip.textContent = q ? '演示模式：搜索「' + q + '」将在接入 model.html 后生效。' : '请输入要搜索的关键词。'; searchTip.hidden = false; }
      if (!q && searchInput) searchInput.focus();
    });
  }
  var yearEl = byId('copyYear');
  if (yearEl) yearEl.textContent = String(new Date().getFullYear());
})();
"""

_ROLL_ITEMS = ["新手指南", "服务流程说明", "常见问题解答", "资料下载中心", "服务网点查询", "在线预约指引", "会员权益说明", "意见反馈通道"]
_PROMO_CARDS = [
    ("新客专享礼遇", "首次体验即可领取专属服务礼包，开启更轻松的服务之旅。"),
    ("会员积分回馈", "积分兑换与会员权益同步升级，常用服务享受更多回馈。"),
    ("精选服务套餐", "按需组合常用服务，一次选择满足多种场景需求。"),
    ("限时优惠活动", "精选项目限时让利，具体规则以活动页面说明为准。"),
    ("服务体验升级", "全新服务流程与界面同步上线，办理更快捷、指引更清晰。"),
    ("合作共赢计划", "面向合作伙伴开放多种协作方式，携手拓展服务边界。"),
]
_PROMO_MARKS = ["惠", "礼", "荐", "新", "享", "合"]
_NEWS_ITEMS = [
    ("{brand}服务升级：线上预约流程全面优化", "从预约到回访，持续打磨每一个服务触点，让线上体验更顺畅。", "2026-12-19"),
    ("年度回馈活动温暖开启", "多重礼遇与专属权益陆续上线，感谢一路以来的关注与支持。", "2026-12-16"),
    ("新增多项便民服务举措", "围绕高频需求优化服务细节，让每一次办理都更省心高效。", "2026-12-12"),
    ("走进一线：用心服务背后的故事", "记录服务团队的日常与坚持，看见平凡岗位上的专业与温度。", "2026-12-08"),
    ("关于节假日服务时间调整的温馨提示", "节假日期间服务时间有所调整，请提前规划行程并留意页面通知。", "2026-12-03"),
    ("合作伙伴交流活动圆满举行", "围绕服务创新与协同发展展开交流，共同探索更多合作可能。", "2026-11-27"),
]
_CITIES = ["北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "其他"]
_LIAONING_CITIES = ["沈阳", "大连", "鞍山", "抚顺", "本溪", "丹东", "锦州", "营口", "其他"]
_INTERESTS = ["综合资讯", "优惠活动", "服务动态"]

# 二手车行业版内容（题面或品牌里出现“二手车/车源/卖车/购车”等词时自动启用）
_USEDCAR_ROLL_ITEMS = ["购车流程", "过户指南", "车况保障", "分期方案", "卖车估价", "常见问题", "门店导航", "投诉建议"]
_USEDCAR_PROMO_CARDS = [
    ("精选车源", "车况信息清晰透明，热门车型持续更新。"),
    ("限时特价", "精选车辆限时让利，具体价格以页面说明为准。"),
    ("置换补贴", "旧车置换新车，享受便捷的一站式服务。"),
    ("质保服务", "购车即享质保方案，用车更安心。"),
    ("金融方案", "多种分期方案可选，购车门槛更轻松。"),
    ("合作商户", "面向车商开放合作，共建透明车源生态。"),
]
_USEDCAR_PROMO_MARKS = ["车", "惠", "换", "保", "贷", "合"]
_USEDCAR_NEWS_ITEMS = [
    ("{brand}车源服务体系升级：车况信息更透明", "从车辆检测到信息公示，持续完善车源审核与展示标准。", "2026-12-19"),
    ("年终购车节活动温暖开启", "多重购车礼遇与置换权益陆续上线，具体规则以活动页面为准。", "2026-12-16"),
    ("卖车估价服务新增多项便捷举措", "线上提交车况、专业评估师跟进，让卖车过程更省心。", "2026-12-12"),
    ("二手车过户流程指南：这些材料请提前准备", "整理过户所需材料与办理步骤，帮助买卖双方少跑一趟。", "2026-12-08"),
    ("关于节假日看车服务时间调整的温馨提示", "节假日期间门店看车时间有所调整，请提前预约并留意页面通知。", "2026-12-03"),
    ("车商合作伙伴交流活动圆满举行", "围绕车源合作与服务创新展开交流，共同探索更多合作可能。", "2026-11-27"),
]
_USEDCAR_QUICK_BRANDS = ["不限品牌", "大众", "丰田", "本田", "比亚迪", "其他"]
_USEDCAR_QUICK_PRICES = ["不限价格", "3万以下", "3-8万", "8-15万", "15万以上"]


def _pick_cities(text, brand, profile=None):
    """交通/辽宁类企业用沈阳、大连等城市，其他企业用通用城市；题面点到的城市排前面。"""
    hay = (text or "") + " " + (brand or "")
    if profile and profile.get("cities"):
        base = list(profile["cities"])
    elif re.search(r"虎跃|快客|客运|辽宁|沈阳|大连|鞍山|抚顺|本溪|丹东|锦州|营口|班线|余票", hay):
        base = list(_LIAONING_CITIES)
    else:
        base = list(_CITIES)
    mentioned = [c for c in base if c != "其他" and c in hay]
    rest = [c for c in base if c not in mentioned]
    return (mentioned + rest) or list(_CITIES)


def _has_model_page(files):
    if not files:
        return False
    if hasattr(files, "keys"):
        try:
            keys = list(files.keys())
        except Exception:
            return False
    elif isinstance(files, (list, tuple, set, frozenset)):
        keys = list(files)
    else:
        return False
    for key in keys:
        if not isinstance(key, str):
            continue
        name = key.strip().replace("\\", "/")
        while name.startswith("./"):
            name = name[2:]
        if name.lower() == "model.html":
            return True
    return False


def _hero_copy(brand, industry="general"):
    if industry == "usedcar":
        return [
            {
                "eyebrow": "品质车源 · 安心之选",
                "title": "严选好车，透明交易",
                "desc": "每一辆上架车辆都经过检测与信息核验，让选车、看车、过户更省心。",
                "cta": "查看车源",
                "href": "#services",
            },
            {
                "eyebrow": "专业评估 · 高价收车",
                "title": "卖车不费心，价格更透明",
                "desc": "线上提交车况，专业评估师一对一服务，快速获得合理报价。",
                "cta": "预约卖车",
                "href": "#services",
            },
            {
                "eyebrow": "金融 · 过户 · 质保",
                "title": "从选车到上路，全程陪伴",
                "desc": "提供分期、保险、过户等一站式服务，让二手车交易流程更清晰。",
                "cta": "联系我们",
                "href": "#contact",
            },
        ]
    return [
        {
            "eyebrow": "企业门户 · 用心服务",
            "title": "用心服务，连接每一份信任",
            "desc": "从细节出发，以专业与热忱回应每一份期待，让服务更有温度。",
            "cta": "了解我们",
            "href": "#services",
        },
        {
            "eyebrow": "专业 · 品质 · 创新",
            "title": f"{brand}，与您携手同行",
            "desc": "立足当下，面向未来，用可靠的产品与贴心的服务创造长期价值。",
            "cta": "查看推荐",
            "href": "#services",
        },
        {
            "eyebrow": "服务 · 合作 · 共赢",
            "title": "每一次选择，都值得托付",
            "desc": "持续打磨服务体验，与合作伙伴一起，把每一件小事做到更好。",
            "cta": "联系我们",
            "href": "#contact",
        },
    ]


def _roll_list(duplicate=False, items=None):
    rows = []
    for label in (items if items is not None else _ROLL_ITEMS):
        rows.append(f'<li><a href="#" tabindex="-1">{_esc(label)}</a></li>' if duplicate else f'<li><a href="#">{_esc(label)}</a></li>')
    aria = ' aria-hidden="true"' if duplicate else ""
    return f'<ul class="roll-list"{aria}>' + "".join(rows) + "</ul>"


def _build_html(brand, nav, model_exists, new_window, logo, hero_slides, promo_assets, promo_count,
                cities=None, industry="general", profile=None, rules=None):
    usedcar = industry == "usedcar"
    brand_e = _esc(brand)
    cities = list(cities or _CITIES)
    brand_fallback = brand == _FALLBACK_BRAND
    interests = list(_INTERESTS)
    profile_label = ""
    if usedcar:
        page_title = (f"{brand} · 品质车源与用车服务" if not brand_fallback
                      else "二手车平台 · 品质车源与用车服务")
        description = f"{brand}二手车交易与服务平台，提供车源浏览、卖车评估、购车指南与最新资讯。"
        keywords = f"{brand},二手车,车源,卖车,购车指南,汽车交易"
        hero_copy = _hero_copy(brand, "usedcar")
        search_placeholder = "搜索车型 / 车源"
        quick_title = "快速找车"
        quick_fields = [("意向品牌", _USEDCAR_QUICK_BRANDS), ("价格区间", _USEDCAR_QUICK_PRICES),
                        ("看车时间", None)]
        quick_button = "查找车源"
        roll_items = _USEDCAR_ROLL_ITEMS
        promo_cards = _USEDCAR_PROMO_CARDS
        promo_marks = _USEDCAR_PROMO_MARKS
        news_items = _USEDCAR_NEWS_ITEMS
        col_left_title, col_left_tag = "购车指南", "购车流程"
        col_mid_title, col_mid_tag = "精选车源", "严选好车"
        col_right_title, col_right_tag = "二手车资讯", "行业动态"
        footer_tagline = "品质车源 · 安心交易"
        footer_note = "本站为模板演示站点，车辆、价格、活动与日期均为示例数据，不作为真实交易依据。"
        subscribe_title = "订阅车源与优惠资讯"
        subscribe_desc = "车源更新、购车优惠与卖车指南，第一时间发送到您的邮箱。"
    elif profile:
        name = profile["name"]
        profile_label = name

        def _fill(value):
            return str(value).replace("{brand}", brand).replace("{name}", name)

        page_title = profile["fallback_title"] if brand_fallback else _fill(profile["title"])
        description = _fill(profile["description"])
        keywords = _fill(profile["meta_keywords"])
        hero_copy = [
            {key: (_fill(val) if isinstance(val, str) else val) for key, val in item.items()}
            for item in profile["hero"]
        ]
        search_placeholder = profile["search_placeholder"]
        quick_title = profile["quick_title"]
        quick_fields = profile["quick_fields"]
        quick_button = profile["quick_button"]
        roll_items = profile["roll"]
        promo_cards = profile["promos"]
        promo_marks = profile["promo_marks"]
        news_items = list(profile["news"])
        col_left_title, col_left_tag = profile["cols"][0], profile["cols"][1]
        col_mid_title, col_mid_tag = profile["cols"][2], profile["cols"][3]
        col_right_title, col_right_tag = profile["cols"][4], profile["cols"][5]
        footer_tagline = _fill(profile["footer_tagline"])
        footer_note = _fill(profile["footer_note"])
        subscribe_title = _fill(profile["subscribe_title"])
        subscribe_desc = _fill(profile["subscribe_desc"])
        interests = list(profile["interests"])
    else:
        if brand_fallback:
            page_title = "企业门户 · 用心服务每一天"
        else:
            page_title = f"{brand} · 企业门户 | 用心服务每一天"
        description = f"{brand}企业门户，提供企业概况、服务指南、热门推荐与新闻资讯，用心服务每一位用户。"
        keywords = f"{brand},企业门户,企业官网,服务指南,新闻资讯"
        hero_copy = _hero_copy(brand)
        search_placeholder = "搜索服务 / 资讯"
        quick_title = "快速查询"
        quick_fields = [("出发地", cities), ("目的地", cities[1:] + cities[:1] if cities else cities),
                        ("出发日期", None)]
        quick_button = "立即查询"
        roll_items = _ROLL_ITEMS
        promo_cards = _PROMO_CARDS
        promo_marks = _PROMO_MARKS
        news_items = _NEWS_ITEMS
        col_left_title, col_left_tag = "实用信息", "服务指南"
        col_mid_title, col_mid_tag = "热门推荐", "优惠活动"
        col_right_title, col_right_tag = "新闻资讯", "公告动态"
        footer_tagline = "企业门户 · 用心服务每一天"
        footer_note = "本站为模板演示站点，页面内容、活动与日期均为示例数据，不作为真实业务依据。"
        subscribe_title = f"订阅{brand}资讯"
        subscribe_desc = "活动预告、服务动态与精选内容，第一时间送达您的邮箱。"
    hero_assets = [slide["image"] for slide in hero_slides if slide["image"]]
    gradient_count = sum(1 for slide in hero_slides if not slide["image"])

    # 组装页面（列表化后一次性连接，保证输出以 </html> 结尾）
    out = []
    out.append("<!DOCTYPE html>")
    out.append('<html lang="zh-CN">')
    out.append("<head>")
    out.append('<meta charset="utf-8">')
    out.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    out.append(f"<title>{_esc(page_title)}</title>")
    out.append(f'<meta name="description" content="{_esc(description)}">')
    out.append(f'<meta name="keywords" content="{_esc(keywords)}">')
    if logo:
        out.append(f'<link rel="icon" href="{_esc(logo["path"])}">')
    out.append("<style>")
    out.append(_compact_css(_CSS))
    out.append("</style>")
    out.append("</head>")
    out.append("<body>")

    # ---------------- 页头 ----------------
    out.append("<!-- 页头：品牌标识、搜索与主导航 -->")
    out.append('<header class="site-header">')
    out.append('<div class="container header-inner">')
    out.append(f'<a class="brand" href="#" aria-label="{brand_e}首页">')
    out.append(_logo_header(logo, brand))
    out.append(f'<span class="brand-text"><strong>{brand_e}</strong></span>')
    out.append("</a>")
    out.append('<div class="header-tools">')
    search_action = "model.html" if model_exists else "#"
    out.append(
        f'<form class="header-search" id="headerSearchForm" role="search" action="{_esc(search_action)}" method="get" '
        f'data-model="{"1" if model_exists else "0"}">'
    )
    out.append('<label class="sr-only" for="headerSearch">搜索站点内容</label>')
    out.append(f'<input id="headerSearch" type="search" name="q" placeholder="{_esc(search_placeholder)}">')
    out.append('<button type="submit">搜索</button>')
    out.append("</form>")
    out.append('<p class="search-tip" id="headerSearchTip" role="status" aria-live="polite" hidden></p>')
    out.append("</div>")
    out.append("</div>")
    out.append("<!-- 导航项居中均分；首页、出行咨询、旅客中心按规则生成链接，悬停为紫色 -->")
    out.append('<nav class="main-nav" aria-label="主导航">')
    out.append('<ul class="nav-list">')
    for index, label in enumerate(nav):
        out.append(f"<li>{_nav_link(label, index, model_exists, new_window, rules=rules)}</li>")
    out.append("</ul>")
    out.append("</nav>")
    out.append("</header>")

    out.append('<main id="main">')

    # ---------------- 轮播图 ----------------
    out.append("<!-- 轮播图：本地图片与渐变占位 -->")
    out.append('<section class="container hero-section" aria-label="品牌轮播">')
    out.append(f'<div class="hero" id="hero" aria-roledescription="carousel" aria-label="{brand_e}品牌展示">')
    for index, slide in enumerate(hero_slides):
        image = slide["image"]
        copy = hero_copy[index]
        classes = "hero-slide" + (" is-active" if index == 0 else "")
        if not image:
            classes += f" is-gradient g{index + 1}"
        aria_hidden = "false" if index == 0 else "true"
        out.append(f'<article class="{classes}" aria-label="第 {index + 1} 张，共 3 张" aria-hidden="{aria_hidden}">')
        if image:
            out.append(_img_tag(image, f"{brand}品牌形象展示图 {index + 1}"))
        out.append('<span class="hero-shade" aria-hidden="true"></span>')
        out.append('<div class="hero-copy">')
        out.append(f'<span class="hero-eyebrow">{_esc(copy["eyebrow"])}</span>')
        out.append(f'<h2>{_esc(copy["title"])}</h2>')
        out.append(f'<p>{_esc(copy["desc"])}</p>')
        cta_href = copy["href"]
        cta_extra = ""
        if model_exists and copy["cta"] == "联系我们":
            cta_href, cta_extra = "model.html", ' target="_blank" rel="noopener"'
        out.append(f'<a class="hero-cta" href="{_esc(cta_href)}"{cta_extra}>{_esc(copy["cta"])}</a>')
        out.append("</div>")
        out.append("</article>")
    out.append('<button class="hero-arrow prev" id="heroPrev" type="button" aria-label="上一张幻灯片">‹</button>')
    out.append('<button class="hero-arrow next" id="heroNext" type="button" aria-label="下一张幻灯片">›</button>')
    out.append('<div class="hero-dots" id="heroDots" aria-label="轮播图切换">')
    for index in range(len(hero_slides)):
        active = " is-active" if index == 0 else ""
        pressed = "true" if index == 0 else "false"
        out.append(
            f'<button class="hero-dot{active}" type="button" aria-label="切换到第 {index + 1} 张幻灯片" aria-pressed="{pressed}"></button>'
        )
    out.append("</div>")
    out.append('<button class="hero-pause" id="heroPause" type="button" aria-pressed="false">暂停轮播</button>')
    out.append("</div>")
    out.append("</section>")

    # ---------------- 快速查询 ----------------
    out.append("<!-- 快速查询表单 -->")
    out.append('<section class="container quick-wrap" aria-label="快速查询">')
    out.append('<div class="quickbar">')
    out.append(f'<div class="quick-head"><span class="qb-icon" aria-hidden="true">→</span><b>{_esc(quick_title)}</b></div>')
    query_action = "model.html" if model_exists else "#"
    out.append(
        f'<form class="quick-form" id="queryForm" action="{_esc(query_action)}" method="get" '
        f'data-model="{"1" if model_exists else "0"}">'
    )
    for fid, fname, label_and_opts in (("qFrom", "from", quick_fields[0]), ("qTo", "to", quick_fields[1])):
        label_text, options = label_and_opts
        out.append(f'<label class="field" for="{fid}"><span>{_esc(label_text)}</span>')
        out.append(f'<select id="{fid}" name="{fname}">')
        for option in options:
            selected = " selected" if option == options[0] else ""
            out.append(f'<option value="{_esc(option)}"{selected}>{_esc(option)}</option>')
        out.append("</select></label>")
    out.append(f'<label class="field" for="qDate"><span>{_esc(quick_fields[2][0])}</span>')
    out.append('<input id="qDate" type="date" name="date">')
    out.append("</label>")
    out.append(f'<button class="quick-submit" type="submit">{_esc(quick_button)}</button>')
    out.append("</form>")
    if model_exists:
        out.append('<p class="form-status" id="queryStatus" role="status" aria-live="polite" hidden></p>')
    else:
        out.append('<p class="form-status" id="queryStatus" role="status" aria-live="polite">模板演示：当前未检测到 model.html，点击查询按钮后将在此显示查询条件。</p>')
    out.append("</div>")
    out.append("</section>")

    # ---------------- 三栏内容 ----------------
    out.append("<!-- 三栏内容：实用信息、热门推荐与新闻资讯 -->")
    out.append('<section class="portal" id="services" aria-label="门户内容">')
    out.append('<div class="container">')
    out.append('<div class="portal-grid">')

    out.append('<div class="col col-practical">')
    out.append(f'<div class="col-head"><h2>{_esc(col_left_title)}</h2><span class="col-tag">{_esc(col_left_tag)}</span></div>')
    out.append(f'<div class="roll-window" aria-label="{_esc(col_left_title)}，自动滚动，悬停或聚焦时暂停">')
    out.append('<div class="roll-track">')
    out.append(_roll_list(False, roll_items))
    out.append(_roll_list(True, roll_items))
    out.append("</div>")
    out.append("</div>")
    out.append("</div>")

    out.append('<div class="col col-promo">')
    out.append(f'<div class="col-head"><h2>{_esc(col_mid_title)}</h2><span class="col-tag">{_esc(col_mid_tag)}</span></div>')
    out.append('<div class="promo-list">')
    for index in range(promo_count):
        title, desc = promo_cards[index % len(promo_cards)]
        asset = promo_assets[index] if index < len(promo_assets) else None
        out.append('<a class="promo-card" href="#">')
        if asset:
            out.append(f'<span class="promo-thumb">{_img_tag(asset, title + "配图")}</span>')
        else:
            mark = promo_marks[index % len(promo_marks)]
            out.append(f'<span class="promo-thumb is-ph ph-{index + 1}" aria-hidden="true"><span>{_esc(mark)}</span></span>')
        out.append('<span class="promo-info">')
        out.append(f"<h3>{_esc(title)}</h3>")
        out.append(f"<p>{_esc(desc)}</p>")
        out.append("</span>")
        out.append("</a>")
    out.append("</div>")
    out.append("</div>")

    out.append('<div class="col col-news">')
    out.append(f'<div class="col-head"><h2>{_esc(col_right_title)}</h2><span class="col-tag">{_esc(col_right_tag)}</span></div>')
    out.append("<!-- 模板演示内容：以下 6 条资讯、日期与摘要均为示例数据，不代表任何真实主体或业务承诺。 -->")
    out.append('<ul class="news-list">')
    for title_tpl, desc, date in news_items:
        title = str(title_tpl).replace("{brand}", brand).replace("{name}", profile_label)
        desc = str(desc).replace("{brand}", brand).replace("{name}", profile_label)
        out.append("<li>")
        out.append('<a class="news-item" href="#">')
        out.append('<span class="news-main">')
        out.append(f"<h3>{_esc(title)}</h3>")
        out.append(f"<p>{_esc(desc)}</p>")
        out.append("</span>")
        out.append(f'<time datetime="{_esc(date)}">{_esc(date)}</time>')
        out.append("</a>")
        out.append("</li>")
    out.append("</ul>")
    out.append("</div>")

    out.append("</div>")

    # ---------------- 订阅资讯 ----------------
    out.append("<!-- 订阅资讯（纯前端交互） -->")
    out.append('<section class="subscribe" aria-labelledby="subscribeTitle">')
    out.append('<div class="subscribe-copy">')
    out.append(f'<h2 id="subscribeTitle">{_esc(subscribe_title)}</h2>')
    out.append(f"<p>{_esc(subscribe_desc)}</p>")
    out.append("</div>")
    out.append('<form class="subscribe-form" id="subscribeForm" novalidate>')
    out.append('<label class="sr-only" for="subEmail">邮箱地址</label>')
    out.append('<input id="subEmail" type="email" name="email" placeholder="请输入邮箱地址" autocomplete="email">')
    out.append('<label class="sr-only" for="subCity">常用城市</label>')
    out.append('<select id="subCity" name="city">')
    for city in cities:
        out.append(f'<option value="{_esc(city)}">{_esc(city)}</option>')
    out.append("</select>")
    out.append('<label class="sr-only" for="subInterest">关注内容</label>')
    out.append('<select id="subInterest" name="interest">')
    for interest in interests:
        out.append(f'<option value="{_esc(interest)}">{_esc(interest)}</option>')
    out.append("</select>")
    out.append('<button type="submit">立即订阅</button>')
    out.append('<label class="consent" for="subAgree">')
    out.append('<input id="subAgree" type="checkbox" name="consent" value="1">')
    out.append('<span>我已阅读并同意<a href="#">《隐私政策》</a>，愿意接收相关资讯</span>')
    out.append("</label>")
    out.append('<p class="form-status subscribe-status" id="subscribeStatus" role="status" aria-live="polite" hidden></p>')
    out.append("</form>")
    out.append("</section>")
    out.append("</div>")
    out.append("</section>")
    out.append("</main>")

    # ---------------- 页脚 ----------------
    out.append("<!-- 页脚：品牌、导航与版权声明 -->")
    out.append('<footer class="site-footer" id="contact">')
    out.append('<div class="container footer-main">')
    out.append('<div class="footer-brand">')
    out.append(_logo_footer(logo, brand))
    out.append(f"<div><b>{brand_e}</b><span>{_esc(footer_tagline)}</span></div>")
    out.append("</div>")
    out.append('<nav class="footer-nav" aria-label="底部导航">')
    for index, label in enumerate(nav):
        out.append(_nav_link(label, index, model_exists, new_window, footer=True, rules=rules))
    out.append("</nav>")
    out.append("</div>")
    out.append('<div class="copyright">')
    out.append('<div class="container">')
    out.append('<p class="copyright-line">© <span id="copyYear">2026</span> ' + brand_e + " 版权所有 · 保留所有权利</p>")
    out.append("</div>")
    out.append("</div>")
    out.append("</footer>")
    out.append("<script>")
    out.append(_compact_js(_JS))
    out.append("</script>")
    out.append("</body>")
    out.append("</html>")

    # 统计实际使用的本地图片（按唯一路径计）
    used_paths = []
    for asset in [logo] + hero_assets + promo_assets:
        if asset and asset["path"] not in used_paths:
            used_paths.append(asset["path"])

    notes = ["企业门户模板", f"已解析导航 {len(nav)} 项"]
    if profile_label:
        notes.append(f"行业版：{profile_label}")
    if used_paths:
        notes.append(f"使用 {len(used_paths)} 张本地图片")
    else:
        notes.append("未使用本地图片，已启用渐变占位")
    if model_exists:
        notes.append("已检测到 model.html，已启用跳转")
    if gradient_count:
        notes.append(f"轮播含 {gradient_count} 张渐变占位")
    return "\n".join(out), notes


_CLASSIC_ABOUT_TITLES = {
    "group": "关于公司",
    "company": "关于我们",
    "school": "关于学校",
    "research": "关于院所",
    "hospital": "关于医院",
    "government": "关于我们",
    "factory": "关于工厂",
}


def _classic_nav_link(label, model_exists, rules=None):
    if rules and label in rules:
        return _nav_link(label, -1, model_exists, False, rules=rules)
    """经典门户导航规则：首页空链接；关于我们新窗口；联系我们当前页；其余空链接。"""
    text = _esc(label)
    if label == "关于我们" and model_exists:
        return f'<a href="model.html" target="_blank" rel="noopener">{text}</a>'
    if label == "联系我们" and model_exists:
        return f'<a href="model.html">{text}</a>'
    return f'<a href="#">{text}</a>'


def _pick_classic_slots(valid_assets, logo, hero_assets):
    """给经典三栏版式自动分配：关于公司图、联系方式图。

    优先 1.jpg / 2.jpg 或文件名带 about/contact 的图片，其次从剩余小横图中补齐。
    """
    used = set()
    if logo:
        used.add(logo["path"])
    for asset in hero_assets:
        if asset:
            used.add(asset["path"])
    rest = [a for a in valid_assets if a["path"] not in used and not a["is_banner"]]

    def pick(keys, taken):
        for key in keys:
            for asset in rest:
                if asset["path"] in taken:
                    continue
                stem = asset["stem"].lower()
                if len(key) <= 2 and stem == key:
                    return asset
                if key in stem or key in asset["basename"].lower():
                    return asset
        return None

    taken = set()
    about = pick(("about", "company", "gongsi", "关于公司", "公司", "1", "aboutus"), taken)
    if about:
        taken.add(about["path"])
    contact = pick(("contact", "service", "lianxi", "联系方式", "联系", "2", "contactus"), taken)
    if contact:
        taken.add(contact["path"])
    rest_small = [a for a in rest if a["path"] not in taken and a["w"] > a["h"]]
    rest_small.sort(key=lambda a: (a["area"] or 10 ** 12, a["path"]))
    if not about and rest_small:
        about = rest_small.pop(0)
        taken.add(about["path"])
    if not contact and rest_small:
        contact = rest_small.pop(0)
    return about, contact


def _pick_hotline(text):
    m = re.search(r"(?:服务热线|热线电话|联系电话|热线|电话)[：:\s]*([0-9][0-9\-()（） ]{5,20}[0-9])", text or "")
    if m:
        return re.sub(r"\s+", "", m.group(1))
    return "400-000-0000"


def _build_classic_html(brand, nav, model_exists, logo, hero_slides, valid_assets, profile, text):
    """经典三栏企业门户版式（集团等场景）。

    LOGO、轮播图、关于公司配图、联系方式配图都按文件自动放置：
    文件名带 logo 的图片进页头；banner/slide 图进轮播；1.jpg/2.jpg 或
    about/contact 命名的图片分别进入「关于公司」「联系方式」。
    """
    name = profile["name"]
    brand_e = _esc(brand)
    fallback = brand == _FALLBACK_BRAND

    def fill(value):
        return str(value).replace("{brand}", brand).replace("{name}", name)

    hero_assets = [slide["image"] for slide in hero_slides if slide["image"]]
    about_asset, contact_asset = _pick_classic_slots(valid_assets, logo, hero_assets)
    hotline = _pick_hotline(text)
    page_title = profile["fallback_title"] if fallback else fill(profile["title"])
    description = fill(profile["description"])
    meta_keywords = fill(profile["meta_keywords"])
    about_title = _CLASSIC_ABOUT_TITLES.get(profile["id"], "关于" + name)
    offers = profile["promos"]
    about_text = (f"{brand}以专业与长期主义为底色，业务覆盖{offers[0][0]}、{offers[1][0]}、"
                  f"{offers[2][0]}等方向，持续为客户与合作伙伴创造长期价值。")
    news_items = [
        (str(t).replace("{brand}", brand).replace("{name}", name),
         str(d).replace("{brand}", brand).replace("{name}", name), dt)
        for t, d, dt in profile["news"]
    ]
    marquee_text = "最新动态：" + "　·　".join(item[0] for item in news_items[:3])
    contact_lines = [
        f"地址：{brand}总部 · 高新区创新大道 88 号",
        f"人事部电话：{hotline}",
        f"销售部电话：{hotline}",
        "邮编：519000",
    ]
    friend_links = ["集团官网", "行业协会", "合作伙伴", "人才招聘", "联系我们"]
    if profile["id"] != "group":
        friend_links = ["行业网站", "合作伙伴", "人才招聘", "联系我们", "网站地图"]

    if logo:
        logo_html = _img_tag(logo, brand + "标识", "c-logo-img")
    else:
        logo_html = _emblem_svg("c-logo-svg", brand + "标识") + f'<span class="c-brand">{brand_e}</span>'

    out = []
    out.append("<!DOCTYPE html>")
    out.append('<html lang="zh-CN">')
    out.append("<head>")
    out.append('<meta charset="utf-8">')
    out.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    out.append(f"<title>{_esc(page_title)}</title>")
    out.append(f'<meta name="description" content="{_esc(description)}">')
    out.append(f'<meta name="keywords" content="{_esc(meta_keywords)}">')
    if logo:
        out.append(f'<link rel="icon" href="{_esc(logo["path"])}">')
    out.append("<style>")
    out.append(_compact_css(_CLASSIC_CSS))
    out.append("</style>")
    out.append("</head>")
    out.append("<body>")

    # 页头：LOGO + 服务热线 + 居中均分导航
    out.append("<!-- 页头：LOGO、服务热线与主导航 -->")
    out.append('<header class="c-header">')
    out.append('<div class="c-container c-top">')
    out.append(f'<a class="c-logo" href="#" aria-label="{brand_e}首页">{logo_html}</a>')
    out.append('<div class="c-hotline"><span class="c-hotline-label">SERVICE HOTLINE</span>'
               f'<span class="c-hotline-num">联系电话：{_esc(hotline)}</span></div>')
    out.append("</div>")
    out.append('<nav class="c-nav" aria-label="主导航"><ul>')
    for label in nav:
        out.append(f"<li>{_classic_nav_link(label, model_exists, exam_links(text))}</li>")
    out.append("</ul></nav>")
    out.append("</header>")

    out.append("<main>")
    out.append('<div class="c-container">')

    # 轮播图
    out.append("<!-- 轮播图：优先使用本地 banner/slide 图片 -->")
    out.append('<section class="c-banner" aria-label="品牌轮播">')
    out.append('<div class="c-slides" id="hero" aria-roledescription="carousel">')
    for idx, slide in enumerate(hero_slides):
        active = " is-active" if idx == 0 else ""
        hidden = "false" if idx == 0 else "true"
        out.append(f'<div class="c-slide{active}" aria-hidden="{hidden}">')
        if slide["image"]:
            out.append(_img_tag(slide["image"], f"{brand}轮播图 {idx + 1}"))
        else:
            out.append('<div class="c-slide-ph">轮播图</div>')
        out.append("</div>")
    out.append("</div>")
    out.append('<button class="c-arrow prev" id="heroPrev" type="button" aria-label="上一张">‹</button>')
    out.append('<button class="c-arrow next" id="heroNext" type="button" aria-label="下一张">›</button>')
    out.append('<div class="c-dots" aria-label="轮播切换">')
    for idx in range(len(hero_slides)):
        active = " is-active" if idx == 0 else ""
        out.append(f'<button class="c-dot{active}" type="button" aria-label="第 {idx + 1} 张" '
                   f'aria-pressed="{"true" if idx == 0 else "false"}"></button>')
    out.append("</div>")
    out.append("</section>")

    # 三栏内容
    out.append("<!-- 三栏内容：关于公司 / 新闻动态 / 联系方式 -->")
    out.append('<section class="c-columns" aria-label="公司信息">')

    out.append('<div class="c-col c-about">')
    out.append(f'<div class="c-col-head"><h2>{_esc(about_title)}</h2><a href="#">MORE ▸</a></div>')
    out.append('<div class="c-about-body">')
    if about_asset:
        out.append(_img_tag(about_asset, about_title + "配图", "c-about-img"))
    else:
        out.append('<div class="c-about-ph" aria-hidden="true">配图待补充</div>')
    out.append('<div class="c-about-text">')
    out.append(f"<p>{_esc(about_text)}</p>")
    detail = "model.html#about" if model_exists else "#"
    out.append(f'<a class="c-detail" href="{detail}">详细&gt;&gt;</a>')
    out.append("</div></div>")
    out.append("</div>")

    out.append('<div class="c-col c-news">')
    out.append('<div class="c-col-head"><h2>新闻动态</h2><a href="#">MORE ▸</a></div>')
    out.append(f'<div class="c-marquee" aria-label="滚动公告"><span>{_esc(marquee_text)}</span></div>')
    out.append('<ul class="c-news-list">')
    for title, desc, date in news_items:
        out.append(f'<li><a href="#" title="{_esc(desc)}">{_esc(title)}</a>'
                   f'<time datetime="{_esc(date)}">{_esc(date)}</time></li>')
    out.append("</ul>")
    out.append("</div>")

    out.append('<div class="c-col c-contact">')
    out.append('<div class="c-col-head"><h2>联系方式</h2><a href="#">MORE ▸</a></div>')
    if contact_asset:
        out.append(_img_tag(contact_asset, "联系方式配图", "c-contact-img"))
    else:
        out.append('<div class="c-contact-ph" aria-hidden="true">配图待补充</div>')
    out.append('<ul class="c-contact-list">')
    for line in contact_lines:
        out.append(f"<li>{_esc(line)}</li>")
    out.append("</ul>")
    out.append('<a class="c-qq" href="#">QQ交谈</a>')
    out.append("</div>")
    out.append("</section>")

    # 友情链接 + 搜索
    out.append("<!-- 友情链接与站内搜索 -->")
    out.append('<section class="c-friend" aria-label="友情链接与搜索">')
    out.append('<div class="c-links"><b>友情链接：</b>')
    for link in friend_links:
        out.append(f'<a href="#">{_esc(link)}</a>')
    out.append("</div>")
    search_action = "model.html" if model_exists else "#"
    out.append(f'<form class="c-search" id="classicSearchForm" role="search" action="{search_action}" '
               f'method="get" data-model="{"1" if model_exists else "0"}">')
    out.append('<input id="classicSearch" type="search" name="q" placeholder="请输入关键词" aria-label="搜索站点内容">')
    out.append('<button type="submit">搜索</button>')
    out.append("</form>")
    out.append('<p class="c-search-tip" id="classicSearchTip" role="status" aria-live="polite" hidden></p>')
    out.append("</section>")
    out.append("</div>")
    out.append("</main>")

    # 页脚
    out.append("<!-- 页脚：版权声明 -->")
    out.append('<footer class="c-footer">')
    out.append('<div class="c-container">')
    out.append('<p class="c-copy-title">版权信息</p>')
    owner = re.search(r"(?:页脚版权|版权声明|版权信息)\s*[：:]?\s*(\d{6,16}\s*[一-龥]{2,10})", text)
    suffix = " · " + _esc(owner[1]) if owner else ""
    out.append(f'<p>© <span id="copyYear">2026</span> {brand_e} 版权所有 · 保留所有权利{suffix}</p>')
    out.append("</div>")
    out.append("</footer>")
    out.append("<script>")
    out.append(_compact_js(_CLASSIC_JS))
    out.append("</script>")
    out.append("</body>")
    out.append("</html>")

    used_paths = []
    for asset in [logo, about_asset, contact_asset] + hero_assets:
        if asset and asset["path"] not in used_paths:
            used_paths.append(asset["path"])
    notes = ["企业门户模板（经典三栏版）", f"已解析导航 {len(nav)} 项", f"行业版：{name}"]
    if used_paths:
        notes.append(f"使用 {len(used_paths)} 张本地图片")
    else:
        notes.append("未使用本地图片，已启用占位")
    if logo:
        notes.append(f"LOGO 自动配图：{logo['path']}")
    if about_asset:
        notes.append(f"关于公司配图：{about_asset['path']}")
    if contact_asset:
        notes.append(f"联系方式配图：{contact_asset['path']}")
    if model_exists:
        notes.append("已检测到 model.html，已启用跳转")
    return "\n".join(out), notes


def exam_links(text):
    """有配套目标时同窗口打开，否则按原页刷新。"""
    rules = {}
    paired = bool(re.search(r'\bmodel\.html\b', text, re.I))
    pattern = r'(?:[“「"『]([^”」"』\n]{1,16})[”」"』]|(?:^|[；;，。\n])\s*([\w·]{2,10}?))\s*(?:为|是)?(?:在)?(新窗口|刷新当前|当前页刷新|当前页|当前窗口|空链接)'
    for m in re.finditer(pattern, text):
        label, mode = m[1] or m[2], m[3]
        if mode == '空链接':
            rule = '#', ''
        elif mode == '新窗口':
            rule = 'model.html', ' target="_blank" rel="noopener"'
        elif mode == '当前页刷新' or (mode == '刷新当前' and not paired):
            rule = '', ''
        else:
            rule = 'model.html', ' target="_self"'
        rules[label] = rule
    return rules


def usable_assets(assets, brand, text):
    # 题面可以写“排除图片：banner1.jpg、demo.png。”，不改原文件。
    excluded = set()
    for line in re.findall(r'(?:排除图片|排除素材|禁用图片)[：:]([^。；\n]+)', text):
        excluded.update(x.strip().lower() for x in re.split('[、，,]', line))
    return [a for a in assets if not _is_reference_asset(a, brand)
            and a['path'].lower().split('/')[-1] not in excluded]


def finish_page(result, text, assets):
    page, notes = result
    styles = []
    width = re.search(r'(?:版心|页面宽度|网页宽度)[宽度为：:\s]*(\d{3,4})', text)
    if width and 640 <= int(width[1]) <= 1920:
        styles.append('.container,.c-container{max-width:%dpx}' % int(width[1]))
    hover = re.search(r'(?:hover|悬停|移入)[^。；\n]{0,12}?([红蓝紫绿])色', text, re.I)
    if hover:
        color = {'红':'#d71920','紫':'#7b3db9','蓝':'#005cce','绿':'#087842'}[hover[1]]
        styles.append('.c-nav a:hover,.main-nav a:hover{color:%s}' % color)
    if '滚动图片' in text or '图片滚动' in text:
        pool = [a for a in assets if not a['is_logo'] and not a['is_banner']]
        if len(pool)<2:
            pool = [a for a in assets if not a['is_logo']]
        if len(pool)>=2:
            pictures = ''.join(_img_tag(a, '展示图片%d' % (i+1)) for i,a in enumerate(pool[:8]))
            row = '<div class="gallery-set">'+pictures+'</div>'
            strip = ('<section class="gallery-window" aria-label="滚动图片" tabindex="0">'
                     '<div class="gallery-track">'+row+row.replace('<div ', '<div aria-hidden="true" ',1)+'</div></section>')
            page = page.replace('<footer ', strip+'\n<footer ', 1)
            styles.append("""
.gallery-window{overflow:hidden;margin:12px auto;max-width:100%}
.gallery-track{display:flex;width:max-content;animation:galleryMove 24s linear infinite}
.gallery-set{display:flex;min-width:100vw;justify-content:space-around;gap:12px;padding-right:12px}
.gallery-set img{height:104px;width:auto;max-width:320px;object-fit:contain}
.gallery-window:hover .gallery-track,.gallery-window:focus .gallery-track{animation-play-state:paused}
@keyframes galleryMove{to{transform:translateX(-50%)}}
@media(prefers-reduced-motion:reduce){.gallery-track{animation:none}.gallery-window{overflow-x:auto}}
""")
        else:
            notes.append('滚动图片需要至少两张可用素材')
    return page.replace('</style>', '\n'.join(styles)+'\n</style>', 1), notes


def audit_site(text, code):
    """仅静态验收，忽略题面注释和脚本中的示例字符串。"""
    from html.parser import HTMLParser
    class ReadPage(HTMLParser):
        def __init__(self):
            super().__init__()
            self.nav = False
            self.link = None
            self.links, self.images, self.title = {}, [], []
            self.in_title = False
        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == 'title': self.in_title = True
            if tag == 'nav': self.nav = True
            if tag == 'a' and self.nav: self.link, self.label = a, []
            if tag == 'img': self.images.append(a.get('src') or '')
        def handle_data(self, data):
            if self.link is not None: self.label.append(data)
            if self.in_title: self.title.append(data)
        def handle_endtag(self, tag):
            if tag == 'title': self.in_title = False
            if tag == 'nav': self.nav = False
            if tag == 'a' and self.link is not None:
                self.links[''.join(self.label).strip()] = self.link
                self.link = None
    page = ReadPage()
    page.feed(code)
    errors = []
    brand = _extract_brand(text)
    if brand == '企业名称待确认' or (brand == _FALLBACK_BRAND and '企业门户' in text):
        errors.append('企业名称待确认，请补充企业名称')
    elif brand != _FALLBACK_BRAND and brand not in ''.join(page.title):
        errors.append('标题未包含企业名称：'+brand)
    for label, (href, attrs) in exam_links(text).items():
        a = page.links.get(label, {})
        if a.get('href') != href or a.get('target','_self') != ('_blank' if '_blank' in attrs else '_self'):
            errors.append('核对导航目标和打开方式：'+label)
    for src in page.images:
        if _is_reference_asset({'path':src},brand):
            errors.append('页面引用参考图：'+src)
    if re.search('图片滚动|滚动图片',text):
        clean = re.sub(r'<!--.*?-->', '', code, flags=re.S)
        if not (re.search(r'class="gallery-track".*?<img\b',clean,re.S)
                and re.search(r'\.gallery-track\s*\{[^}]*animation:\s*galleryMove',clean)
                and '@keyframes galleryMove' in clean):
            errors.append('未确认独立图片滚动，请在浏览器核对')
    return errors



def build_site_page(topic, assets, files=None):
    """根据中文需求文本与本地图片清单，确定性地生成企业门户首页。

    参数:
        topic: str - 用户的中文需求文本，例如包含品牌名、导航栏列表与交互要求。
        assets: list[dict] - 本地图片清单，每项形如
            {"path": "images/banner.jpg", "w": 1920, "h": 760, "bytes": 348454}。
            路径相对于输出 HTML 文件，使用正斜杠；只会使用清单中真实存在的图片。
        files: dict | None - 同级已存在文件映射（如 {"model.html": "..."}），
            用于判断 model.html 是否存在；可为 None。

    返回:
        (html: str, notes: list[str]) - 自包含 HTML 页面与简短中文说明。
    """
    text = topic if isinstance(topic, str) else ""
    brand = _extract_brand(text)
    usedcar = _is_usedcar(text) or _is_usedcar(brand)
    profile = None
    if not usedcar and not _is_transport_topic(text, brand):
        profile = _pick_industry_profile(text, brand)
        if profile and profile.get("id") in ("company", "group") and _is_usedcar(text + " " + brand):
            profile = None
    nav = _parse_nav(text, brand, profile)
    new_window = _wants_new_window(text)
    model_exists = _has_model_page(files)

    valid_assets = usable_assets(_normalize_assets(assets),brand,text)
    preferred = re.search(r'(?:指定轮播|指定横幅|指定Banner)[：:]([^。；\n]+)',text,re.I)
    picks = [x.strip().lower() for x in re.split('[、，,]',preferred[1])] if preferred else []
    explicit = [a for n in picks for a in valid_assets if a['basename'].lower()==n and not a['is_logo']]
    logo = _pick_logo(valid_assets)
    hero_slides = [{"image":a} for a in explicit[:3]] if preferred else _pick_hero(valid_assets)
    if not hero_slides: hero_slides = [{"image":None}]
    hero_assets = [slide["image"] for slide in hero_slides if slide["image"]]
    promo_assets, promo_count = _pick_promos(valid_assets, hero_assets)

    industry = "usedcar" if usedcar else "general"
    if profile and (profile["id"] == "group"
                    or re.search(r"经典门户|经典三栏|三栏门户|经典企业|效果图", text or "")):
        return finish_page(_build_classic_html(brand, nav, model_exists, logo, hero_slides, valid_assets, profile, text), text, valid_assets)
    return finish_page(_build_html(brand, nav, model_exists, new_window, logo, hero_slides, promo_assets, promo_count,
                       cities=_pick_cities(text, brand, profile), industry=industry, profile=profile, rules=exam_links(text)), text, valid_assets)
