"""网页需求与案例证据。案例只能提供题面已要求的技术建议。"""
from dataclasses import dataclass
import re
import sys


def exam_links(text):
    """有配套目标时同窗口打开，否则按原页刷新。"""
    rules = {}
    paired = bool(re.search(r'(?<![a-zA-Z0-9_.-])model\.html(?![a-zA-Z0-9_.-])', text, re.I))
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


# 分项查询词、案例证据和允许进入提示词的通用方法。绝不复制原题文字。
METHODS = {
    "layout": ("企业门户网站", r"门户|企业官网|企业网站", r"导航栏.*新闻栏", "按页头、导航、新闻、正文、版权分区"),
    "center": ("页面居中", r"页面居中|整体居中", r"margin\s*:[^;]*auto", "页面容器左右外边距设为 auto"),
    "navigation": ("导航栏均分", r"导航[^。；\n]{0,24}均分|均分导航", r"flex:\s*1", "导航父级用 flex，子项 flex:1"),
    "carousel": ("轮播图", r"轮播", r"setInterval", "定时切换当前图片索引"),
    "hover": ("鼠标悬停", r"hover|悬停|移入", r":hover", "用 :hover 设置题目指定的悬停效果"),
    "binding": ("Vue 双向绑定", r"双向绑定|v-model", r"v-model", "表单通过 v-model 绑定状态"),
    "computed": ("Vue 计算属性", r"计算属性|computed", r"computed", "派生值在 computed 中声明"),
    "watch": ("Vue 监听器", r"监听器|侦听器|\bwatch\b", r"监听器|侦听器|\bwatch\b", "通过 watch 响应状态变化并执行副作用"),
}


@dataclass
class SitePlan:
    labels: list
    links: dict
    modules: list
    query: str = ""

    @classmethod
    def parse(cls, text):
        m = re.search(r"导航(?:栏|菜单|项)?\s*(?:依次为|分别为|包含|包括|为|是|[：:])\s*[：:]?\s*([^。；;\n]+)", text)
        labels = []
        if m:
            parts = [x.strip(' “”"') for x in re.split('[、，,]', m[1])]
            if len(parts) >= 2 and not any(re.search("要求|链接|窗口|居中|均分|打开", x) for x in parts) \
                     and all(re.fullmatch(r'[\w· -]{1,16}', x) for x in parts):
                labels = list(dict.fromkeys(parts))
        return cls(labels, exam_links(text), [
            key for key, (_, trigger, _, _) in METHODS.items() if re.search(trigger, text, re.I)
        ], text)

    def navigation(self, defaults):
        items = list(self.labels or defaults)
        for label in self.links:
            if label in items:
                continue
            alias = {"网站首页": "首页", "公司简介": "关于我们"}.get(label)
            if alias in items and alias not in self.links and not self.labels:
                items[items.index(alias)] = label
            else:
                items.append(label)
        return items

    def references(self, search):
        refs = []
        if not self.modules:
            # 未识别的要求仍做相似案例检索，只返回来源，不注入未经筛选的代码。
            for hit in search(self.query, use="code", kind="web", top_k=1):
                refs.append(dict(id=hit["id"],source=hit["source"],kind="web",score=hit.get("score") or 0,
                                 title="相似案例（仅供核对）",module="related",points=[]))
        for key in self.modules:
            query, _, evidence, advice = METHODS[key]
            for hit in search(query, use="code", kind="web", top_k=4, min_score=0.05):
                body = "\n".join([hit.get("ref") or "", *(hit.get("points") or [])])
                if re.search(evidence, body, re.I):
                    refs.append(dict(id=hit["id"], source=hit["source"], kind="web",
                                     score=hit.get("score") or 0, title=query, module=key, points=[advice]))
                    break
        return refs


def prepare_reference(text, search, spec=None):
    """模板与独立盒模型导出共用。只从布局提取功能，不把导入的网页源码当作题面。"""
    parts = [text]
    if isinstance(spec, dict):
        parts.append(str(spec.get("requirement") or ""))
        for box in spec.get("boxes") or []:
            kind = box.get("type", "")
            parts.append("导航均分" if kind == "导航" else str(kind))
    plan = SitePlan.parse("\n".join(parts))
    try:
        hits = plan.references(search) if search else []
    except Exception as exc:
        print("[refs] 分项检索失败:", str(exc)[:120], file=sys.stderr)
        hits = []
    return plan, hits


def apply_methods(code, hits, text):
    """仅补充缺失的布局和交互规则，明确的题面设置优先。"""
    modules = {h["module"] for h in hits}
    css = []
    if "navigation" in modules and not re.search(r"不均分|非均分|不要均分", text):
        css.append("nav:not(.footer-nav) ul{display:flex}nav:not(.footer-nav) ul>li{flex:1;text-align:center}")
    if "hover" in modules and not re.search(r"(?:禁止|不需要|不要).{0,4}(?:悬停|hover)",text):
        match = re.search(r"(?:hover|悬停|移入)[^。；\n]{0,16}?([红蓝紫绿])色", text, re.I)
        if match and "背景" not in match[0]:
            css.append("nav a:hover{color:%s!important}" % dict(红="red",蓝="blue",紫="purple",绿="green")[match[1]])
    if "carousel" in modules and "setInterval" in code and "visibilitychange" not in code and "document.hidden" not in code:
        # Respect existing timers and controls. Never start a second interval.
        code = re.sub(r"(setInterval\(\s*(?:function\s*\(\)|\(\)\s*=>)\s*\{)(?=[^{}]{0,100}\b(?:show|next|slide)\s*\()",
                      r"\1if(document.hidden)return;",code,count=1)
    if css and "</head>" in code:
        code = code.replace("</head>",'<style data-site-methods>'+"".join(css)+'</style></head>',1)
    return code
