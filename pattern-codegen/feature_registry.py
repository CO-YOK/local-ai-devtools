"""内置生成能力。界面和后端共享此表，不导入 Tk、模型或具体模板。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Mode:
    language: str
    tokens: int = 0
    extend_html: bool = False
    renderer: str = ""


MODES = {
    "c": Mode("c", 700),
    "web": Mode("html", 900, extend_html=True),
    "web_plain": Mode("html", 700, extend_html=True),
    "web_split": Mode("html", 700),
    "css": Mode("css", 600),
    "js": Mode("js", 600),
    "qa": Mode("text", 600),
    "site": Mode("html", renderer="site"),
    "vuedemo": Mode("html", renderer="vuedemo"),
}

# 风格 ID 保持与已保存的用户配置、HTTP 请求一致。顺序也是按钮顺序。
STYLES = {
    "css": ("HTML+CSS", "web"),
    "plain": ("纯 HTML", "web_plain"),
    "split": ("外链分文件", "web_split"),
    "vue": ("Vue 2", "web"),
    "vue3": ("Vue 3", "web"),
    "vuedemo": ("Vue 配套页", "vuedemo"),
    "site": ("企业模板·多行业", "site"),
    "boxes": ("盒模型", "web"),
}
if any(mode not in MODES or MODES[mode].language != "html" for _, mode in STYLES.values()):
    raise ValueError("网页风格必须指向已注册的 HTML 模式")

STYLE_NAME = {key: label for key, (label, mode) in STYLES.items()}
MODE_BY_STYLE = {key: mode for key, (label, mode) in STYLES.items()}
MAX_NEW = {key: spec.tokens for key, spec in MODES.items() if spec.tokens}
WEBISH = tuple(key for key in MAX_NEW if MODES[key].language == "html")
FENCE_LANG = {key: MODES[key].language for key in MAX_NEW if key != "qa"}
HTML_EXTS = (".html", ".htm")
JS_EXTS = (".js", ".mjs")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif")


def lang_by_ext(ext):
    e = ext.lower()
    if e in HTML_EXTS:
        return "html"
    if e == ".css":
        return "css"
    if e in JS_EXTS:
        return "js"
    return "c"
