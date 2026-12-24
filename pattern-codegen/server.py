# -*- coding: utf-8 -*-
"""本地 AI 推理后端: /api/generate(整份) + /api/generate_stream(SSE 流式) + /api/cancel + /preview + /api/health;
模型与设备由 ai/runtime_config.json 决定(默认 0.5B+CPU)"""
import os
import sys
import io
import ctypes
import difflib
import assist
import json
import base64
import re
import shutil
import subprocess
import time
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import retrieval          # 知识库/题库是旁路增强，导入或检索失败都不能拖累生成
except Exception:
    retrieval = None

try:
    import assembler          # 考题型网页直接拼装，不走模型；导入失败就照旧走模型
except Exception:
    assembler = None

# 生成期由 _gen_lock 串行，所以这个开关按请求改写是安全的（A/B 不用再挪数据文件）
REF_BASE = os.environ.get("PCG_REFS", "1") != "0"
REFS = {"on": REF_BASE}

ROOT = os.path.dirname(os.path.abspath(__file__))
AI_DIR = os.path.join(ROOT, "ai")
from runtime_settings import read_runtime, _DEFAULT_RUNTIME, RUNTIME_CFG

RUNTIME = read_runtime()
MODEL_DIR = os.path.join(ROOT, RUNTIME["model_dir"])
DEVICE = RUNTIME["device"]
CACHE_DIR = os.path.join(AI_DIR, "hf-cache")

os.environ["HF_HOME"] = CACHE_DIR
os.environ["HF_MODULES_CACHE"] = os.path.join(CACHE_DIR, "modules")
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

# 加载权重时 transformers 用 tqdm 画进度条，它会去 flush sys.stdout；
# 后端被浮窗用 CREATE_NEW_CONSOLE 拉起时这个 flush 直接抛 OSError [Errno 22] Invalid argument，
# 模型加载整个失败（重定向到文件时不会犯，所以看着像"偶发"）。进度条没有存在价值，一律关掉。
os.environ["TQDM_DISABLE"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

# Windows GCC 对中文临时路径兼容性有限，优先使用有效的系统临时目录。
AI_TMP = os.path.join(AI_DIR, "tmp")
if os.name == "nt":
    for key in ("TEMP", "TMP", "TMPDIR"):
        candidate = os.environ.get(key, "")
        if (candidate.isascii() and os.path.splitdrive(candidate)[0]
                and os.path.isdir(candidate) and os.access(candidate, os.W_OK)):
            AI_TMP = candidate
            break
os.makedirs(AI_TMP, exist_ok=True)
os.environ["TMPDIR"] = AI_TMP
os.environ["TEMP"] = AI_TMP
os.environ["TMP"] = AI_TMP

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 9431

AI = {"state": "loading", "error": "", "model": "", "dir": RUNTIME["model_dir"], "device": DEVICE}
_gen_lock = threading.Lock()
_TOK = None
_MODEL = None

# /api/cancel 置位, _Stop 看到就提前收尾(生成是 greedy 的, 除了改题面没有别的办法让它换个结果,
# 所以"等不下去了"必须能真的停, 不能只是客户端不管了让 CPU 白烧 40 秒)
CANCEL = {"on": False}

# /preview 只吐这里存的内容：代码来自生成结果，外部 css/js 由浮窗把同目录文件内容推过来。
# 服务端不接受路径、不自己读盘——本机回环服务也不能变成任意文件读。
LAST_WEB = {"code": "", "mode": "", "ts": 0.0, "files": {}, "dir": "", "names": set(), "assets": []}
# 预览用图片也必须由浮窗显式上传（base64），后端只看内存里的这份白名单，不读项目目录。
PREVIEW_ASSETS = {}
PREVIEW_ASSET_MAX = 16 * 1024 * 1024       # 单张图上限 16MB
PREVIEW_ASSET_TOTAL = 40 * 1024 * 1024     # 一次上传总上限
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif")

PROMPTS = {
    "c": {
        "system": "你是一名严谨的 C 语言编程老师，为初学者编写可读性好、可直接编译运行的代码。",
        "user": ("请根据下面的题目写一个完整的 C 程序：\n"
                 "- 仅在题目明确要求输入时读取数据。固定输出题直接输出，禁止额外输入、提示和无关变量。需要输入时用 scanf_s 而不是 scanf"
                 "（VS2019 默认把 scanf 判为错误 C4996）；scanf_s 遇 %c、%s 时要在地址后"
                 "多传一个缓冲区大小参数，例如 scanf_s(\"%c\", &op, (unsigned)sizeof(op))\n"
                 "- 其余 CRT 函数也用安全版本或回避：不用 gets、strcpy、strcat、sprintf、itoa、fopen"
                 "（需要时改用 fgets、strncpy_s、sprintf_s、fopen_s 代替）；main 必须是 int main 且要 return 0\n"
                 "- 只用 VS2019 编得过的写法：不支持变长数组（int a[n] 报 C2057）和零长数组，"
                 "数组长度写字面量或 #define 的宏；用 bool/true/false 要 #include <stdbool.h>；"
                 "用 M_PI 要在 #include <math.h> 之前写 #define _USE_MATH_DEFINES；没有 <bits/stdc++.h>；"
                 "代码和括号必须是半角，全角标点只在字符串里出现\n"
                 "- 按题目要求输出结果\n"
                 "- 每个主要步骤前要有 // 中文注释（例如 // 读入数据、// 求最大值和最小值、"
                 "// 排序后输出），让初学者顺着注释就能看懂流程\n"
                 "- 只使用标准库 stdio.h（及题目明确需要的头文件）\n"
                 "- 代码放在一个 ```c 代码块里\n\n题目：\n"),
    },
    "web": {
        "system": "你是一名前端老师，编写结构清晰、样式完整的静态网页。",
        "user": ("请根据下面的题目写一个完整的 HTML 网页文件（HTML+CSS 综合）：\n"
                 "- 从 <!DOCTYPE html> 开始的完整文件\n"
                 "- CSS 全部写在 <style> 里，JS 写在 <script> 里；不引用任何远程资源（不用 CDN、在线图片、在线字体）\n"
                 "- 如果下面给了“本地图片素材”，优先用清单里的图片，写成 <img src=\"清单里的相对路径\" alt=\"描述\">；清单为空时才用纯色占位块或 CSS 渐变\n"
                 "- 必须有 <style> 块：至少给 body 设置背景色和字体，给 h1/p 等设置颜色、对齐、间距，让页面有明显的排版效果（即使题目没提到样式）\n"
                 "- 每个主要区块前要有中文注释说明区块作用（<!-- 导航区 --> 这类）\n"
                 "- 代码放在一个 ```html 代码块里\n\n题目：\n"),
    },
    "web_plain": {
        "system": "你是一名 HTML 入门课老师，只用最基础的标签编写页面结构，适合初学者学习纯 HTML 写法。",
        "user": ("请根据下面的题目写一个完整的 HTML 网页文件（纯 HTML，不用 CSS）：\n"
                 "- 从 <!DOCTYPE html> 开始的完整文件\n"
                 "- 只使用基础 HTML 标签（h1-h6、p、ul/ol/li、table、a、form 系列等），"
                 "不用 <style> 标签、不用 CSS 样式、不用 class；页面里绝对不允许出现任何 http:// 或 https:// 链接地址\n"
                 "- 如果下面给了“本地图片素材”，可以用 <img src=\"清单里的相对路径\" alt=\"描述\">；没有清单才不用 <img>\n"
                 "- 每个主要区块前要有中文注释（<!-- 导航区 --> 这类）说明区块作用\n"
                 "- 代码放在一个 ```html 代码块里\n\n题目：\n"),
    },
    # 引用式：HTML 只出结构与 class/id 名字，样式和脚本各走一个外部文件（配合 css / js 模式分次生成）
    "web_split": {
        "system": "你是一名前端老师，编写结构与样式、脚本分离的静态网页。",
        "user": ("请根据下面的题目只写 HTML 结构文件（样式和脚本放到外部文件里）：\n"
                 "- 从 <!DOCTYPE html> 开始的完整文件\n"
                 "- <head> 里写 <link rel=\"stylesheet\" href=\"style.css\">，"
                 "</body> 前写 <script src=\"app.js\"></script>，文件名就用这两个\n"
                 "- 本文件里不要写 <style>，不要写内联 style 属性，也不要写 <script> 里的代码\n"
                 "- 题面每一条都要在它对应的那个元素上方留一条锚点注释，格式：\n"
                 "  <!-- 1.导航 → style.css .active --> 或 <!-- 4.切换主题 → app.js #theme-toggle -->\n"
                 "  编号跟题面一致；写在选择器位置上的名字必须真的挂在标签上"
                 "（class=\"active\" 或 id=\"theme-toggle\"），不能只在注释里写\n"
                 "- 每个主要区块前要有中文注释说明区块作用（<!-- 导航区 --> 这类）\n"
                 "- 不引用任何 http:// 或 https:// 的外部资源；有“本地图片素材”时用清单里的图片，没有时用带背景色的占位块\n"
                 "- 代码放在一个 ```html 代码块里\n\n题目：\n"),
    },
    "css": {
        "system": "你是一名前端老师，为已有的 HTML 页面编写外部样式表。",
        "user": ("请根据下面的题目写一个完整的 CSS 样式表（只写样式，不写 HTML 标签）：\n"
                 "- 只输出 CSS 代码，放在一个 ```css 代码块里，不要带 <style> 标签\n"
                 "- 用选择器命中题目里的结构：标签名（body/h1/p/table）、类选择器 .xxx、id 选择器 #xxx\n"
                 "- 题目里每个效果都要有对应规则：居中用 margin: 0 auto 或 flex；悬停用 .xxx:hover；"
                 "表格隔行变色用 tbody tr:nth-child(even)；当前项高亮用 .active\n"
                 "- 会被 JS 切换的状态写成独立类规则（如 .dark-theme { … }），类名用简单的英文\n"
                 "- 每条规则前用 /* … */ 说明它对应题目里的哪一条\n"
                 "- 不引用任何 http:// 或 https:// 的外部资源（在线字体和远程图片都不要）；"
                 "“本地图片素材”里的图片可以写成 background-image: url(\"清单里的相对路径\")\n\n题目：\n"),
    },
    "js": {
        "system": "你是一名前端老师，为已有的 HTML 页面编写外部脚本，代码要初学者能看懂。",
        "user": ("请根据下面的题目写一个完整的 JavaScript 脚本（只写脚本，不写 HTML 标签）：\n"
                 "- 只输出 JS 代码，放在一个 ```js 代码块里，不要带 <script> 标签\n"
                 "- 用 document.getElementById('id') 或 document.querySelector('.类名') 取元素，"
                 "id 和 class 的名字要和题目描述的页面结构一致\n"
                 "- 事件用 addEventListener；不要用 document.body.style 逐条改样式，"
                 "需要切换状态时用 element.classList.toggle('类名')，那个类的样式在 CSS 文件里定义\n"
                 "- 每个函数前用 // 说明它实现题目里的哪一条\n"
                 "- 不用任何网络请求，不引入外部库\n\n题目：\n"),
    },
    "qa": {
        "system": "你是一名耐心的编程课老师，用简短的中文回答学生的提问。",
        "user": ("请回答下面这个问题：\n"
                 "- 用中文，三句话以内说完，第一句就给结论\n"
                 "- 不要写完整程序，不要分很多小节；要举例最多写三行代码\n"
                 "- 不确定就直说不确定，不要编造数字和事实\n\n问题：\n"),
    },
}
MAX_NEW = {"c": 700, "web": 900, "web_plain": 700, "web_split": 700, "css": 600, "js": 600,
           "qa": 600}

# 题型维度：跟 mode 正交。mode 管"产出哪种语言/什么文件"，form 管"答案是整份程序，
# 还是往题目给的骨架上补空 / 挑错"。判不出来一律 plain，行为跟没加这个维度时完全一样。
FORM_BLANK = re.compile(r"_{4,}|\(\s{4,}\)")
FORM_MARK = re.compile(r"题型\s*[:：]\s*(常规|填空|改错)")
FORM_FILL = re.compile(r"填空|补全|空缺")
FORM_FIX = re.compile(r"改错|找出.{0,10}错误|错误.{0,6}并改正|有不正确|错误的地方")
# 说明注释块的头一行，check_form 按它判"有没有交代为什么这么写"
FORM_NOTE = {"fill": "// ==== 填空说明 ====", "fix": "// ==== 改错说明 ===="}
SRC_HEAD = "题目给出的代码（除要求之处外逐行保持原样）："

# 填空/改错的作答约束。写在 HINTS 里不合适（HINTS 按题面关键词捞，这两类要按题型必给），
# 所以命中 form 时无条件注入。
FORM_RULES = {
    "fill": (
        "- 这是程序填空题：代码题目已经给全了，只在 ______ 处填内容。把填好的完整程序放进 ```c，"
        "除了各个空位，其余每一行（缩进、原有注释、printf 里的文字）都要跟题目给的一模一样，"
        "不要重写一遍、不要增删函数\n"
        "- 空位个数要跟题目里 ______ 的个数一样多，一个都不能漏\n"
        "- 代码最后加一段说明注释：先一行 // ==== 填空说明 ====，然后每个空一行，"
        "写成 // 第1空：填的内容 —— 为什么这么填（一句话）"),
    "fix": (
        "- 这是程序改错题：题目给的代码里有错，逐处改正后把完整程序放进 ```c。"
        "只改真写错的地方，没出错的行、变量名、缩进、输出格式和 printf 里的文字一律保持原样，"
        "题目说注释不用修改就一条注释都不许动\n"
        "- 先按这几类错点逐行扫：if/while 条件里把 == 写成 =、该 continue 的地方写成 break、"
        "循环边界差一个、格式符与变量类型不匹配、漏 & 或漏 sizeof、少头文件\n"
        "- 代码最后加一段说明注释：先一行 // ==== 改错说明 ====，然后每处错误一行，"
        "写成 // 错误1：原来错在哪 → 改成什么 → 为什么"),
}


def detect_form(mode, text):
    """填空/改错不看文件后缀：同一份 .c 骨架既可能是补空也可能是改错。
    手写「题型：填空」标记最优先，其次看卷面里的空位，再看改错字样。"""
    if mode != "c":
        return "plain"
    t = text or ""
    if RETRY_NOTE in t:
        t = t.split(RETRY_NOTE)[0]
    m = FORM_MARK.search(t)
    if m:
        return {"常规": "plain", "填空": "fill", "改错": "fix"}[m.group(1)]
    if FORM_BLANK.search(t) or FORM_FILL.search(t):
        return "fill"
    if FORM_FIX.search(t):
        return "fix"
    return "plain"


def with_src(text, src):
    """浮窗把注释块下面的正文当骨架送上来，填空/改错要把它并进题面才谈得上"逐行保持原样"。
    常规题不并：那时正文多半是上一版生成的答案，喂进去只会把模型带偏。
    只看题面给的信号，骨架里有没有 ______ 不算——那多半正是没清空的上一次卷面。"""
    t = text or ""
    src = (src or "").strip()[:20000]
    if not src or SRC_HEAD in t:
        return t
    mk = FORM_MARK.search(t)
    if mk:
        if mk.group(1) == "常规":
            return t
    elif not (FORM_BLANK.search(t) or FORM_FILL.search(t) or FORM_FIX.search(t)):
        return t
    return t.rstrip() + "\n\n" + SRC_HEAD + "\n" + src


def skeleton_of(text):
    """从题面里抠出那段原样代码（#include 起、最后一片 } 止）：填空/改错的验收要拿它对比。"""
    t = text or ""
    i = t.find(SRC_HEAD)
    if i >= 0:
        t = t[i + len(SRC_HEAD):]
    if i >= 0 and t.strip().endswith("}"):
        return t.strip()
    lines = t.splitlines()
    start = next((k for k, l in enumerate(lines) if l.strip().startswith("#include")), None)
    if start is None:
        return ""
    ends = [k for k, l in enumerate(lines) if l.strip().startswith("}")]
    return "\n".join(lines[start:(ends[-1] if ends else len(lines) - 1) + 1])


def _flat_lines(src):
    """去掉所有空白后的非空行，用来比对"这一行还在不在"（缩进改了不该算改写）"""
    return [re.sub(r"\s+", "", l) for l in (src or "").splitlines() if l.strip()]

# 小模型对"必须有 <style>"的指令遵循不稳, HTML+CSS 模式没出样式时补一段基础样式, 保证和纯 HTML 模式看得出区别
BASE_MARK = "/* 后端补的基础样式 */"

BASE_CSS = """    body { font-family: "Microsoft YaHei", Arial, sans-serif; margin: 0; background: #f4f6f8; color: #222; }
    h1, h2, h3 { color: #2b5aa6; }
    p, li { line-height: 1.6; }
    nav ul { list-style: none; margin: 0; padding: 0; display: flex; gap: 16px; background: #1f2430; }
    nav a { color: #fff; text-decoration: none; padding: 10px 14px; display: inline-block; }
    table { border-collapse: collapse; }
    th, td { border: 1px solid #999; padding: 6px 10px; }
    img { max-width: 100%; }
    footer { text-align: center; padding: 12px; color: #666; font-size: 14px; }
"""


def ensure_css(code):
    if re.search(r"<style", code, re.I):
        return code
    block = "    <style>\n" + BASE_MARK + "\n" + BASE_CSS + "    </style>\n"
    m = re.search(r"</head\s*>", code, re.I)
    if m:
        lead = "" if m.start() == 0 or code[m.start() - 1] == "\n" else "\n"
        return code[:m.start()] + lead + block + code[m.start():]
    m = re.search(r"<head[^>]*>\s*\n?", code, re.I)
    if m:
        return code[:m.end()] + "\n" + block + code[m.end():]
    return "<style>\n" + BASE_MARK + "\n" + BASE_CSS + "</style>\n" + code


# 小模型会把正文块误写进 <head> 又在 <body> 重复一遍, 浏览器隐式闭合 head 后整页渲染两遍。
# 确定性兜底: 把 head 里的 nav/main/footer/section/article 块移走(body 已有内容就删副本, 否则搬进 body)。
def fix_head_body(code):
    m = re.search(r"(<head[^>]*>)(.*?)(</head\s*>)", code, re.S | re.I)
    if not m:
        return code
    head_open, inner, head_close = m.group(1), m.group(2), m.group(3)
    removed, new_inner = [], inner
    BODY_TAGS = ("nav", "main", "footer", "section", "article", "header", "aside",
                 "h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "ul", "ol",
                 "table", "form", "button")
    for tag in BODY_TAGS:
        pat = r"\s*(?:<!--[^>]*-->\s*)?<%s\b.*?</%s\s*>" % (tag, tag)
        for mm in re.finditer(pat, new_inner, re.S | re.I):
            if re.search(r"<%s\b" % tag, mm.group(0)[mm.group(0).find(">") + 1:], re.I):
                continue  # 同名标签嵌套，匹配到的闭合点不可信，别动
            removed.append(mm.group(0).strip())
        new_inner = re.sub(pat, lambda m: m.group(0) if re.search(
            r"<%s\b" % tag, m.group(0)[m.group(0).find(">") + 1:], re.I) else "",
            new_inner, flags=re.S | re.I)
    if new_inner == inner:
        return code
    body_m = re.search(r"(<body[^>]*>)(.*?)(</body\s*>)", code, re.S | re.I)
    if body_m and re.search(r"\S", body_m.group(2)):
        return code[:m.start()] + head_open + new_inner + head_close + code[m.end():]
    if body_m:
        moved = "\n    ".join(removed)
        return (code[:m.start()] + head_open + new_inner + head_close + code[m.end():body_m.start()]
                + body_m.group(1) + "\n    " + moved + "\n" + body_m.group(3) + code[body_m.end():])
    moved = "\n".join(removed)
    code2 = code[:m.start()] + head_open + new_inner + head_close + code[m.end():]
    return re.sub(r"</html\s*>", "<body>\n" + moved + "\n</body>\n</html>", code2, count=1, flags=re.I)


# 小模型常写 <img src="images/xx.jpg">：同目录真有这张图就保留，远程或找不到的才换灰色占位块
IMG_PH = '<div class="imgph" style="width:220px;height:150px;background:#cfd8e3;display:inline-block"></div>'


def _dedup(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _img_src(tag):
    m = re.search(r"""src\s*=\s*["']([^"']+)["']""", tag, re.I)
    return m.group(1).strip() if m else ""


def _img_bound(tag):
    """Vue 的绑定写法（:src / v-bind:src / src="{{ x }}"）不是文件名，不能当图片路径处理。
    实测 0.5B 写 <img :src="imgUrl"> 时会被换成灰色占位块，v-bind 验收永远过不了。"""
    if re.search(r"""(?<![\w:-])(?::|v-bind:)src\s*=""", tag, re.I):
        return True
    src = _img_src(tag)
    return "{{" in src or "}}" in src


def _norm_path(p):
    p = (p or "").replace("\\", "/").strip()
    while p.startswith("./"):
        p = p[2:]
    return p.lower()


def _img_remote(src):
    """外链、data URI、空 src：一律当"同目录没有这张图"。"""
    if not src:
        return True
    low = src.lower()
    if low.startswith(("#", "javascript:", "about:", "blob:", "data:", "//")):
        return True
    return bool(re.match(r"[a-z][a-z0-9+.-]*:", low))


def _img_ok(src, names):
    if _img_remote(src) or names is None:
        return False
    return _norm_path(src.split("?")[0].split("#")[0]) in names


def keep_local_images(code, names=None):
    """同目录真实存在的图片原样保留；外链或清单里没有的换占位块。返回 (代码, 被换掉的 src)。"""
    dropped = []

    def sub(m):
        tag = m.group(0)
        if _img_bound(tag):
            return tag
        src = _img_src(tag)
        if _img_ok(src, names):
            return tag
        if src:
            dropped.append(src)
        return IMG_PH

    return re.sub(r"<img\b[^>]*>", sub, code, flags=re.I), dropped


def check_images(code, names=None):
    """浮窗报了文件清单才查：本地图片文件名不在清单里 → 漏项（代码里已被换成占位块）。"""
    if names is None:
        return []
    out = []
    for tag in re.findall(r"<img\b[^>]*>", code, flags=re.I):
        if _img_bound(tag):
            continue
        src = _img_src(tag)
        if src and not _img_remote(src) and _norm_path(src.split("?")[0].split("#")[0]) not in names:
            out.append("图片 %s 在同目录找不到（已换成占位块）" % src)
    return _dedup(out)[:2]


VUE_GLOBALS = {
    "true", "false", "null", "undefined", "this", "$event", "$index", "$el", "$refs", "$emit",
    "Math", "Number", "String", "Array", "Object", "Date", "JSON", "parseInt", "parseFloat",
    "isNaN", "console", "window", "document", "new", "typeof", "in", "of", "delete", "void",
}

VUE_CHECKS = [
    (r"双大括号|插值", r"{{[^{}]+}}", "Vue双大括号数据插值"),
    (r"v-bind|属性绑定", r"\s(?:v-bind:|:)[\w.-]+\s*=", "Vue v-bind属性绑定"),
    (r"v-on|事件绑定|点击", r"v-on:|@click\s*=", "Vue v-on事件绑定"),
    (r"v-if|条件渲染", r"v-if\s*=", "Vue v-if条件渲染"),
    (r"v-show|显示隐藏", r"v-show\s*=", "Vue v-show显示控制"),
    (r"v-for|列表渲染|循环渲染", r"v-for\s*=", "Vue v-for列表渲染"),
    (r"计算属性|computed", r"computed\s*[:(]", "Vue 计算属性 computed"),
    (r"监听器|监听属性|watch", r"watch\s*[:(]", "Vue 监听器 watch"),
    (r"指令", r"v-(?:bind|on|if|show|for|model)\s*=|:[\w.-]+\s*=|@click\s*=",
     "Vue 指令（v-bind/v-on/v-if/v-show/v-for 至少用一个）"),
]


def _strip_strings(expr):
    expr = re.sub(r"'(?:\\.|[^'\\])*'", " ", expr)
    expr = re.sub(r'"(?:\\.|[^"\\])*"', " ", expr)
    return expr


def _expr_idents(expr):
    """表达式里的标识符：去掉字符串、对象字面量的键名、.属性 访问和函数形参。"""
    e = _strip_strings(expr)
    e = re.sub(r"([{,]\s*)([A-Za-z_$][\w$]*)\s*:", r"\1 ", e)
    e = re.sub(r"\.\s*[A-Za-z_$][\w$]*", " ", e)
    e = re.sub(r"\(\s*[A-Za-z_$][\w$]*\s*(?:,\s*[A-Za-z_$][\w$]*\s*)*\)\s*=>", "( ) =>", e)
    e = re.sub(r"\bfunction\s*\([^)]*\)", "function ( )", e)
    e = re.sub(r"\b[A-Za-z_$][\w$]*\s*=>", " =>", e)
    return set(re.findall(r"[A-Za-z_$][\w$]*", e))


def vue_declared(code):
    """声明过的名字：data/computed/methods/watch/props 的键、v-for 别名、脚本里的函数与变量。"""
    body = re.sub(r"<style\b[^>]*>.*?</style>", " ", code, flags=re.S | re.I)
    names = set()
    for key in ("data", "computed", "methods", "watch", "props"):
        for m in re.finditer(key + r"\s*[:(]\s*(?:function\s*\(\s*\)\s*)?\{", body):
            depth, i = 1, m.end()
            while i < len(body) and depth:
                if body[i] == "{":
                    depth += 1
                elif body[i] == "}":
                    depth -= 1
                i += 1
            blk = body[m.end() - 1:i]
            names.update(re.findall(r"(?:^|[{,;\n]\s*)([A-Za-z_$][\w$]*)\s*[:(]", blk))
    names.update(re.findall(r"\bfunction\s+([A-Za-z_$][\w$]*)", body))
    names.update(re.findall(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)", body))
    for m in re.finditer(r"v-for\s*=\s*[\"']\s*\(?\s*([A-Za-z_$][\w$]*)\s*"
                         r"(?:,\s*([A-Za-z_$][\w$]*)\s*)?\)?\s+in\s", body):
        names.update(g for g in m.groups() if g)
    return names


def vue_used_names(code):
    """模板里 {{ }} 和指令属性值里用到的标识符（脚本和样式不算模板）。"""
    tpl = re.sub(r"<script\b[^>]*>.*?</script>", " ", code, flags=re.S | re.I)
    tpl = re.sub(r"<style\b[^>]*>.*?</style>", " ", tpl, flags=re.S | re.I)
    tpl = re.sub(r"<!--.*?-->", " ", tpl, flags=re.S)
    used = set()
    for expr in re.findall(r"{{(.*?)}}", tpl, flags=re.S):
        used |= _expr_idents(expr)
    # 带参数的绑定（@click / v-on:click / :src / v-bind:src / @keyup.enter）以前漏抓，
    # 于是 @click="没定义的方法" 这种整页空白的写法一直逃过验收
    attr = (r"""\s(?:(?:@|v-on:|v-bind:|:)[\w.:-]+|"""
            r"""v-(?:if|else-if|show|model|for|html|text)[\w.:-]*)\s*=\s*["']([^"']+)["']""")
    for expr in re.findall(attr, tpl):
        expr = re.sub(r"^\s*\(?\s*[A-Za-z_$][\w$]*\s*(?:,\s*[A-Za-z_$][\w$]*\s*)?\)?\s+(?:in|of)\s+",
                      "", expr)
        expr = re.sub(r"\|[^|]*$", "", expr)
        used |= _expr_idents(expr)
    return used


def vue_undeclared(code):
    """模板用了但没声明的名字 → Vue 渲染直接报错，整页空白（0.5B 最常见的死法）。"""
    bad = sorted(x for x in vue_used_names(code) - vue_declared(code) - VUE_GLOBALS
                 if not x.startswith(("$", "v-")) and x not in ("key", "ref", "slot"))
    return ["模板里用了未声明的标识符 %s（Vue 渲染报错，整页空白）" % x for x in bad[:2]]


def fix_vue_undeclared(code):
    """兜底：模板引用了没声明的名字时补一个占位声明。
    Vue 2 渲染时找不到名字会抛 ReferenceError，整个 #app 变成 <!---->（实测整页空白），
    补上占位至少保证页面能显示；真内容靠漏项提示让模型在下一轮补出来。验证通过才落。"""
    if not re.search(r"\bnew\s+Vue\s*\(", code):
        return code
    bad = sorted(x for x in vue_used_names(code) - vue_declared(code) - VUE_GLOBALS
                 if not x.startswith(("$", "v-")) and x not in ("key", "ref", "slot"))
    if not bad:
        return code
    handlers = set()
    for m in re.finditer(r"""\s(?:@|v-on:)[\w.:-]+\s*=\s*["']([^"']+)["']""", code):
        g = re.match(r"\s*([A-Za-z_$][\w$]*)\s*(?:\(|$)", m.group(1))
        if g:
            handlers.add(g.group(1))
    forsrc = set(re.findall(r"""v-for\s*=\s*["'][^"']*?\b(?:in|of)\s+([A-Za-z_$][\w$]*)""", code))
    cand = code
    meth = [x for x in bad if x in handlers]
    if meth:
        m = re.search(r"methods\s*:\s*\{", cand)
        if m:
            cand = cand[:m.end()] + "".join("%s() {}," % x for x in meth) + cand[m.end():]
    data = [x for x in bad if x not in handlers]
    if data:
        m = re.search(r"data\s*:\s*\{", cand) or re.search(r"data\s*\(\s*\)\s*\{\s*return\s*\{", cand)
        if m:
            stub = "".join("%s: %s," % (x, "[]" if x in forsrc else "''") for x in data)
            cand = cand[:m.end()] + stub + cand[m.end():]
    if cand == code or check_js_syntax(cand):
        return code
    return cand


def clean_assets(raw):
    """浮窗随请求推来的本地图片清单：只收图片扩展名、相对路径、不含 .. 的条目。
    后端不读盘，也不接受绝对路径；返回 [{path,w,h,bytes}]，顺序不变。"""
    out, seen = [], set()
    for item in raw or []:
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict):
            continue
        p = str(item.get("path") or "").strip().replace("\\", "/")
        while p.startswith("./"):
            p = p[2:]
        if not p or len(p) > 240 or p.startswith("/") or re.match(r"^[A-Za-z]:", p):
            continue
        parts = [x for x in p.split("/") if x not in ("", ".")]
        if not parts or any(x == ".." for x in parts):
            continue
        p = "/".join(parts)
        key = p.lower()
        if key in seen or not key.endswith(IMAGE_EXTS):
            continue
        seen.add(key)
        try:
            w = max(0, int(item.get("w") or 0))
            h = max(0, int(item.get("h") or 0))
            size = max(0, int(item.get("bytes") or 0))
        except (TypeError, ValueError):
            w = h = size = 0
        out.append({"path": p, "w": w, "h": h, "bytes": size})
        if len(out) >= 120:
            break
    return out


def normalize_asset_ref(ref, assets):
    """模型写的图片地址 → 清单里的真实相对路径；对不上就返回 None。
    模型很爱写 path/to/logo.png 或只写 logo.png，这里按 basename 唯一命中兜底。"""
    s = str(ref or "").strip()
    if not s or s.startswith(("http://", "https://", "//", "data:", "blob:", "#")):
        return None
    s = s.split("#", 1)[0].split("?", 1)[0].replace("\\", "/")
    s = unquote(s).lstrip("/")
    while s.startswith("./"):
        s = s[2:]
    exact = {a["path"].lower(): a["path"] for a in (assets or [])}
    if s.lower() in exact:
        return exact[s.lower()]
    base = s.split("/")[-1].lower()
    cands = [a["path"] for a in (assets or []) if a["path"].split("/")[-1].lower() == base]
    return cands[0] if len(cands) == 1 else None


def assets_block(assets):
    """拼进提示词的本地素材清单：路径 + 尺寸。清单只列，不读文件内容。"""
    assets = clean_assets(assets)
    if not assets:
        return ""
    lines = ["", "", "本地图片素材（只能用这些相对路径，直接写进 <img src=\"...\"> 或 url(...)；不要写 http(s) 或 CDN）："]
    for a in assets[:48]:
        size = " (%dx%d)" % (a["w"], a["h"]) if a["w"] and a["h"] else ""
        lines.append("- " + a["path"] + size)
    if len(assets) > 48:
        lines.append("- …其余 %d 张未列出，仍可使用" % (len(assets) - 48))
    lines.append("- 有清单时必须真的用上其中的图片：LOGO 用 logo 图、宽幅图用作 Banner/轮播、"
                 "小图用作缩略图或促销图；没有合适素材才用 CSS 渐变/纯色占位，不要编造不存在的路径。")
    return "\n".join(lines)


def check_asset_usage(mode, topic, code, assets):
    """题面要图片/LOGO/Banner 且本地有素材，结果里却一张都没链 → 当成漏项触发补做。"""
    if not assets or _mode_key(mode) not in ("web", "plain", "split", "css"):
        return []
    if not re.search(r"图片|图像|LOGO|图标|Banner|轮播|照片|插画|缩略图|banner", topic or "", re.I):
        return []
    low = (code or "").lower()
    if any(a["path"].lower() in low for a in assets):
        return []
    return ["生成警告：本地素材清单里有图片，但页面没有使用任何一张"]


# 小模型指令遵循不稳：按题面关键词注入一行"具体写法"，比笼统要求"写完整"有效
# （试过在系统提示里写"两个分支都要写出来"，模型改成刷 document.body.style 刷到截断）。
# 每条一行，最多注入 4 条，多了反而把模型带偏。
HINTS = [
    ("web", r"切换|再次|恢复|深浅|主题|显示.{0,6}隐藏",
     "- 状态切换：在 <style> 里写好 .类名 { ... }，JS 里用 element.classList.toggle('类名') 切换；"
     "不要在 JS 里逐条写 document.body.style.xxx"),
    ("web", r"点击|按下|按钮|触发",
     "- 点击交互：<button onclick=\"函数名()\">，函数写在 </body> 前的 <script> 里，"
     "取元素用 document.getElementById('id')，改文字用 .innerText"),
    ("web", r"居中|中间|水平",
     "- 居中：块级元素用 margin: 0 auto;，或用父级 display:flex; justify-content:center; align-items:center;"),
    ("web", r"鼠标|悬停|移上|划过|hover",
     "- 悬停效果写在 <style> 里用 .类名:hover 伪类（链接变蓝写 a:hover { color: blue; }），不要用 JS"),
    ("web", r"隔行|交替|奇偶",
     "- 表格隔行变色：写 tbody tr:nth-child(even) { background: #eee; }"),
    ("web", r"高亮|当前项|选中|激活",
     "- 当前项高亮：给那一项加 class=\"active\"，并在 <style> 里写 .active { color:#fff; background:#1f6feb; }"),
    ("web", r"表格",
     "- 表格结构：<table><tr><td>…</td></tr>…</table>；三行两列就是 3 个 <tr>、每个里 2 个 <td>"),
    ("web", r"导航|菜单|页脚|栏",
     "- 页面骨架：导航 <nav>、正文 <main>、页脚 <footer>，全部写在 <body> 里面，不要写进 <head>；"
     "导航项均分宽度写 nav ul { display:flex; } nav li { flex:1; text-align:center; }"),
    ("plain", r"导航|菜单|页脚|列表|表格",
     "- 只用基础标签：<nav> 里放 <ul><li><a>，表格用 <table><tr><td>，页脚用 <footer>"),
    ("split", r"样式|脚本|css|js|外部|分文件",
     "- HTML 里只放结构和 class/id 名字，样式写进 style.css、交互写进 app.js，两边类名要一致"),
    ("css", r"切换|深浅|主题|显示.{0,6}隐藏",
     "- 会被切换的状态写成独立类规则（如 .dark-theme { background: #222; }），别把颜色写在 JS 里"),
    ("css", r"居中|中间",
     "- 居中：块级元素 margin: 0 auto;，或父级 display:flex; justify-content:center; align-items:center;"),
    ("js", r"切换|再次|恢复|深浅|主题",
     "- 状态切换用 element.classList.toggle('类名')，不要比较 element.style.xxx，也不要逐条写 document.body.style"),
    ("js", r"点击|按下|按钮|提交",
     "- 事件绑定：document.getElementById('id').addEventListener('click', function () { … });"),
    ("c", r"三角|菱形|金字塔|图案|平行四边形|正方形|直角",
     "- 图形打印：外层 for 控制行 i（1..n），内层 for 控制列 j；直角三角形第 i 行打 i 个字符；"
     "菱形要分上半段(行数递增)和下半段(行数递减)两段循环"),
    ("web", r"方块|正方形|矩形|长方形",
     "- 题目说方块/矩形时不要写 border-radius，那样会画成圆"),
    ("c", r"三角|菱形|直角|图案|平行四边形|正方形",
     "- 图形要打印的字符写成 printf(\"* \");，不要写 printf(\"%c\", j)——那是打印编号，"
     "出来是不可见字符"),
    # "求和"两个字不能当触发词: q08 题面只有"遍历数组求和", 被注入累乘器写法后模型写出无关代码,
    # 还引用了不存在的变量, 直接编译失败(C2065)。只认阶乘/级数/累加/连加/前 N 项这类明确信号。
    ("c", r"阶乘|级数|累加|连加|前.{1,4}项|\d+\s*!",
     "- 累加器/累乘器在循环外初始化（int sum = 0; int fact = 1;），每轮先更新 fact 再加进 sum"),
    # 「排序」不能当求最值的触发词: 实测题面「冒泡排序。」被喂了求最值写法, 模型就真去算 max/min,
    # 排序本身反而没写。两类题各给各的提示。
    ("c", r"最大|最小|最值",
     "- 求最值：先给 max 赋第一个数的值，再逐个 if (a > max) max = a;"),
    ("c", r"排序|升序|降序|从小到大|从大到小|从低到高|从高到低|冒泡",
     "- 冒泡排序：外层 for (i = 0; i < n - 1; i++) 控制趟数，内层 for (j = 0; j < n - 1 - i; j++)，"
     "比较相邻的 a[j] 和 a[j+1]，升序就把大的往后换：int t = a[j]; a[j] = a[j+1]; a[j+1] = t;"
     " 排完再输出，别把原顺序直接打一遍"),
    ("c", r"素数|质数|偶数|奇数|整除|余数",
     "- 整除判断写成 x % n == 0；判素数用 for (i = 2; i < x; i++)，出现 x % i == 0 就不是素数"),
    ("web", r"超链接|新窗口|空链接|刷新当前|网站首页|联系我们",
     "- 超链接三种写法：空链接 <a href=\"#\">网站首页</a>；新窗口 <a href=\"gsjj.html\" target=\"_blank\">公司简介</a>；"
     "刷新当前页 <a href=\"\">联系我们</a>；悬停变蓝写 a:hover { color: blue; }"),
    ("web", r"轮播|幻灯片|自动切换图片|滚动文字|滚动图片|跑马灯|滚动公告",
     "- 轮播：<img id=\"banner\" src=\"images/banner1.jpg\">，用 setInterval 定时换 src；"
     "滚动文字用 <marquee>，滚动图片用 CSS @keyframes 动画"),
    ("web", r"图片|banner|图像|LOGO|logo",
     "- 图片写 <img src=\"images/文件名.jpg\" alt=\"\">，文件名必须是同目录里真实存在的图片，不要写外链"),
    ("web", r"表单|文本框|输入框|密码框|单选|复选|下拉|提交",
     "- 表单用 <form> 包起来，里面放 <input type=\"text|password|radio|checkbox\">、<select> 和 <input type=\"submit\">"),
]

# 生成后按题面关键词做静态验收：只查"该出现的东西有没有出现"，不判对错
CHECKS = [
    ("web", r"居中|中间|水平", r"margin:\s*0\s*auto|justify-content|align-items|text-align:\s*center", "居中样式"),
    ("web", r"鼠标|悬停|移上|划过", r":hover", "悬停 :hover"),
    ("web", r"隔行|交替|奇偶", r"nth-child", "隔行变色 nth-child"),
    ("web", r"高亮|当前项|选中|激活", r"class=[\"']active\b|class=[\"'][^\"']*\bactive", "当前项高亮(要有元素挂 class=\"active\")"),
    ("web", r"表格", r"<table", "表格 <table>"),
    ("web", r"导航|菜单", r"<nav|navbar|class=[\"']nav", "导航 <nav>"),
    ("web", r"页脚", r"<footer", "页脚 <footer>"),
    ("web", r"按钮", r"<button", "按钮 <button>"),
    ("web", r"点击|切换|再次|触发", r"<script|onclick|addEventListener", "交互脚本"),
    ("web", r"切换|再次|恢复|深浅|主题", r"classList|toggle|display\s*=|if\s*\(", "状态切换逻辑"),
    ("web", r"一级标题|标题显示|<h1|大标题|一个标题", r"<h1", "一级标题 <h1>"),
    ("web", r"一段文字|段落|正文中.{0,6}文字|一句话", r"<p\b", "段落 <p>"),
    ("web", r"表单|输入框|下拉框|复选框", r"<form|<input|<select|<textarea", "表单元素 <form>/<input>"),
    ("web", r"轮播图|轮播|幻灯片|走马灯", r"setInterval|setTimeout|@keyframes|animation", "轮播自动切换逻辑"),
    ("web", r"滚动文字|文字滚动|跑马灯", r"@keyframes|animation|setInterval|requestAnimationFrame", "滚动文字动画"),
    ("web", r"LOGO|网站标志", r"<img|imgph|logo", "LOGO 区域"),
    ("plain", r"表格", r"<table", "表格 <table>"),
    ("plain", r"导航|列表|菜单", r"<ul|<ol|<nav", "列表/导航"),
    ("split", r".", r"<link[^>]+rel=[\"']?stylesheet", "外部样式表 <link>"),
    ("split", r"点击|切换|按钮|交互|显示.{0,6}隐藏", r"<script[^>]+src=", "外部脚本 <script src>"),
    ("split", r"一级标题|大标题|一个标题", r"<h1", "一级标题 <h1>"),
    ("split", r"表格", r"<table", "表格 <table>"),
    ("css", r"居中|中间", r"margin:\s*0 auto|justify-content|align-items|text-align:\s*center", "居中样式"),
    ("css", r"鼠标|悬停|移上|划过", r":hover", "悬停 :hover"),
    ("css", r"隔行|交替|奇偶", r"nth-child", "隔行变色 nth-child"),
    ("css", r"切换|深浅|主题|再次|恢复", r"\.[\w-]+\s*[,{]", "可被切换的状态类"),
    ("css", r"表格", r"table|td|th", "表格样式"),
    ("js", r"切换|再次|恢复|深浅|主题|隐藏", r"classList|toggle|display\s*=|if\s*\(", "状态切换逻辑"),
    ("js", r"点击|按下|按钮|提交", r"addEventListener|onclick|on\s*=", "事件绑定"),
    ("js", r"标题|文字|内容", r"getElementById|querySelector|innerText|textContent", "取元素改内容"),
    ("c", r"三角|菱形|金字塔|图案|平行四边形|直角", r"for[ \t]*\(", "循环打印"),
    ("c", r"输入|从键盘|读入", r"scanf_s", "scanf_s 输入"),
    # 题面写了排序就得真排序：0.5B 会打一句「排序后输出：」再把原数组念一遍，光编译查不出来
    # 只查「有没有 [j+1]」会被删除时的移位 b[i]=b[i+1] 冒充，所以要求是「两个元素比大小」
    ("c", r"排序|升序|降序|从小到大|从大到小|从低到高|从高到低|冒泡",
     r"\[[^\]]{1,14}\][.\w]*\s*[<>]=?\s*\w+\s*\[[^\]]{1,14}\+\s*1\s*\]|\bswap\s*\(|\bqsort\s*\(",
     "排序实现（比较相邻两项并交换，别只把原顺序打一遍）"),
    # 光查「有没有 %」会被 "%d" 这种格式串糊过去，所以要求取余两边都是操作数
    ("c", r"素数|质数", r"\w\s*%\s*\w", "素数判断（要有取余试除）"),
    ("web", r"均分|等分|平均分配|等宽",
     r"flex\s*:\s*1|flex-grow\s*:\s*1|width\s*:\s*(?:20|25|33|50)\s*%", "导航项均分宽度（flex:1）"),
    ("web", r"新窗口|新标签", r"target\s*=\s*[\"']_blank", "新窗口打开（target=\"_blank\"）"),
    ("web", r"空链接|网站首页", r"href\s*=\s*[\"']#[\"']", "空链接（href=\"#\"）"),
    ("web", r"刷新当前|当前页刷新|刷新本页",
     r"href\s*=\s*[\"'][\"']|location\.reload", "刷新当前页（href=\"\"）"),
    ("web", r"轮播|幻灯片|自动切换图片", r"setInterval|setTimeout", "轮播定时器（setInterval）"),
    ("web", r"滚动文字|滚动图片|跑马灯|滚动公告",
     r"marquee|@keyframes|animation\s*:", "滚动效果（marquee 或 @keyframes）"),
    ("web", r"版权|页脚版权", r"版权|copyright", "版权声明"),
    ("web", r"表单|文本框|输入框|密码框|单选|复选|下拉",
     r"<form|<input|<select", "表单元素（<form>/<input>）"),
    ("web", r"图片|banner|图像", r"<img\b|imgph", "真实图片 <img>（用同目录真实文件名）"),
]


# (模式, 题面关键词, 代码里不该出现的写法, 出现也不算错的例外写法, 点名)
FORBID = [
    ("web", r"方块|正方形|矩形|长方形", r"border-radius", None, "方块被 border-radius 画成圆"),
    ("c", r"三角|菱形|直角|图案|平行四边形", r"printf\(\s*\"%c", r"\"\* ?\"|'\*'", "%c 打印编号会变乱码，应打印 '*'"),
    ("c", r".", r"\b(?:int|double|char|float)\s+\w+\s*\[\s*0\s*\]", None,
     "VS2019 不支持零长数组，长度要写实际大小"),
    ("c", r".", r"#include\s*<bits/stdc\+\+\.h>", None,
     "bits/stdc++.h 是 GCC 专有头，VS2019 没有，改成需要的具体头文件"),
    ("split", r".", r"<style", None, "外链模式下不该还有 <style>（样式应在 style.css 里）"),
    ("split", r".", r"\sstyle=[\"']", None, "外链模式下不该有内联 style 属性"),
]


WEBISH = ("web", "web_plain", "web_split")


VS_ROOTS = (r"C:\Program Files (x86)\Microsoft Visual Studio\2019",
          r"C:\Program Files\Microsoft Visual Studio\2019",
          r"C:\Program Files (x86)\Microsoft Visual Studio\2022",
          r"C:\Program Files\Microsoft Visual Studio\2022")
VS_EDS = ("Community", "Professional", "Enterprise", "BuildTools")
_VC = {"env": None, "cl": None, "tried": False}

# 只认这几条: 它们恰好对应"能编译但跑出来结果不对"的那几类。其余警告(连课本参考答案都带的
# C4996 安全函数之类)当噪音丢掉, 免得漏项被无关条目挤掉名额。
DIAG = [
    (r"C4473", "格式串参数不够（scanf_s 遇 %c、%s 要在地址后补缓冲区大小）"),
    (r"C4477|C4478", "格式串和参数类型不匹配（如 %.2f 传了 int，输出必错）"),
    (r"C4700|C4701|C4703", "用了未初始化的变量"),
    (r"C4715|C4716", "函数该有返回值却没 return"),
    (r"C4244|C4267", "赋值会丢精度或截断"),
    (r"C4101|C4189", "声明了却没用到（多半是漏了输出）"),
]


def vc_env():
    """跑一次 vcvars 把环境变量抓下来缓存: 重跑 vcvars 要 2~4 秒, 缓存后单次编译约 0.5 秒。
    必须先落一个 .bat 再 cmd /c —— 内联 call ... & set 在这台机器上拿不到 VS 变量(实测 114 个键里
    一个 VCTools/VSINSTALLDIR 都没有), 因为 vcvars 改的是它自己那个 cmd 实例的环境。"""
    if _VC["tried"]:
        return _VC["env"]
    _VC["tried"] = True
    for root in VS_ROOTS:
        if not os.path.isdir(root):
            continue
        for ed in VS_EDS:
            bat = os.path.join(root, ed, "VC", "Auxiliary", "Build", "vcvars64.bat")
            if not os.path.isfile(bat):
                continue
            probe = os.path.join(AI_TMP, "vc_probe.bat")
            try:
                with io.open(probe, "w", encoding="gbk", newline="\r\n") as stream:
                    stream.write('@echo off\ncall "%s" >nul\nset\n' % bat)
                r = subprocess.run(["cmd", "/c", probe], capture_output=True, text=True,
                                   timeout=180, encoding="gbk", errors="replace")
            except Exception:
                continue
            env = {}
            for ln in (r.stdout or "").splitlines():
                if "=" in ln:
                    k, v = ln.split("=", 1)
                    env[k] = v
            # set 输出的键名大小写不固定, 按不敏感找 PATH; 只认"能不能解析到 cl.exe"这一个硬指标
            pathk = next((k for k in env if k.upper() == "PATH"), None)
            # subprocess 在 Windows 上不按传入 env 的 PATH 找可执行文件, 必须存下 cl.exe 绝对路径
            cl = shutil.which("cl.exe", path=env[pathk]) if pathk else None
            if cl:
                _VC["env"] = env
                _VC["cl"] = cl
                print("[ai] 找到 VS 编译器, C 代码会真编译验收:", ed)
                return env
    print("[ai] 没找到 VS 编译器, 尝试 GCC 语法检查")
    return None


SCANF_ONE = re.compile(r'scanf_s\s*\(\s*"([^"]*)"\s*,\s*([^,()]+?)\s*\)')
FOPEN_DECL = re.compile(r"FILE\s*\*\s*(\w+)\s*=\s*fopen\s*\(([^;()]*(?:\([^()]*\))?[^;()]*)\)\s*;")
FOPEN_ASSIGN = re.compile(r"(?<!\*)\b(\w+)\s*=\s*fopen\s*\(([^;()]*(?:\([^()]*\))?[^;()]*)\)\s*;")
# 整行就是一条数组声明、方括号里是小写变量：变长数组。行首行尾都锚住，避免把 a[i] 之类的取值当声明
VLA_DECL = re.compile(r"(?m)^(?P<ind>[ \t]*)(?P<type>int|double|char|float)\s+(?P<name>\w+)"
                      r"\s*\[\s*(?P<size>[a-z_]\w*)\s*\](?P<tail>;[ \t]*(?://.*)?|)$")
PC_MAXN = "PC_MAXN"


def drop_unused_bool_header(code):
    """删掉没用的 #include <stdbool.h>。
    实测模型会凭空引这个头（填空卷面里一个 bool 都没有，输出第 2 行就是它），
    而填空题多一行 include 就等于改动了卷面。stdbool.h 只服务 bool/true/false，
    所以「代码里没有这三个词」就能确定它没用，删得掉；别的头没这么容易判，不动。"""
    if not re.search(r"#include\s*<stdbool\.h>", code or ""):
        return code
    body = re.sub(r"#include[^\n]*", "", code)
    if re.search(r"\b(?:bool|true|false)\b", body):
        return code
    return re.sub(r"(?m)^[ \t]*#include\s*<stdbool\.h>[^\n]*\n", "", code)


def fix_stdbool(code):
    """实测 VS2019 的 C 模式下 bool/true/false 不引头文件就编不过（C2065），而模型常直接写"""
    if not re.search(r"\b(?:bool|true|false)\b", code) or re.search(r"#include\s*<stdbool\.h>", code):
        return code
    lines = code.splitlines()
    last = [i for i, l in enumerate(lines) if l.strip().startswith("#include")]
    if not last:
        return code
    lines.insert(last[-1] + 1, "#include <stdbool.h>   /* 后端改的：VS2019 用 bool 要自己引这个头 */")
    return "\n".join(lines)


def fix_math_pi(code):
    """M_PI 在 MSVC 的 math.h 里默认不定义，要先 #define _USE_MATH_DEFINES（实测直接编不过）"""
    if "M_PI" not in code or "_USE_MATH_DEFINES" in code:
        return code
    m = re.search(r"(?m)^[ \t]*#include\s*<math\.h>", code)
    if not m:
        return code
    return (code[:m.start()] + "#define _USE_MATH_DEFINES   /* 后端改的：MSVC 要显式打开才有 M_PI */\n"
            + code[m.start():])


def fix_vla(code):
    """变长数组 VS2019 直接 C2057/C2133（实测），0.5B 明知故犯，所以后端改成固定上限：
    int a[n]; → int a[PC_MAXN];，并在读 n 的那行后面补一句夹断防越界，改动处留注释。
    找不到「n 从哪来」就整段不动（交给 FORBID 报给人看），免得改出语义不明的代码。"""
    hits = list(VLA_DECL.finditer(code))
    if not hits:
        return code
    sizes = sorted({m.group("size") for m in hits})
    for sv in sizes:
        has_scan = re.search(r"scanf_s\s*\([^)]*&\s*" + re.escape(sv) + r"\s*[,)]", code)
        has_lit = re.search(r"\bint\s+" + re.escape(sv) + r"\s*=\s*\d+", code)
        if not (has_scan or has_lit):
            return code
    out = []
    for line in code.splitlines():
        m = VLA_DECL.match(line.rstrip())
        if m:
            tail = m.group("tail") or ";"
            line = ("%s%s %s[%s]%s   /* 后端改的：VS2019 不支持变长数组 */"
                    % (m.group("ind"), m.group("type"), m.group("name"), PC_MAXN, tail))
        out.append(line)
    code = "\n".join(out)
    inc = list(re.finditer(r"(?m)^[ \t]*#include\s*<[^>]+>", code))
    anchor = inc[-1].end() if inc else code.find("\n") + 1
    code = (code[:anchor] + "\n#define %s 100   /* 后端改的：变长数组改固定上限 */" % PC_MAXN
            + code[anchor:])
    for sv in sizes:
        mm = re.search(r"scanf_s\s*\([^\n]*&\s*" + re.escape(sv) + r"\s*[,)]", code)
        if not mm:
            continue
        bol = code.rfind("\n", 0, mm.start()) + 1
        ind = re.match(r"[ \t]*", code[bol:]).group(0)
        eol = code.find("\n", mm.end())
        if eol < 0:
            eol = len(code)
        code = (code[:eol] + "\n%sif (%s > %s) %s = %s;   /* 后端改的：夹住个数防越界 */"
                % (ind, sv, PC_MAXN, sv, PC_MAXN) + code[eol:])
    return code


def fix_rand_seed(code):
    """rand() 前没 srand() 每次运行随机序列都一样（专升本卷面上算错）。骨架注释里写了也不听——
    t5 的 A/B 实测：把「用前先 srand」写进 bank 的 ref，B 臂 srand 仍是 False，它是靠不用 rand 绕过去的。
    所以直接补：main 的第一条语句插 srand((unsigned)time(NULL));，缺的头文件一起补。
    找不到 main 或已经有 srand 就整段不动（交给 check_c_semantics 报给人看）。"""
    if not re.search(r"\brand\s*\(", code) or re.search(r"\bsrand\s*\(", code):
        return code
    m = re.search(r"\bint\s+main\s*\([^)]*\)\s*\{", code)
    if not m:
        return code
    for h in ("stdlib.h", "time.h"):
        if not re.search(r"#include\s*<%s>" % re.escape(h), code):
            inc = list(re.finditer(r"(?m)^[ \t]*#include\s*<[^>]+>", code))
            anchor = inc[-1].end() if inc else 0
            code = (code[:anchor] + "\n#include <%s>   /* 后端改的：srand/rand 要用 */" % h
                    + code[anchor:])
            m = re.search(r"\bint\s+main\s*\([^)]*\)\s*\{", code)
            if not m:
                return code
    ind = re.match(r"[ \t]*", code[m.end() + 1:]).group(0) or "    "
    return (code[:m.end()] + "\n" + ind + "srand((unsigned)time(NULL));"
            "   /* 后端改的：rand() 要先播种，否则每次运行结果都一样 */" + code[m.end():])


ONLY_OUT_RE = re.compile(r"只(?:展示|显示|输出|打印|列出)([^；;。\n]{1,60})")
FIELD_LIST_RE = re.compile(r"字段[：:]([^\n。]{2,160})")
STRUCT_DEF_RE = re.compile(r"(?:typedef\s+)?struct\s*\w*\s*\{([^{}]*)\}", re.S)
MEMBER_RE = re.compile(r"(?m)^[ \t]*(?:unsigned\s+|signed\s+|long\s+|short\s+)*\w+\s+\*?\s*"
                       r"(\w+)\s*(?:\[\s*\w+\s*\])?\s*;")
PRINTF_CALL_RE = re.compile(r'printf\s*\(\s*"((?:[^"\\]|\\.)*)"\s*,([^;]*?)\)\s*;', re.S)
SPEC_RE = re.compile(r"%(?:%|[-+ #0]*[\d*]*(?:\.\d+)?[hlLjzt]*[cdiefgopsxn])")
MEMBER_ARG_RE = re.compile(r"\s*\w+(?:\s*\[[^\]]*\])?\s*(?:\.|->)\s*(\w+)\s*$")


def _split_args(s):
    """按顶层逗号切实参（sizeof(x) 这种括号里的逗号不算分隔）"""
    args, depth, cur = [], 0, ""
    for ch in s or "":
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth <= 0:
            args.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        args.append(cur)
    return [a.strip() for a in args]


def _only_out_labels(topic):
    m = ONLY_OUT_RE.search(topic or "")
    if not m:
        return []
    return [x.strip() for x in re.split(r"和|、|，|,|以及|与", m.group(1)) if x.strip()]


def _topic_field_labels(topic):
    m = FIELD_LIST_RE.search(topic or "")
    if not m:
        return []
    out = []
    for part in re.split(r"、|，|,", m.group(1)):
        lab = re.sub(r"[（(][^）)]*[）)]", "", part).strip()
        if lab:
            out.append(lab)
    return out


def _struct_members(code):
    m = STRUCT_DEF_RE.search(code or "")
    return MEMBER_RE.findall(m.group(1)) if m else []


def allowed_out_members(topic, code):
    """题面「字段：图书编号（int）、书名（字符串）…」与代码 struct 成员按声明顺序对齐，
    再用「输出只展示书名和图书价格」筛出允许打印的成员名。
    对不齐（题面没列字段 / 个数不等 / 没有「只展示」句）一律返回 None —— 宁可不动也不猜。"""
    labels, members, only = _topic_field_labels(topic), _struct_members(code), _only_out_labels(topic)
    if not only or not labels or not members or len(labels) != len(members):
        return None
    keep = {mem for lab, mem in zip(labels, members)
            if any(lab in o or o in lab for o in only)}
    return keep or None


def _prune_printf(fmt, args_s, keep, members):
    """把一条 printf 里不许输出的字段连同它前面那段标签文字一起删掉。
    只处理「每个实参都是 结构体变量.成员」的简单式子，混进 i+1 这类非成员实参就整条不动。"""
    args = _split_args(args_s)
    specs = [s for s in SPEC_RE.finditer(fmt) if s.group(0) != "%%"]
    if not args or len(specs) != len(args):
        return None
    mems = []
    for a in args:
        m = MEMBER_ARG_RE.match(a)
        if not m or m.group(1) not in members:
            return None
        mems.append(m.group(1))
    if len(mems) < 2:
        # 只提一个字段的 printf 基本是交互提示语（"Enter new price for book ID %d: "），
        # 裁了会把提示文字裁坏；「输出只展示 X 和 Y」管的是一次打整条记录的那种输出
        return None
    if all(m in keep for m in mems):
        return None
    prev, chunks = 0, []
    for s in specs:
        chunks.append((fmt[prev:s.start()], s.group(0)))
        prev = s.end()
    kept = [(lit, sp) for (lit, sp), mem in zip(chunks, mems) if mem in keep]
    if not kept:
        return None
    labels = [re.sub(r"^[\s,，、]+|[\s,，、]+$", "", lit) for lit, _ in kept]
    new_fmt = ", ".join(("%s %s" % (l, sp)).strip() if l else sp
                        for l, (_, sp) in zip(labels, kept))
    if "\\n" in fmt[prev:]:
        new_fmt += "\\n"
    new_args = ", ".join(a for a, mem in zip(args, mems) if mem in keep)
    return 'printf("%s", %s);' % (new_fmt, new_args)


def fix_output_fields(code, topic):
    """题面写了「输出只展示 X 和 Y」时，把多打的字段确定性裁掉。
    0.5B 教不会：t5 的 A/B 两臂里，题面原句 + bank 要点「仅输出书名和价格」都在提示词里，
    它照样 printf 五个字段全打，格式串一字不差。"""
    keep = allowed_out_members(topic, code)
    if not keep:
        return code
    members = _struct_members(code)
    out, last, hit = [], 0, 0
    for m in PRINTF_CALL_RE.finditer(code):
        new = _prune_printf(m.group(1), m.group(2), keep, members)
        if not new:
            continue
        out.append(code[last:m.start()])
        out.append(new + "   /* 后端改的：题面只要求输出 %s，多余字段删掉了 */"
                   % "、".join(_only_out_labels(topic)))
        last, hit = m.end(), hit + 1
    if not hit:
        return code
    out.append(code[last:])
    return "".join(out)


def check_output_fields(topic, code):
    """裁不动的时候（实参混了非成员、格式串与实参个数不符）如实报出来，别静默放过"""
    keep = allowed_out_members(topic, code)
    if not keep:
        return []
    members = _struct_members(code)
    bad = set()
    for m in PRINTF_CALL_RE.finditer(code or ""):
        args = _split_args(m.group(2))
        mems = [mm.group(1) for mm in (MEMBER_ARG_RE.match(a) for a in args) if mm]
        if len(mems) < 2:
            continue            # 单字段的提示语不算「输出图书信息」，见 _prune_printf
        for x in mems:
            if x in members and x not in keep:
                bad.add(x)
    if not bad:
        return []
    zh = dict(zip(_struct_members(code), _topic_field_labels(topic)))
    return ["输出字段超出题目要求（题面只要求输出 %s，代码里还打了 %s）"
            % ("、".join(_only_out_labels(topic)),
               "、".join(zh.get(b, b) for b in sorted(bad)))]


def post_c(code, topic=""):
    """有唯一正确答案的写法不指望 0.5B 听话, 直接改:
    ① scanf_s 的 %c / %s 必须在地址后再传缓冲区大小(只处理"一个转换符一个参数"的简单式子, 复杂的不碰);
    ② fopen → fopen_s(VS2019 默认报 C4996)。两处都在行尾留一条「后端改的」注释, 让人看得见改了什么。"""
    n_fix = [0]

    def one(m):
        fmt, arg = m.group(1), m.group(2).strip()
        convs = re.findall(r"%[-+ #0]*[\d*]*[hlLjzt]*([cdiefgopsxn])", fmt)
        if len(convs) != 1 or convs[0] not in ("c", "s") or arg.startswith("&") and "sizeof" in arg:
            return m.group(0)
        n_fix[0] += 1
        return ('scanf_s("%s", %s, (unsigned)sizeof(%s))'
                % (fmt, arg, arg.lstrip("&")) + "   /* 后端改的：scanf_s 的 %%%s 要带缓冲区大小 */" % convs[0])

    code = SCANF_ONE.sub(one, code)

    def decl(m):
        v, args = m.group(1), m.group(2).strip()
        return ("FILE *%s = NULL; fopen_s(&%s, %s);"
                % (v, v, args) + "   /* 后端改的：VS2019 下 fopen 会报 C4996, 改用 fopen_s */")

    def asg(m):
        v, args = m.group(1), m.group(2).strip()
        if v == "NULL":
            return m.group(0)
        return ("fopen_s(&%s, %s);" % (v, args) + "   /* 后端改的：fopen → fopen_s */")

    code = FOPEN_DECL.sub(decl, code)
    code = FOPEN_ASSIGN.sub(asg, code)
    code = drop_unused_bool_header(code)
    code = fix_stdbool(code)
    code = fix_math_pi(code)
    code = fix_vla(code)
    code = fix_rand_seed(code)
    code = fix_output_fields(code, topic)
    return code


RUN_TIMEOUT = 10


def build_c(code, ext=".c", stdin=None):
    """真编译一次，需要时把 exe 留下真跑一遍。
    原来只编译不运行：实测卷面那段错码 if(row = 3) 在 VS2019 下零警告过编译、跑起来死循环，
    光看编译器判不了"填空填对没有 / 错改干净没有"，所以运行结果必须回接。
    返回 (编译状态, 错误行, 编译器诊断漏项, 运行状态, 运行输出)。
    编译状态: ok / error / warning / off / timeout；运行状态: ok / fail / timeout / crash / skip"""
    env = vc_env()
    if env is None:
        gcc = shutil.which("gcc") if ext == ".c" else None
        if gcc:
            try:
                result = subprocess.run([gcc, "-std=c11", "-Wall", "-Wextra", "-fsyntax-only", "-x", "c", "-"],
                    input=code.encode("utf8"), capture_output=True, timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                return "timeout", [], [], "skip", ""
            except OSError:
                return "off", [], [], "skip", ""
            diagnostics = result.stderr.decode("utf8", "replace").splitlines()
            diagnostics = [line for line in diagnostics if line.strip()]
            errors = [line for line in diagnostics if re.search(r"\b(error|fatal error):", line)]
            warnings = [line for line in diagnostics if re.search(r"\bwarning:", line)]
            if result.returncode:
                return "error", (errors or diagnostics or ["GCC 语法检查失败"])[:4], warnings[:4], "skip", ""
            if warnings:
                return "warning", [], warnings[:4], "skip", ""
            return "ok", [], [], "skip", ""
        return "off", [], [], "skip", ""
    d = os.path.join(AI_TMP, "cc%d" % int(time.time() * 1000))
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, "prog" + ext)
    with io.open(src, "w", encoding="gbk", newline="\r\n") as stream:
        stream.write(code + "\n")
    try:
        r = subprocess.run([_VC["cl"] or "cl", "/nologo", "/W3", "/Fc" + os.path.join(d, "cl.txt"),
                            "/Fo" + os.path.join(d, "prog.obj"),
                            "/Fe" + os.path.join(d, "prog.exe"), src],
                           capture_output=True, text=True, timeout=90,
                           encoding="gbk", errors="replace", cwd=d, env=env)
        log = (r.stdout or "") + "\n" + (r.stderr or "")
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True)
        return "timeout", [str(e)[:150]], [], "skip", ""
    errs = sorted({m.group(0).strip()[:200] for m in re.finditer(
        # LNK 也得算错误：调了没定义的函数时 cl 报 error LNK2019 / fatal error LNK1120，
        # 只匹配 [AC] 开头的编译器错误码会把它判成"编译通过"，然后因为 exe 不存在误报成运行崩了
        r"[^\r\n]*(?:error|fatal error) (?:[AC]\d+|LNK\d+)[^\r\n]*", log)})
    miss = [label for pat, label in DIAG if re.search(pat, log)]
    state = "error" if errs else "ok"
    rstate, rout = "skip", ""
    if stdin is not None and not errs:
        # 空串也要跑：不喂输入正好看它会不会卡在 scanf 上，卡住就是死循环/等输入
        try:
            p = subprocess.run([os.path.join(d, "prog.exe")], input=stdin, capture_output=True,
                               timeout=RUN_TIMEOUT, text=True, encoding="gbk", errors="replace",
                               cwd=d, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            rout = (p.stdout or "") + ((p.stderr or "")[:200] if p.returncode else "")
            rstate = "ok" if p.returncode == 0 else "fail"
        except subprocess.TimeoutExpired:
            rstate = "timeout"
        except Exception as e:
            rstate, rout = "crash", str(e)[:150]
    shutil.rmtree(d, ignore_errors=True)
    return state, errs[:4], miss[:4], rstate, rout


def compile_check(code, ext=".c"):
    """只要编译结论的老接口（回归测试和离线检查都在用），编一次不运行"""
    st, errs, miss, _, _ = build_c(code, ext)
    return st, errs, miss


def sample_anchor(text):
    """判分锚点单独再查一次，不受「注入只取前 2 条」的预算限制。
    实测「冒泡排序。」检索前二是 L08-2 和 c10-5，带样例的 review-bubble-sort 排第三被挤掉，
    于是一道算错的题（输出 1 2 3 7 9）被判成「无漏项」。注入要省 token，判分不该省。"""
    if retrieval is None or not REFS["on"]:
        return None
    try:
        return answer_key(retrieval.search(text, use="code", kind="c", top_k=6, min_score=0.3))
    except Exception:
        return None


def out_match(stdout, expected):
    """期望输出按"每一行都得出现"比，不按整篇相等比：stdout 里夹着 printf 的提示语，
    整篇比会把对的判成错的；行内空白全抹掉，多个空格或制表符不算不一致。
    以 ! 开头的行是反向断言（出现了才算错），改错题"第3行不许输出"这类要求只能这么验。
    返回 (是否一致, 有问题的行)"""
    flat = re.sub(r"\s+", "", stdout or "")
    bad = []
    for ln in (expected or "").splitlines():
        n = re.sub(r"\s+", "", ln)
        if not n:
            continue
        if n.startswith("!"):
            if n[1:] and n[1:] in flat:
                bad.append(ln.strip())
        elif n not in flat:
            bad.append(ln.strip())
    return not bad, bad[:2]


def answer_key(refs):
    """题库命中够强且这条真备了样例时才拿它当验收锚点（bank 里 input/expected 一直空着没人用）。
    分两档：带 expected 的条目能判「输出对不对」，优先；只有 input 的条目（练习题那 19 条）
    退而求其次——喂真实输入至少能把「死循环 / 跑崩 / 等输入」这类问题暴露出来，
    比空 stdin 撞 EOF 循环强。混在一起按分数选会挑到只有 input 的那条（实测 L08-2 0.35 压过
    review-bubble-sort 0.30，一道算错的题因此没被比对）。"""
    best = None
    for want_expected in (True, False):
        for h in refs or []:
            if float(h.get("score") or 0) < 0.3:
                continue
            if want_expected and not h.get("expected"):
                continue
            if not want_expected and (h.get("expected") or not h.get("input")):
                continue
            if best is None or float(h.get("score") or 0) > float(best.get("score") or 0):
                best = h
        if best:
            break
    if not best:
        return None
    return {"id": best.get("id"), "input": best.get("input") or "",
            "expected": best.get("expected") or ""}


def _mode_key(mode):
    """提示注入与验收按这个分组走；split 单独一组，因为它的 HTML 里本来就没有样式"""
    if mode == "c":
        return "c"
    if mode == "web_plain":
        return "plain"
    if mode == "web_split":
        return "split"
    if mode in ("css", "js"):
        return mode
    return "web"


def topic_hints(mode, text):
    # 题面有 5 条以上要求（练习题1 的门户页就是）时放开到 6 条，否则永远只喂得进前 4 条
    text = text or ""
    n = max(len(re.findall(r"(?m)^\s*\d{1,2}\s*[.、．)）]", text)),
            text.count("；") + text.count(";") + 1)
    cap = 6 if n >= 5 else 4
    return [h for k, pat, h in HINTS if k == _mode_key(mode) and re.search(pat, text)][:cap]


def class_names_from_js(text):
    """仅采集实际传给 classList 的字符串，兼容压缩后的单行脚本。"""
    names = set()
    for method, args in re.findall(r'\bclassList\s*\.\s*(add|remove|toggle|contains|replace)\s*\(([^)]*)\)', text):
        values = args.split(",")
        for value in values[:1] if method in ("toggle","contains") else values:
            match = re.fullmatch(r"""\s*(['"])([a-zA-Z_][\w-]*)\1\s*""",value)
            if match:
                names.add(match[2])
    return names


def id_names_from_js(text):
    """JS 里 getElementById('x') / querySelector('#x') 引用的 id"""
    ids = set(re.findall(r"getElementById\(\s*[\'\"\`]([\w-]+)[\'\"\`]", text))
    ids.update(re.findall(r"querySelector\w*\(\s*[\'\"\`]#([\w-]+)[\'\"\`]", text))
    return ids


def check_cross(mode, code, files, names=None):
    """跨文件验收：样式/脚本被拆到 style.css、app.js 之后，单文件里查不到的对应关系在这里查。
    files 是浮窗从同目录读来的 {文件名: 内容}，没给就不查（不自己读盘）；
    names 是浮窗报上来的同目录文件清单（相对路径），用来放行 assets/ 下的运行库引用。"""
    miss = []
    files = files or {}
    if not files and names is None:
        return miss
    key = _mode_key(mode)
    css_all = "\n".join(v for k, v in files.items() if k.lower().endswith(".css"))
    js_all = "\n".join(v for k, v in files.items() if k.lower().endswith(".js"))
    if key in ("web", "plain", "split"):
        # 引用的外部文件在不在（浮窗只会上报真实存在的文件，缺了就是模型编了个文件名）
        for ref in sorted(set(re.findall(r"(?:href|src)=[\"']([\w./-]+\.(?:css|js))[\"']", code)))[:3]:
            base = ref.split("/")[-1].lower()
            ok = any(k.lower() == base for k in files)
            if not ok and names is not None:
                ok = _norm_path(ref) in names or base in names
            if not ok:
                miss.append("引用的 %s 在同目录不存在" % ref)
    if not files:
        return miss[:4]
    if key in ("web", "plain", "split"):
        # HTML 里 classList 的类名（少见但会出现）也顺带查一下
        html_js = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", code, re.S | re.I))
        pool = css_all + "\n" + code
        for cls in sorted(class_names_from_js(html_js))[:2]:
            if not re.search(r"\.%s[\s,{:>]" % re.escape(cls), pool):
                miss.append("JS 切换的 .%s 在样式表里没有定义" % cls)
    if key == "css":
        # 生成的样式表里，被 HTML 用到的类才有意义；HTML 里 classList 切换的类必须有规则
        html = "\n".join(v for k, v in files.items() if k.lower().endswith((".html", ".htm")))
        need = class_names_from_js(html)
        for cls in sorted(need)[:3]:
            if not re.search(r"\.%s[\s,{:>]" % re.escape(cls), code):
                miss.append("HTML 的 JS 会切换 .%s，但样式表里没有这条规则" % cls)
    if key == "js":
        html = "\n".join(v for k, v in files.items() if k.lower().endswith((".html", ".htm")))
        for i in sorted(id_names_from_js(code))[:3]:
            if html and not re.search(r"id=[\"']%s[\"']" % re.escape(i), html):
                miss.append("JS 取的 id=\"%s\" 在页面里不存在" % i)
        for cls in sorted(class_names_from_js(code))[:3]:
            if css_all and not re.search(r"\.%s[\s,{:>]" % re.escape(cls), css_all):
                miss.append("JS 切换的 .%s 在样式表里没有定义" % cls)
    return miss[:4]


# ---------- 样式/脚本写了却落不到元素上：静态一致性验收 ----------
SEL_SKIP = {"*", "html", "body", "root", "from", "to", "not"}


def _inline_scripts(code):
    """内联 <script> 的正文；带 src 的外链脚本、json 之类非 JS 类型的不算。"""
    out = []
    for m in re.finditer(r"<script\b([^>]*)>(.*?)</script>", code or "", re.S | re.I):
        attrs, body = m.group(1), m.group(2)
        if re.search(r"\bsrc\s*=", attrs, re.I):
            continue
        t = re.search(r"""type\s*=\s*["']?([^"'\s>]+)""", attrs, re.I)
        if t and t.group(1).lower() not in ("text/javascript", "application/javascript",
                                            "module", "text/babel", "javascript"):
            continue
        out.append(body)
    return out


def _split_web(code):
    """一份网页拆成 (纯 HTML, 内联脚本, 内联样式)。注释先剥掉，免得题面里的写法被当成代码；
    后端自己补的基础样式带 BASE_MARK，验收时不参与（否则没表格的页面也会被报缺 <table>）。"""
    code = code or ""
    css = "\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", code, re.S | re.I))
    i = css.find(BASE_MARK)
    if i >= 0:
        css = css[:i]
    js = "\n".join(_inline_scripts(code))
    html = re.sub(r"<style\b[^>]*>.*?</style>", " ", code, flags=re.S | re.I)
    html = re.sub(r"<script\b[^>]*>.*?</script>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.S)
    return html, js, css


def _open_tags(html):
    """[(标签名, 属性串)]，只认真正的开始标签——题面里的纯文本不算。"""
    return [(m.group(1).lower(), m.group(2)) for m in
            re.finditer(r"<([A-Za-z][\w-]*)((?:\"[^\"]*\"|'[^']*'|[^>\"'])*)>", html)]


def _html_hooks(html):
    """页面上真实存在的标签名、class、id（Vue 的 :class / v-bind:class 这类动态绑定不算）。"""
    tags, classes, ids = set(), set(), set()
    for name, attrs in _open_tags(html):
        tags.add(name)
        for a, b in re.findall(r"""(?<![\w:-])class\s*=\s*(?:"([^"]*)"|'([^']*)')""", attrs, re.I):
            classes.update((a or b).split())
        for a, b in re.findall(r"""(?<![\w:-])id\s*=\s*(?:"([^"]*)"|'([^']*)')""", attrs, re.I):
            ids.add(a or b)
    return tags, classes, ids


def _css_selectors(css):
    """样式表里所有选择器（@ 规则的外壳跳过，它里面的规则照样拆出来）。"""
    css = re.sub(r"/\*.*?\*/", " ", css or "", flags=re.S)
    out = []
    for m in re.finditer(r"([^{}]+)\{", css):
        sel = m.group(1).strip()
        if sel.startswith("@"):
            continue
        out.extend(x.strip() for x in sel.split(",") if x.strip())
    return out


def _sel_parts(sel):
    """选择器里的标签名 / class / id：伪类、伪元素、属性选择器先剥掉，再按组合符拆。"""
    s = re.sub(r"::?[A-Za-z-]+(\([^)]*\))?", " ", sel)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    tags, cls, ids = set(), set(), set()
    for part in re.split(r"[\s>+~]+", s):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^([A-Za-z][\w-]*)", part)
        if m:
            tags.add(m.group(1).lower())
        cls.update(re.findall(r"\.([A-Za-z_][\w-]*)", part))
        ids.update(re.findall(r"#([A-Za-z_][\w-]*)", part))
    return tags, cls, ids


def check_css_hooks(code):
    """样式里用到的标签在页面上不存在 → 这条样式一条都生效不了。
    0.5B 的典型错法：样式写 nav ul / nav li，导航却写成 <div class="nav">（实测三轮都这样）。"""
    html, js, css = _split_web(code)
    if not css.strip():
        return []
    tags, classes, ids = _html_hooks(html)
    miss, seen = [], set()
    for sel in _css_selectors(css):
        for name in sorted(_sel_parts(sel)[0]):
            if name in seen or name in SEL_SKIP:
                continue
            seen.add(name)
            if name in tags or re.search(r"<%s\b" % re.escape(name), js, re.I):
                continue
            miss.append("样式 %s 里的 <%s> 在页面上不存在，这条样式不会生效" % (sel[:24], name))
    return miss[:2]


def check_js_targets(code):
    """脚本里 getElementById / querySelector 取的元素在页面上不存在 → 一跑就报错，后面的全不执行。"""
    html, js, css = _split_web(code)
    if not js.strip():
        return []
    tags, classes, ids = _html_hooks(html)
    miss = []
    for i in sorted(set(re.findall(r"""getElementById\(\s*["']([\w-]+)["']""", js))):
        if i in ids or re.search(r"""id\s*=\s*["'][^"']*\b%s\b""" % re.escape(i), js):
            continue
        miss.append("JS 取的 id=\"%s\" 在页面里不存在" % i)
    sels = set(re.findall(r"""querySelector(?:All)?\(\s*["']([^"']+)["']""", js))
    sels |= {"." + x for x in re.findall(r"""getElementsByClassName\(\s*["']([\w-]+)["']""", js)}
    sels |= set(re.findall(r"""getElementsByTagName\(\s*["']([\w-]+)["']""", js))
    for sel in sorted(sels):
        for one in sel.split(","):
            m = re.match(r"^([.#]?)([A-Za-z_][\w-]*)$", one.strip())
            if not m:
                continue
            kind, name = m.group(1), m.group(2)
            if kind == "#":
                if name in ids or re.search(r"""id\s*=\s*["'][^"']*\b%s\b""" % re.escape(name), js):
                    continue
                miss.append("JS 取的 #%s 在页面里不存在" % name)
            elif kind == ".":
                if name in classes or re.search(r"""class\s*=\s*["'][^"']*\b%s\b""" % re.escape(name), js) \
                        or re.search(r"""classList\.\w+\(\s*["']%s["']""" % re.escape(name), js):
                    continue
                miss.append("JS 取的 .%s 在页面里不存在" % name)
            else:
                if name.lower() in tags or re.search(r"<%s\b" % re.escape(name), js, re.I):
                    continue
                miss.append("JS 取的 <%s> 在页面里不存在" % name)
    return _dedup(miss)[:2]


_NODE = {"path": None, "tried": False}


def _node_exe():
    """本机 node（只用来做 --check 语法校验）；没有就返回 None，语法验收整体跳过。"""
    if not _NODE["tried"]:
        _NODE["tried"] = True
        p = shutil.which("node") or shutil.which("node.exe")
        if not p:
            for c in (r"C:\Program Files\nodejs\node.exe",
                      r"C:\Program Files (x86)\nodejs\node.exe"):
                if os.path.isfile(c):
                    p = c
                    break
        _NODE["path"] = p
    return _NODE["path"]


def check_js_syntax(code, standalone=False):
    """内联脚本过一遍 node --check。语法错的脚本整段不执行，页面看着有结构其实全废，
    而正则验收看不出来（实测 0.5B 会写出 duration: 2s 这种带单位的数字）。"""
    node = _node_exe()
    if not node:
        return []
    scripts = [code] if standalone else [b for b in _inline_scripts(code) if b.strip()]
    if not scripts:
        return []
    out = []
    d = os.path.join(AI_TMP, "js%d" % int(time.time() * 1000))
    try:
        os.makedirs(d, exist_ok=True)
        for i, body in enumerate(scripts):
            ext = ".mjs" if re.search(r"(?m)^\s*(?:import|export)\s", body) else ".js"
            fp = os.path.join(d, "s%d%s" % (i, ext))
            with io.open(fp, "w", encoding="utf-8", newline="\n") as f:
                f.write(body)
            try:
                r = subprocess.run([node, "--check", fp], capture_output=True, text=True,
                                   timeout=20, encoding="utf-8", errors="replace",
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                continue
            if r.returncode == 0:
                continue
            err = r.stderr or ""
            line = re.search(r"\.m?js:(\d+)", err)
            msg = re.search(r"(?m)^\s*(\w*Error\s*:\s*.+)$", err)
            out.append("脚本语法错误（脚本第 %s 行：%s）"
                       % (line.group(1) if line else "?",
                          (msg.group(1).strip()[:60] if msg else "语法错误")))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return _dedup(out)[:2]


_JS_TMP_N = [0]


def _js_tmp():
    _JS_TMP_N[0] += 1
    return os.path.join(AI_TMP, "js%d_%d" % (int(time.time() * 1000), _JS_TMP_N[0]))


def _js_ok(body):
    """单段脚本能不能过 node --check；没装 node 或跑不起来一律当通过（不误改）。"""
    node = _node_exe()
    if not node:
        return True
    d = _js_tmp()
    try:
        os.makedirs(d, exist_ok=True)
        ext = ".mjs" if re.search(r"(?m)^\s*(?:import|export)\s", body) else ".js"
        fp = os.path.join(d, "s" + ext)
        with io.open(fp, "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
        r = subprocess.run([node, "--check", fp], capture_output=True, text=True, timeout=20,
                           encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except Exception:
        return True
    finally:
        shutil.rmtree(d, ignore_errors=True)


JS_UNIT_RE = re.compile(r"([\w$)\]]\s*[:=]\s*)(\d+(?:\.\d+)?)"
                        r"(rem|px|ms|em|deg|vh|vw|pt|s|%)(?=[;,)\}\s]|$)")


def fix_js_syntax(code):
    """脚本里写了带单位的数字（duration = 2s）——0.5B 的固定错法，整段脚本因此不执行。
    补成字符串后必须过一遍 node --check 才落盘；修不好就原样返回，照样报漏项。"""
    if not _node_exe():
        return code
    parts, pos, changed = [], 0, False
    for m in re.finditer(r"(<script\b[^>]*>)(.*?)(</script>)", code, re.S | re.I):
        if re.search(r"\bsrc\s*=", m.group(1), re.I):
            continue
        body = m.group(2)
        if not body.strip() or _js_ok(body):
            continue
        cand = JS_UNIT_RE.sub(r"\1'\2\3'", body)
        if cand != body and _js_ok(cand):
            parts.append(code[pos:m.start(2)])
            parts.append(cand)
            pos = m.end(2)
            changed = True
    if not changed:
        return code
    parts.append(code[pos:])
    return "".join(parts)


def fix_selector_hooks(code):
    """样式写了却落不到元素上时做两刀确定性修补（只在名字完全对上的窄条件下动，重复跑不会二次改动）：
    1) 样式里有 .nav 规则、页面上有 <nav> 却没挂 class="nav" → 给它挂上；
    2) 样式用 nav ul 这种标签选择器、页面上没有 <nav> 但有 class="nav" → 选择器改成 .nav ul。"""
    blocks = list(re.finditer(r"(<style\b[^>]*>)(.*?)(</style>)", code, re.S | re.I))
    if not blocks:
        return code
    html = re.sub(r"<style\b[^>]*>.*?</style>", " ", code, flags=re.S | re.I)
    html = re.sub(r"<script\b[^>]*>.*?</script>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.S)
    tags, classes, ids = _html_hooks(html)
    css = "\n".join(m.group(2) for m in blocks)
    css_names = set(re.findall(r"\.([A-Za-z_][\w-]*)", re.sub(r"/\*.*?\*/", " ", css, flags=re.S)))
    for name in sorted(css_names):
        if name.lower() not in tags or name in classes or name.lower() in SEL_SKIP:
            continue
        m = re.search(r"<%s\b(?:\"[^\"]*\"|'[^']*'|[^>\"'])*>" % re.escape(name), code, re.I)
        if not m:
            continue
        tag = m.group(0)
        if re.search(r"(?<![\w:-])class\s*=", tag, re.I):
            continue
        if tag.rstrip().endswith("/>"):
            new_tag = tag.rstrip()[:-2].rstrip() + ' class="%s" />' % name
        else:
            new_tag = tag[:-1].rstrip() + ' class="%s">' % name
        code = code[:m.start()] + new_tag + code[m.end():]
        classes.add(name)
    sel_tags = set()
    for sel in _css_selectors(css):
        sel_tags |= _sel_parts(sel)[0]
    todo = {t for t in sel_tags if t not in tags and t not in SEL_SKIP and t in classes}
    if not todo:
        return code

    def fix_sel(mm):
        sel = mm.group(1)
        if sel.strip().startswith("@"):
            return mm.group(0)
        for t in sorted(todo):
            sel = re.sub(r"(?<![\w.#-])%s(?![\w-])" % re.escape(t), "." + t, sel)
        return sel + "{"

    def fix_block(m):
        return m.group(1) + re.sub(r"([^{}]+)\{", fix_sel, m.group(2)) + m.group(3)

    return re.sub(r"(<style\b[^>]*>)(.*?)(</style>)", fix_block, code, flags=re.S | re.I)


CIRC = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮"
ANCHOR_RE = re.compile(r"<!--\s*([%s]|\d{1,2})\s*[.、)）:：]?\s*(.*?)\s*→\s*(style\.css|app\.js)\s+([#.][\w-]+)[^>]*-->"
                       % CIRC, re.S | re.I)
JS_KW = r"点击|切换|显示|隐藏|输入|提交|校验|计时|增删|拖|展开|提示|排序"


def topic_items(topic, cap=12):
    """题面里的编号条目 [(1, '…'), (2, '…')]；没编号就返回空（不猜）"""
    out = []
    for line in topic.splitlines():
        m = re.match(r"^(\d{1,2})\s*[.、)）:：]\s*(.+)$", line.strip())
        if m and m.group(2).strip():
            out.append((int(m.group(1)), m.group(2).strip()))
    return out[:cap]


def _num(t):
    return CIRC.index(t) + 1 if t in CIRC else int(t)


def has_selector(code, sel):
    """选择器要真的挂在标签上：class 按空格分词精确比，避免 .theme 命中 my-theme"""
    attr, val = ("class", sel[1:]) if sel.startswith(".") else ("id", sel[1:])
    pat = attr + '="([^"]*)"|' + attr + "='([^']*)'"
    for m in re.finditer(pat, code, re.I):
        val_got = m.group(1) if m.group(1) is not None else m.group(2)
        if val in val_got.split():
            return True
    return False


CARRIERS = [
    (r"导航|菜单", r"<nav|class=[^>]*nav", "导航 <nav>"),
    (r"按钮|按键", r"<button", "按钮 <button>"),
    (r"表格", r"<table", "表格 <table>"),
    (r"一级标题|大标题|标题", r"<h[123]", "标题 <h1>~<h3>"),
    (r"一段文字|段落|正文文字", r"<p[ >]", "段落 <p>"),
    (r"链接", r"<a[ >]", "链接 <a>"),
    (r"列表|条目", r"<ul|<ol", "列表 <ul>/<ol>"),
    (r"输入框|表单|文本框", r"<input|<form|<textarea", "输入框 <input>"),
    (r"图片|头像|图位", r"<img|imgph", "图片元素或占位块"),
]


def check_carriers(topic, code):
    """题面每条点名的对象，页面里必须有承载元素。0.5B 经常整条漏掉（比如"红色方块"
    在 HTML 里根本不存在），漏了的话 style.css/app.js 再怎么写都无处施加。"""
    miss = []
    for num, text in topic_items(topic):
        for kw, need, label in CARRIERS:
            if re.search(kw, text) and not re.search(need, code, re.I):
                miss.append("第 %d 条要%s，但页面里没有承载元素" % (num, label))
                break
    return miss[:4]


def check_hooks(topic, code):
    """题面每条要样式或交互的要求，页面里都得有一个能挂的 class/id。
    钩子不够就说明有条目被整条漏掉（0.5B 常干这事，比如"红色方块"在 HTML 里根本不存在）。
    抽象对象（方块/色块）没法按标签精确核对，这里用数量兜底，宁可提示也不假阴性。"""
    items = topic_items(topic)
    need = sum(1 for _, text in items if re.search(
        r"居中|颜色|背景|高亮|悬停|hover|圆角|边框|字号|排版|对齐|点击|切换|显示|隐藏|输入|提交", text))
    hooks = set()
    vals = []      # 只取引号里的属性值：\S+ 在标签之间没有空格的 HTML 上会一路吞到后面标签，凑出假钩子
    for m in re.finditer('(?:class|id)="([^"]*)"', code):
        vals.append(m.group(1))
    for m in re.finditer("(?:class|id)='([^']*)'", code):
        vals.append(m.group(1))
    for v in vals:
        for tok in re.split(r"[^A-Za-z0-9_-]+", v):
            if tok and not tok.isdigit():     # 单个字母的 id 也算钩子，别按长度误丢
                hooks.add(tok.lower())
    # 多条要求可以共用一个元素（比如"居中"和"悬停变蓝"都落在方块上），
    # 所以只在钩子明显不够时提示，别把正常写法说成漏项
    if need >= 3 and len(hooks) < need - 1:
        return ["题面有 %d 条要样式/交互，页面里只有 %d 个 class/id 可挂（每条要各留一个元素）"
                % (need, len(hooks))]
    return []


def check_anchors(topic, code):
    """外链模式的契约核对：每条题面要有锚点注释，锚点里的选择器要真的挂在元素上。
    0.5B 常把整条要求（比如"红色方块"）从 HTML 里漏掉，光查标签在不在查不到；
    锚点逼它写明"这条落在哪个元素上"，漏了就能点名，顺带派生出每个外部文件要做哪几条。"""
    items = topic_items(topic)
    if not items:
        return [], {}
    anchors = {}
    for m in ANCHOR_RE.finditer(code):
        anchors[_num(m.group(1))] = (m.group(3).lower(), m.group(4))
    miss, plan = [], {"style.css": [], "app.js": []}
    for num, text in items:
        if num not in anchors:
            miss.append("第 %d 条没有锚点注释（没留承载元素）：%s" % (num, text[:16]))
            f, sel = guess_file(text), None
        else:
            f, sel = anchors[num]
            if not has_selector(code, sel):
                attr = "class" if sel.startswith(".") else "id"
                miss.append("第 %d 条的 %s 没挂在标签上（缺 %s）" % (num, sel, attr))
        plan.setdefault(f, []).append("%d.%s" % (num, text[:22]))
    return miss[:4], {k: v for k, v in plan.items() if v}


def guess_file(text):
    """没锚点时按关键词兜底分类：交互归 app.js，样式归 style.css，都不像就归 style.css"""
    return "app.js" if re.search(JS_KW, text) else "style.css"


def _canon(line):
    """差异比对用的归一行：抹掉行尾注释、全部空白和挂在行尾的花括号。
    0.5B 会把整段代码按自己的风格重排，不归一的话「把 { 挪到行尾」也会被当成一处填空/改错。"""
    t = re.sub(r"//.*$", "", line or "")
    t = re.sub(r"\s+", "", t)
    return t.strip("{}")


def _diff_lines(skel, code):
    """卷面骨架 ↔ 答案的行级差异，给说明注释用。
    每段返回 (类型, 原行, 新行, 归一原行, 归一新行)：按归一判定，展示仍用原始行。
    归一后为空的行（光一行花括号、纯注释）两边都丢掉——留着会把「挪了个花括号」当成一处改动。"""
    raw_a, raw_b = [], []
    a, b = [], []
    for src, raw, flat in ((skel, raw_a, a), (code, raw_b, b)):
        for l in (src or "").splitlines():
            if not l.strip():
                continue
            c = _canon(l)
            if c:
                raw.append(l.strip())
                flat.append(c)
    ops = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag != "equal":
            ops.append((tag, raw_a[i1:i2], raw_b[j1:j2], a[i1:i2], b[j1:j2]))
    return ops


def _prev_anchor(rows, k):
    """往上找一条真正带内容的行当左锚：卷面的空位常单独成行，紧邻上一行多半只是个 `{`，
    拿它当锚会定位到函数开头的 int n; 上去。"""
    for x in range(k - 1, -1, -1):
        t = re.sub(r"\s+", "", re.sub(r"//.*$", "", rows[x] or ""))
        if len(re.sub(r"[{}();,]+", "", t)) >= 4:
            return rows[x]
    return ""


def _blank_fill(old_raw, flat_code, prev_raw=""):
    """从答案里抠出空位上填的内容：拿空位前后的原文当锚，取两锚中间多出来的部分。
    在整份答案（抹平空白、去掉行尾注释）里找锚，不逐行对位——0.5B 会把代码整体重排，
    按行相似度会把 `scanf_s("%lf",__)` 认成旁边那条 `scanf_s("%d",&n)`。
    空位在行首时（卷面就一个 ______）改用上一行末尾当左锚。"""
    m = FORM_BLANK.search(old_raw or "")
    if not m or not flat_code:
        return ""

    def cut(s):
        return re.sub(r"\s+", "", re.sub(r"//.*$", "", s or ""))

    left, right = cut(old_raw[:m.start()])[-10:], re.sub(r"[;{}]+$", "", cut(old_raw[m.end():]))[:10]
    if left:
        i = flat_code.find(left)
        if i < 0:
            return ""
        start = i + len(left)
    else:
        anchor = cut(prev_raw)[-10:]
        i = flat_code.find(anchor) if anchor else -1
        if i < 0:
            return ""
        start = i + len(anchor)
        while start < len(flat_code) and flat_code[start] in "{)":
            start += 1
    j = flat_code.find(right, start) if right else flat_code.find(";", start)
    return flat_code[start:j].strip() if j > start else ""


def form_note_block(form, skel, code):
    """按差异生成末尾说明注释。实测 0.5B 不肯自己写这块（复习题填空/改错各跑两轮都没加），
    而卷面又要求交代为什么这么写，所以后端补，并且在注释里写明是后端按差异补的、理由自己核对，
    不假装是模型想出来的。"""
    lines, n = [FORM_NOTE[form]], 0
    if form == "fill":
        flat = re.sub(r"\s+", "", "\n".join(re.sub(r"//.*$", "", l)
                                            for l in (code or "").splitlines()))
        rows = list((skel or "").splitlines())
        for k, row in enumerate(rows):
            for _ in range(len(FORM_BLANK.findall(row or ""))):
                n += 1
                prev = _prev_anchor(rows, k)
                lines.append("// 第%d空：%s —— 后端按卷面差异补的，为什么这么填自己核对后写上去"
                             % (n, _blank_fill(row, flat, prev) or "（后端没对上，自己核对）"))
        return "\n".join(lines) if n else ""
    for tag, ra, rb, ca, cb in _diff_lines(skel, code):
        if tag == "insert" or not ra:
            continue
        n += 1
        lines.append("// 错误%d：%s → %s —— 后端按差异补的，改法理由自己核对后写上去"
                     % (n, ra[0][:60], (rb[0][:60] if rb else "（删掉）")))
        if n >= 6:
            break
    return "\n".join(lines) if n else ""


def ensure_form_notes(code, form, text):
    """末尾说明注释：模型写了就用它的，没写按差异补一份。返回 (代码, 是否后端补的)"""
    if form not in ("fill", "fix") or re.search(r"//\s*=+\s*(填空|改错)说明", code or ""):
        return code, False
    add = form_note_block(form, skeleton_of(text) or text, code)
    if not add:
        return code, False
    return (code.rstrip() + "\n\n" + add + "\n"), True


FULLWIDTH_PUNCT = "；，（）｛｝＝：、【】"


def fullwidth_code(code):
    """摘掉字符串字面量和注释（两种都摘）之后，代码里还剩哪些全角标点。
    中文提示语里出现全角是对的（printf("人数：")），注释里也是——后端自己补的
    /* 后端改的：… */ 就带全角冒号，只摘 // 会让它自己触发这条误报。"""
    stripped = re.sub(r"/\*.*?\*/", "", re.sub(r"//[^\n]*", "",
                       re.sub(r'"(?:[^"\\\n]|\\.)*"', '""', code or "")), flags=re.S)
    return sorted({c for c in stripped if c in FULLWIDTH_PUNCT})


def cond_assign_hits(code):
    """挑出 if/while 条件里把 == 写成 = 的那几处。实测卷面那段错码在 VS2019 下 /W3 零警告过编译、
    跑起来死循环，编译器不报、只能自己抓；这一行里出现过比较符就当没写错，宁漏不误报。"""
    hits = []
    for m in re.finditer(r"\b(?:if|while)\s*\(([^\n]*)", code or ""):
        line = code[:m.start()].split("\n")[-1].strip()
        if line.startswith("//") or line.startswith("*"):
            continue          # 说明注释里会引用原错写法，不能把它当成代码里的错
        cond = m.group(1)
        if re.search(r"==|!=|<=|>=", cond):
            continue
        if re.search(r"[A-Za-z_]\w*(?:\[[^\]]*\]|\.\w+)*\s*=[^=]", cond):
            hits.append(m.group(0).strip()[:60])
    return hits


def vla_hits(code):
    """变长数组声明（方括号里是小写变量）。除了内置类型，还要认代码里自己定义的结构体类型名——
    实测生成过 `Book books[n]`，写死类型关键字的 FORBID 盖不住。"""
    types = set(re.findall(r"typedef\s+struct[\s\S]{0,400}?\}\s*(\w+)\s*;", code or ""))
    types |= set(re.findall(r"struct\s+(\w+)\s*[{;]", code or ""))
    names = ("|" + "|".join(sorted(re.escape(x) for x in types))) if types else ""
    pat = r"\b(?:struct\s+)?(?:int|double|char|float%s)\s+\w+\s*\[\s*(?-i:[a-z_]\w*)\s*\]" % names
    return [m.group(0).strip() for m in re.finditer(pat, code or "", re.I)]


def check_c_semantics(topic, code):
    """必须读代码结构才能判的几条（自定义类型、输出调用次数、形参副本），
    CHECKS 表只会做「题面关键词 → 代码正则」，表达不了这些。"""
    out = []
    body = code or ""
    t = topic or ""
    if vla_hits(body):
        out.append("VS2019 不支持变长数组，长度要写字面量或 #define 的宏")
    if re.search(r"\brand\s*\(", body) and not re.search(r"\bsrand\s*\(", body):
        out.append("用了 rand() 没写 srand() 初始化，每次运行随机序列都一样")
    # post_c 能裁的都裁了，这里只剩裁不动的（实参混了非成员、格式串与实参个数对不上）
    out += check_output_fields(t, body)
    if re.search(r"删除|移除", t):
        for m in re.finditer(r"\n[\w\s*]*?\b(\w+)\s*\(([^)]{0,120})\)\s*\{", body):
            fn, args = m.group(1), m.group(2) or ""
            if fn in ("main", "if", "for", "while", "switch", "scanf_s", "printf", "return"):
                continue
            if "*" in args:
                continue                      # 已经传指针，长度改得回去
            pm = re.search(r"\bint\s+([a-z_]\w*)", args)
            if not pm:
                continue
            v = pm.group(1)
            seg = body[m.end():m.end() + 900]
            if (re.search(r"\b%s\s*(?:--|\+\+|-=|\+=)" % re.escape(v), seg)
                    or re.search(r"\b%s\s*=\s*\w+\s*-\s*1\b" % re.escape(v), seg)):
                out.append("删除函数改的是形参副本，调用方的长度不会变（改成传 int *%s 或返回新长度）" % v)
                break
    ops = len([x for x in ("排序", "删除", "修改", "插入") if x in t])
    if ops >= 2:
        defs = set(re.findall(r"\b(?:void|int)\s+(\w*(?:display|print|show|output)\w*)\s*\(",
                              body, re.I))
        calls = sum(len(re.findall(r"\b%s\s*\(" % re.escape(d), body))
                    - len(re.findall(r"\b(?:void|int)\s+%s\s*\(" % re.escape(d), body))
                    for d in defs)
        if defs and calls < ops:
            out.append("每个操作后都要输出一次（题面 %d 处操作，只调了 %d 次输出函数）" % (ops, calls))
    return out


def check_form(mode, topic, code):
    """填空/改错的形态验收：能不能编译排在后面，先看"答案是不是按这种题型答的"。
    卷面保真按抹掉空白后的整行比对，改缩进不算改写；行内容比对才抓得住整段重写。"""
    if mode != "c":
        return []
    form = detect_form(mode, topic)
    if form == "plain":
        return []
    out = []
    body = code or ""
    sk = skeleton_of(topic) or topic or ""
    want = "填空" if form == "fill" else "改错"
    if not re.search(r"//\s*=+\s*%s说明" % want, body):
        out.append("末尾缺少%s说明注释块" % want)
    if cond_assign_hits(body):
        out.append("条件判断里把 == 写成了 =")
    if form == "fill":
        n_blank = len(FORM_BLANK.findall(sk))
        if n_blank and FORM_BLANK.search(body):
            out.append("还有没填完的空位 ______")
        n_note = len(re.findall(r"//\s*第\s*\d+\s*空", body))
        if n_blank and 0 < n_note < n_blank:
            out.append("填空说明的条数比空位少")
        keep = [_canon(x) for x in sk.splitlines() if x.strip() and not FORM_BLANK.search(x)]
        got = {_canon(x) for x in body.splitlines()}
        lost = [l for l in keep if l and l not in got]
        if len(lost) >= 2:
            out.append("题目给的代码被改写了（只许填空位，其余行原样）")
    else:
        keep = set(_flat_lines(body))
        lost = [l for l in _flat_lines("\n".join(x for x in sk.splitlines() if "//" in x))
                if l not in keep]
        if lost:
            out.append("原题的注释被改动或删除了")
        if not re.findall(r"//\s*错误\s*\d+", body):
            out.append("改错说明没有逐条列")
    return out


def check_vue_contract(mode, topic, code):
    """Vue 2 / Vue 3 的硬契约：本地运行库、#app、初始化方式、事件写法必须配套。
    Vue 2 与 Vue 3 的写法互斥，题面明确 Vue 3 时不再套用 Vue 2 规则。"""
    mk = _mode_key(mode)
    if mk not in ("web", "plain"):
        return []
    topic = topic or ""
    is_v3 = bool(re.search(r"vue\s*3|vue3|vue-3", topic, re.I))
    is_v2 = (not is_v3) and bool(re.search(
        r"vue\s*2|vue-2|v-bind|v-on|v-if|v-show|双大括号", topic, re.I))
    miss = []
    if is_v3:
        ok_local = bool(re.search(r"<script\b[^>]*\bsrc\s*=\s*[\"'][^\"']*vue3(?:\.min)?\.js", code, re.I))
        ok_app = bool(re.search(r'<[^>]+\bid\s*=\s*["\']app["\'][^>]*>', code, re.I))
        ok_instance = bool(re.search(r"Vue\s*\.\s*createApp\s*\(", code))
        bad_v2 = bool(re.search(r"new\s+Vue\s*\(", code))
        bad_cdn = bool(re.search(r"<(?:script|link)\b[^>]*(?:src|href)\s*=\s*[\"']https?://", code, re.I))
        if not (ok_local and ok_app and ok_instance) or bad_v2 or bad_cdn:
            label = "生成警告：Vue 3 题必须引用本地 ./assets/vue3.js 并用 Vue.createApp 在 #app 上初始化"
            if label not in miss:
                miss.insert(0, label)
        checks = [
            (r"双大括号|插值|数据绑定", r"{{[^{}]+}}", "Vue 3 双大括号数据插值"),
            (r"v-bind|属性绑定|绑定属性", r"\s(?:v-bind:|:)[\w.-]+\s*=", "Vue 3 v-bind 属性绑定"),
            (r"v-on|事件绑定|点击", r"(?:v-on:|@)[\w.:-]+\s*=", "Vue 3 v-on 事件绑定"),
            (r"v-if|条件渲染", r"v-if\s*=", "Vue 3 v-if 条件渲染"),
            (r"v-show|显示隐藏", r"v-show\s*=", "Vue 3 v-show 显示控制"),
            (r"v-for|列表渲染|循环渲染", r"v-for\s*=", "Vue 3 v-for 列表渲染"),
            (r"计算属性|computed", r"\bcomputed\s*:", "Vue 3 计算属性 computed"),
            (r"监听器|侦听器|watch", r"\bwatch\s*:", "Vue 3 监听器 watch"),
        ]
        for pat, need, label in checks:
            if re.search(pat, topic, re.I) and not re.search(need, code, re.I):
                miss.append(label)
    elif is_v2:
        ok_local = bool(re.search(r"<script\b[^>]*\bsrc\s*=\s*[^>]*vue-2\.7\.16\.min\.js", code, re.I))
        ok_app = bool(re.search(r'<[^>]+\bid\s*=\s*["\']app["\'][^>]*>', code, re.I))
        ok_instance = bool(re.search(r"new\s+Vue\s*\(", code))
        ok_click = bool(re.search(r"(?:v-on:click|@click)\s*=", code, re.I))
        bad_v3 = bool(re.search(r"createApp\s*\(", code))
        if not (ok_local and ok_app and ok_instance and ok_click) or bad_v3:
            label = "生成警告：Vue题必须引用本地Vue 2.7运行库并在#app上初始化，不用onclick"
            if label not in miss:
                miss.insert(0, label)
        checks = [
            (r"双大括号|插值", r"{{[^{}]+}}", "Vue双大括号数据插值"),
            (r"v-bind|属性绑定", r"\s(?:v-bind:|:)[\w.-]+\s*=", "Vue v-bind属性绑定"),
            (r"v-on|事件绑定|点击", r"v-on:|@click\s*=", "Vue v-on事件绑定"),
            (r"v-if|条件渲染", r"v-if\s*=", "Vue v-if条件渲染"),
            (r"v-show|显示隐藏", r"v-show\s*=", "Vue v-show显示控制"),
        ]
        for pat, need, label in checks:
            if re.search(pat, topic, re.I) and not re.search(need, code, re.I):
                miss.append(label)
    return miss
def check_code(mode, topic, code):
    miss = []
    # 补轮题面 = 原题面 + 补法文案，而补法里写着"禁止…Vue 3 createApp"，
    # 不切掉就会把 Vue 2 题判成 Vue 3 题、整轮跳过 Vue 验收（实测第二轮"漏项变少"是假的）
    if RETRY_NOTE in topic:
        topic = topic.split(RETRY_NOTE)[0]
    if mode == "c" and re.search(r"求和|整数和|之和|累加", topic):
        if re.search(r"\d+\s*(?:到|至|~)\s*\d+", topic) and not re.search("输入|读入", topic) and re.search(r"\bscanf(?:_s)?\s*\(", code):
            miss.append("生成警告：题目已给定范围，请核对是否多加了键盘输入")
        if (re.search(r"\bf(?:max|min)\s*\(", code)
                or re.search(r"\b(?:max|min)\s*=", code)) and not re.search("最大|最小|最值", topic):
            miss.append("生成警告：求和题出现最值函数，请核对累加逻辑")
    for k, pat, need, label in CHECKS:
        if label.startswith("刷新当前页") and "model.html" in topic.lower():
            from site_template import exam_links
            if any(href == "model.html" and "_self" in attrs for href,attrs in exam_links(topic).values()):
                if re.search(r"""href\s*=\s*["']model\.html["']""",code,re.I):
                    continue  # 具体导航项的目标和窗口另由 audit_site 逐个验证
        if k == _mode_key(mode) and re.search(pat, topic) and not re.search(need, code, re.I):
            miss.append(label)
    for k, pat, bad, unless, label in FORBID:
        if k == _mode_key(mode) and re.search(pat, topic) and re.search(bad, code, re.I) \
                and not (unless and re.search(unless, code)):
            miss.append(label)
    miss.extend(check_vue_contract(mode, topic, code))
    if _mode_key(mode) in ("web", "plain"):
        # 仅在题面明确要求Vue时检查对应指令，普通网页题保持原有验收口径。
        is_vue3 = bool(re.search(r"vue\s*3|vue-3|vue3", topic, re.I))
        is_vue = bool(re.search(r"vue\s*2|vue-2|v-bind|v-on|v-if|v-show|双大括号", topic, re.I)) and not is_vue3
        if is_vue:
            valid = [
                bool(re.search(r"<script\b[^>]*\bsrc\s*=\s*[^>]*vue-2\.7\.16\.min\.js", code, re.I)),
                bool(re.search(r'<[^>]+\bid\s*=\s*["\']app["\'][^>]*>', code, re.I)),
                bool(re.search(r"new\s+Vue\s*\(", code)),
                bool(re.search(r"(?:v-on:click|@click)\s*=", code, re.I)),
                not bool(re.search(r"createApp\s*\(", code)),
                not bool(re.search(r"\bonclick\s*=", code, re.I)),
            ]
            if not all(valid):
                label = "生成警告：Vue题必须引用本地Vue 2.7运行库并在#app上初始化，不用onclick"
                if label not in miss:
                    miss.insert(0, label)
        if is_vue:
            for pat, need, label in VUE_CHECKS:
                if re.search(pat, topic, re.I) and not re.search(need, code, re.I):
                    miss.append(label)
            # 这两类会让页面直接坏掉，必须排在最前面，否则会被 check_code 末尾的 [:4] 截掉
            fatal = vue_undeclared(code)
            if re.search(r"\$router", code) and not re.search(r"vue-router", code, re.I):
                fatal.append("生成警告：用了 this.$router 但页面没有引入 vue-router，点击按钮会报错")
            for lab in reversed(fatal):
                miss.insert(0, lab)
        # JS 里切换的类名在 <style> 里没有对应规则 → 点了没反应。0.5B 的典型错法：
        # 写出 classList.toggle('dark-theme')，却从来没定义过 .dark-theme
        for cls in sorted(class_names_from_js(code))[:3]:
            if not re.search(r"\.%s[\s,{:>]" % re.escape(cls), code):
                miss.append("JS 切换的 .%s 没有对应样式" % cls)
    # 注释: 写在提示词里的要求, 没有验收兜着就等于没写(0.5B 的指令遵循就这个水平,
    # 今天 10 道 C 题实测连 scanf_s 的硬规则都照犯)。
    # 该有几条注释按"代码里真有几个区块"算, 不按题面条数算 —— 两元素的简单页面没什么可注释的, 别瞎报。
    mk = _mode_key(mode)
    n_req = len(re.findall(r"(?m)^\s*\d{1,2}\s*[.、．)）]", topic or ""))
    if not n_req:
        n_req = (topic or "").count("；") + (topic or "").count(";") + 1
    body = code or ""
    if n_req >= 3 and mk in ("web", "plain", "split"):
        blocks = len(re.findall(r"<(nav|main|footer|section|article|header|table|form)\b", body, re.I))
        if blocks >= 2 and body.count("<!--") < min(3, blocks):
            miss.append("生成警告：区块注释（每个主要区块前要有 <!-- 导航区 --> 这类注释）")
    elif n_req >= 3 and mk == "c":
        lines = len([l for l in body.splitlines() if l.strip()])
        need = 3 if lines >= 25 else 2
        if lines >= 10 and len(re.findall(r"(?m)^\s*//+", body)) < need:
            miss.append("生成警告：步骤注释（每个主要步骤前要有 // 中文注释）")
    elif n_req >= 3 and mk == "css":
        rules = len(re.findall(r"[.#\w\-]\s*\{", body))
        if rules >= 3 and body.count("/*") < min(3, rules):
            miss.append("生成警告：规则注释（每条规则前用 /* 对应第几条 */）")
    elif n_req >= 3 and mk == "js":
        fns = len(re.findall(r"function\s+\w+|=>", body))
        if fns >= 2 and len(re.findall(r"(?m)^\s*//+", body)) < min(2, fns):
            miss.append("生成警告：函数注释（每个函数前用 // 说明它实现哪一条）")
    if mk == "c":
        # 只在「题目给了卷面代码」时判这条：实测矩阵改错的卷面是固定 4×5 循环，
        # 模型把它改成 scanf 读 row/col 并写成 for(row=1; row<=row; row++) 直接死循环。
        # 没有卷面的算法题自己加读入是正常的——「冒泡排序。」本来就得读数组，判了就是误报。
        sk = skeleton_of(topic)
        if (sk and not re.search(r"\bscanf", sk)
                and re.search(r"\bscanf(?:_s)?\s*\(", code or "")
                and not re.search(r"输入|读入|从键盘|键盘", topic.split(SRC_HEAD)[0])):
            miss.insert(0, "题目给的代码不读输入，答案却加了 scanf_s")
        if fullwidth_code(code):
            miss.insert(0, "代码里有全角标点（VS2019 编不过）")
        # 结构层面（变长数组/值传递/漏输出）与答题形态一起插到队首，别被注释类提醒挤掉名额
        for lab in reversed((check_c_semantics(topic, code) + check_form(mode, topic, code))[:4]):
            if lab not in miss:
                miss.insert(0, lab)
    if mk in ("web", "plain"):
        miss.extend(check_css_hooks(body))
        miss.extend(check_js_targets(body))
    # C 题一条程序可能同时有编译、运行、形态、语义四类问题，4 个名额会把真问题挤掉
    return _dedup(miss)[:6 if mk == "c" else 4]


# 漏项 → 一行可以直接追加进题面的"具体写法"。浮窗把漏项做成可点按钮, 点一下就补进附加要求重新生成:
# greedy 解码下同一份题面重跑必然得到同一份代码, 所以"重试"没有意义, 只有改题面才会变。
MISS_ADD = {
    "题目给的代码不读输入，答案却加了 scanf_s":
        "- 题目给的代码里没有 scanf_s 就保持不读输入：循环上下界、元素个数照抄卷面里的常量或 #define 的宏，"
        "不要改成读入的变量（写成 for(row=1;row<=row;row++) 这种自己套自己的边界会死循环）",
    "代码里有全角标点（VS2019 编不过）":
        "- 代码结构里的分号、逗号、括号、等号必须是半角（; , ( ) =），全角的 ；，（）＝ 只能出现在引号里的中文提示中",
    "生成警告：调用了一个没定义的函数（链接失败），要么补上函数体要么别调":
        "- 程序里调用的每个函数都必须在本文件里定义过（或在开头写出原型）；用不到的辅助函数直接删掉",
    "bits/stdc++.h 是 GCC 专有头，VS2019 没有，改成需要的具体头文件":
        "- 不要用 #include <bits/stdc++.h>（VS2019 没有这个头），只引真正用到的 <stdio.h>、<math.h>、<string.h> 等",
    "VS2019 不支持零长数组，长度要写实际大小":
        "- 不能写 int a[0]：数组长度必须是正整数字面量或 #define 的宏",
    "排序实现（比较相邻两项并交换，别只把原顺序打一遍）":
        "- 必须真的排序：外层 for (i = 0; i < n - 1; i++)，内层 for (j = 0; j < n - 1 - i; j++)，"
        "比较 a[j] 与 a[j+1] 并用临时变量交换，排完再输出",
    "VS2019 不支持变长数组，长度要写字面量或 #define 的宏":
        "- 不要写 int a[n] 这种变长数组（VS2019 报 C2057）：改成 #define MAX 100 后用 int a[MAX]，"
        "并检查读入个数不超过 MAX",
    "素数判断（要有取余试除）":
        "- 判素数要逐个试除：for (i = 2; i < x; i++) 里 if (x % i == 0) 就不是素数，小于 2 的数直接排除",
    "用了 rand() 没写 srand() 初始化，每次运行随机序列都一样":
        "- 用 rand() 前先 srand((unsigned)time(NULL)); 并 #include <time.h>，否则每次运行删的都是同一本",
    "末尾缺少填空说明注释块": "- 代码最后加一行 // ==== 填空说明 ==== ，然后每个空一行：// 第1空：填的内容 —— 为什么这么填",
    "末尾缺少改错说明注释块": "- 代码最后加一行 // ==== 改错说明 ==== ，然后每处错误一行：// 错误1：原来错在哪 → 改成什么 → 为什么",
    "还有没填完的空位 ______": "- 把题目里每个 ______ 都替换成要填的表达式，交上去的答案里不许再留下划线空位",
    "填空说明的条数比空位少": "- 说明注释按空位编号写满：// 第1空、// 第2空……有几个空写几行",
    "题目给的代码被改写了（只许填空位，其余行原样）": "- 除空位以外逐字照抄题目给的代码，行数、顺序、printf 里的文字都不改，不要重写成自己的版本",
    "条件判断里把 == 写成了 =": "- 检查每个 if/while：比较要用 ==，写成单个 = 是赋值，判断恒真会死循环",
    "原题的注释被改动或删除了": "- 题目里 // 开头的注释一行都不许动，原样保留（题面写明注释不用修改）",
    "改错说明没有逐条列": "- 说明注释按错误点编号列：// 错误1：原来错在哪 → 改成什么 → 为什么，有几处写几行",
    "生成警告：程序能编译但没在限时内跑完": "- 逐条检查循环的更新表达式和条件：每轮都要向结束条件靠近，条件里的 = 要写成 ==，输入读完要能自然退出",
    "生成警告：运行输出和参考答案不一致": "- 按样例输入手算一遍应得结果，再核对输出文案、小数位数和先后顺序，别多加题目没要求的输出",
    "生成警告：程序运行崩了": "- 检查数组下标越界、除零，以及 scanf_s 的 %s/%c 有没有在地址后补缓冲区大小",
    "生成警告：题目已给定范围，请核对是否多加了键盘输入": "题目已给定范围且没有要求输入，删除scanf_s和输入提示，直接按题目范围计算并输出。",
    "生成警告：求和题出现最值函数，请核对累加逻辑": "求和必须使用sum初始化为0，循环中sum += 当前值，不要计算max/min。",
    "生成警告：Vue题必须引用本地Vue 2.7运行库并在#app上初始化，不用onclick": "必须加载./assets/vue-2.7.16.min.js，在#app元素内运行new Vue({el:'#app',data:{count:0}})，交互按钮用v-on:click，禁止onclick和Vue 3 createApp。",
    "生成警告：Vue 3 题必须引用本地 ./assets/vue3.js 并用 Vue.createApp 在 #app 上初始化":
        "必须在 <head> 里用 <script src=\"./assets/vue3.js\"></script> 加载本地 Vue 3；页面只有一个 id=\"app\" 的容器，用 Vue.createApp({ data(){...}, computed:{...}, watch:{...} }).mount('#app') 初始化；不要用 new Vue，也不要写 onclick。",
    "生成警告：本地素材清单里有图片，但页面没有使用任何一张":
        "必须使用本地图片素材清单：从清单中选一张或多张，写成 <img src=\"清单里的相对路径\" alt=\"描述\">（CSS 里可写 url(\"清单里的相对路径\")），禁止用 http(s) 地址，也不要换成纯色块。",
    "居中样式": "- 水平居中：块级元素用 margin: 0 auto;，或用父级 display:flex; justify-content:center;",
    "悬停 :hover": "- 鼠标移上去的变化写在 <style> 里用 .类名:hover 伪类，不要用 JS",
    "隔行变色 nth-child": "- 表格隔行变色：tbody tr:nth-child(even) { background: #eee; }",
    '当前项高亮(要有元素挂 class="active")':
        '- 当前项高亮：给那一项写 class="active"，并在 <style> 里写 .active { color:#fff; background:#1f6feb; }',
    "表格 <table>": "- 表格用 <table><tr><td>…</td></tr></table> 写出来",
    "导航 <nav>": '- 导航写在 <body> 里面：<nav><ul><li><a href="#">首页</a></li></ul></nav>',
    "页脚 <footer>": "- 页脚用 <footer> 写在 <body> 的最后",
    "按钮 <button>": '- 按钮写成 <button onclick="函数名()">按钮文字</button>',
    "表单元素 <form>/<input>": '- 表单写成 <form> 包住 <input>/<select> 和 <button>，每个控件都要有 label 或 aria-label',
    "轮播自动切换逻辑": "- 轮播图用 JS 的 setInterval 定时切换，或用 CSS @keyframes 动画；再加左右按钮和圆点切换",
    "滚动文字动画": "- 滚动文字用 CSS @keyframes 循环移动，或 JS 定时改变位置；鼠标悬停时暂停",
    "LOGO 区域": '- 页头放 LOGO：<img src="素材清单里的logo图" alt="品牌 Logo">，没有图时用文字标识或内联 SVG',
    "交互脚本": "- 脚本写在 </body> 前的 <script> 里，取元素用 document.getElementById('id')，改文字用 .innerText",
    "状态切换逻辑": "- 状态切换用 element.classList.toggle('类名')，不要用 document.body.style.xxx 逐条改",
    "一级标题 <h1>": "- 那个标题用 <h1>…</h1>",
    "段落 <p>": "- 那段文字用 <p>…</p> 包起来",
    "列表/导航": "- 列表用 <ul><li>…</li></ul>，导航用 <nav> 包起来",
    "外部样式表 <link>": '- <head> 里写 <link rel="stylesheet" href="style.css">',
    "外部脚本 <script src>": '- </body> 前写 <script src="app.js"></script>',
    "外链模式下不该还有 <style>（样式应在 style.css 里）": "- 把 <style> 里的规则挪到 style.css，HTML 只留 class/id",
    "外链模式下不该有内联 style 属性": "- 去掉内联 style 属性，改成 class 名，样式写到 style.css",
    "可被切换的状态类": "- 把会被切换的样子写成独立规则，如 .dark-theme { background: #222; color: #eee; }",
    "事件绑定": "- 用 document.getElementById('id').addEventListener('click', function () { … });",
    "取元素改内容": "- 先用 getElementById/querySelector 取到元素，再改 innerText 或 classList",
    "表格样式": "- 表格样式写成 table, th, td { border-collapse: collapse; border: 1px solid #999; padding: 6px; }",
    "循环打印": "- 用两层 for 循环打印图形：外层控制行 i，内层控制列 j",
    "scanf_s 输入": '- 从键盘读入必须用 scanf_s，例如 scanf_s("%d", &n);',
    "生成警告：步骤注释（每个主要步骤前要有 // 中文注释）":
        "- 每个主要步骤前加一行 // 中文注释：// 读入数据、// 求最大值和最小值、// 排序、// 输出结果",
    "生成警告：区块注释（每个主要区块前要有 <!-- 导航区 --> 这类注释）":
        "- 每个主要区块上方单独一行写中文注释，例如 <!-- 导航区 -->、<!-- 正文区 -->、<!-- 页脚区 -->",
    "生成警告：规则注释（每条规则前用 /* 对应第几条 */）":
        "- 每条 CSS 规则前用 /* 对应题目第几条 */ 说明它实现哪一条要求",
    "生成警告：函数注释（每个函数前用 // 说明它实现哪一条）":
        "- 每个函数前用 // 说明它实现题目里的哪一条要求",
    "生成警告：模型在重复同一段内容，已提前停止":
        "- 上一版在重复同一行：这一条要求换成不同的写法，或者把它拆成两条各写一次",
    "编译警告：格式串参数不够（scanf_s 遇 %c、%s 要在地址后补缓冲区大小）":
        '- scanf_s 遇 %c、%s 必须在地址后再传一个缓冲区大小, 例如 scanf_s("%c", &op, (unsigned)sizeof(op))',
    "编译警告：格式串和参数类型不匹配（如 %.2f 传了 int，输出必错）":
        '- 用 %.2f 打印的实参必须是 double: 平均值写 sum / 10.0, 不要先 sum /= 10 再打印',
    "编译警告：用了未初始化的变量":
        '- max/min 的初值必须在读入数据之后再取(先读完数组再 int max = a[0]), 不能拿未初始化元素当初值',
    "编译警告：函数该有返回值却没 return": "- 非 void 函数每条分支都要 return 一个值",
    "编译警告：赋值会丢精度或截断": "- 不要把 double 结果赋回 int 变量, 平均值一类直接用 double 存",
    "编译警告：声明了却没用到（多半是漏了输出）":
        '- 题目要求输出的每一项都要真的打印出来(排序后、反转后都要 printf 结果)',
    "方块被 border-radius 画成圆": "- 方块/矩形不要写 border-radius，那样会画成圆",
    "%c 打印编号会变乱码，应打印 '*'": '- 要打印的字符写成 printf("* ");，不要写 printf("%c", j)',
    "导航项均分宽度（flex:1）": "- 导航均分：nav ul { display:flex; } nav li { flex:1; text-align:center; }",
    "新窗口打开（target=\"_blank\"）": "- 新窗口：<a href=\"gsjj.html\" target=\"_blank\">公司简介</a>",
    "空链接（href=\"#\"）": "- 空链接：<a href=\"#\">网站首页</a>",
    "刷新当前页（href=\"\"）": "- 刷新当前页：<a href=\"\">联系我们</a>",
    "轮播定时器（setInterval）":
        "- 轮播：<img id=\"banner\" src=\"images/banner1.jpg\">，"
        "setInterval(function(){ i=(i+1)%3; banner.src='images/banner'+(i+1)+'.jpg'; }, 2000);",
    "滚动效果（marquee 或 @keyframes）":
        "- 滚动文字：<marquee behavior=\"scroll\">公告内容</marquee>；滚动图片用 @keyframes 动画",
    "版权声明": "- 版权声明写进 <footer>：<p>版权所有 © 公司名称</p>",
    "表单元素（<form>/<input>）":
        "- 表单：<form><input type=\"text\" name=\"user\"><input type=\"submit\" value=\"提交\"></form>",
    "真实图片 <img>（用同目录真实文件名）":
        "- 图片：<img src=\"images/banner1.jpg\" alt=\"banner\">，文件名用同目录真实存在的图片",
    "Vue双大括号数据插值": "- 数据插值：<p>{{ msg }}</p>，msg 要在 new Vue({ data: { msg: '内容' } }) 里声明",
    "Vue v-bind属性绑定": "- 属性绑定：<img :src=\"imgUrl\"> 或 <a v-bind:href=\"url\">，变量写在 data 里",
    "Vue v-on事件绑定": "- 事件绑定：<button v-on:click=\"fn\">文字</button>，fn 写在 methods 里",
    "Vue v-if条件渲染": "- 条件渲染：<p v-if=\"show\">内容</p>，show 写在 data 里",
    "Vue v-show显示控制": "- 显示隐藏：<p v-show=\"show\">内容</p>，show 写在 data 里",
    "Vue v-for列表渲染": "- 列表渲染：<li v-for=\"(item, i) in list\" :key=\"i\">{{ item }}</li>，list 写在 data 里",
    "Vue 计算属性 computed":
        "- 计算属性：new Vue({ el:'#app', data:{a:1,b:2}, computed:{ sum(){ return this.a + this.b; } } })",
    "Vue 监听器 watch":
        "- 监听器：new Vue({ el:'#app', data:{n:0}, watch:{ n(v){ console.log(v); } } })",
    "Vue 指令（v-bind/v-on/v-if/v-show/v-for 至少用一个）":
        "- 至少用一个 Vue 指令：<button v-on:click=\"fn\">、<p v-if=\"flag\">、<img :src=\"url\">",
    "生成警告：用了 this.$router 但页面没有引入 vue-router，点击按钮会报错":
        "- 页面跳转不要用 this.$router（没有引入 vue-router 会报错）："
        "改成 <a href=\"#section2\">，或在 methods 里写 location.hash = '#section2'",
}


# 运行时拼出来的漏项（带题号、类名、文件名）没法写进 MISS_ADD，按模板套
DYN_ADD = [
    (r"删除函数改的是形参副本",
     "- 删除后要把新长度带回 main：函数参数写成 int *n 并用 (*n)--，或者让函数返回新的长度、main 里 n = 返回值"),
    (r"每个操作后都要输出一次（题面 (\d+) 处操作",
     "- 排序、删除、修改每个操作做完都调用一次输出函数把结果打出来，不能只在最后输出一次"),
    (r"模板里用了未声明的标识符 (\S+?)（",
     "- 模板里用到的 {1} 必须在 new Vue({ data: { ... } }) 里声明（data 的键、computed、methods 都要写全），"
     "否则 Vue 渲染报错、整页空白"),
    (r"图片 (\S+) 在同目录找不到",
     "- 图片要写 <img src=\"{1}\">，文件名必须是同目录里真实存在的图片；没有就换成灰色占位块"),
    (r"第 (\d+) 条要(.+?)，但页面里没有承载元素",
     "- 第 {1} 条要{2}：在页面里补上对应的标签"),
    (r"第 (\d+) 条没有锚点注释",
     "- 第 {1} 条前面写一行 <!-- {1}.要求 → style.css .类名 --> 锚点注释"),
    (r"第 (\d+) 条的 (\S+) 没挂在标签上",
     "- 给第 {1} 条的元素加上 {2} 这个 class/id"),
    (r"JS 取的 id=\"([\w-]+)\" 在页面里不存在",
     "- 页面里补一个 id=\"{1}\" 的元素"),
    (r"HTML 的 JS 会切换 \.([\w-]+)，但样式表里没有这条规则",
     "- 在 style.css 里补上 .{1} { … } 的规则"),
    (r"JS 切换的 \.([\w-]+) 在样式表里没有定义",
     "- 在 style.css 里补上 .{1} { … } 的规则"),
    (r"引用的 (\S+) 在同目录不存在",
     "- {1} 这个文件在同目录里没有：要么真的建出这个文件，要么把引用去掉"),
    (r"题面有 (\d+) 条要样式/交互，页面里只有 (\d+) 个 class/id 可挂",
     "- 题面有 {1} 条要样式/交互：每条各给一个带 class 或 id 的元素，现在只有 {2} 个"),
    (r"样式 .+? 里的 <([\w-]+)> 在页面上不存在",
     "- 页面上没有 <{1}> 这个标签：把这条样式的选择器改成页面上真实存在的标签（或在页面里补上 <{1}>），"
     "否则这条样式不会生效"),
    (r"JS 取的 \.([\w-]+) 在页面里不存在",
     "- 页面里补一个 class=\"{1}\" 的元素，或者把脚本里的选择器改成页面上真实存在的类名"),
    (r"JS 取的 <([\w-]+)> 在页面里不存在",
     "- 页面里补上 <{1}> 标签，或者把脚本里的选择器改成页面上真实存在的标签"),
    (r"脚本语法错误（脚本第 (\d+) 行：([^）]+)）",
     "- 上一版脚本有语法错误（第 {1} 行 {2}）：这一段必须写成合法 JavaScript，"
     "数字带单位要写成字符串（例如 '2s'），改完保证整段脚本能执行"),
]


def miss_adds(misses):
    """漏项名 → 建议追加的写法：静态漏项查 MISS_ADD，运行时拼出来的按 DYN_ADD 套模板。"""
    out = {}
    for m in misses:
        if m.startswith("生成警告："): 
            if "求和题出现最值函数" in m:
                out[m] = "请把max/min改为sum累加，初值为0，循环逐项执行sum += 当前值，并打印题目要求的和。"
            elif "给定范围" in m:
                out[m] = "题面给出固定范围且没要求输入，移除输入提示和scanf_s，直接按范围完成计算并输出。"
            elif "Vue题必须" in m:
                out[m] = "加载本地./assets/vue-2.7.16.min.js，在#app里用new Vue({el:'#app',data:{}})初始化，用Vue指令和v-on绑定交互。"
            else:
                out[m] = "请按警告核对题面和代码，修正后重新检查。"
        elif m.startswith("编译不过"):
            # 编译不过必须重跑: 这类没有"补一句写法"能救的余地。
            # 原来只给一句通用的「先声明再用」，报错原文（第几行、什么错）被丢掉，
            # 模型看不到编译日志，只看到这句提示，等于让它盲改。
            detail = m[len("编译不过："):].strip()
            out[m] = ("- 上一版编译不过" + ("（%s）" % detail if detail else "")
                      + "：照这条报错改，只写能编译通过的完整程序，不要引用没定义过的名字")
            continue
        g = re.match(r"JS 切换的 \.([\w-]+) 没有对应样式", m)
        if g:
            out[m] = "- 在 <style> 里补上 .%s { … } 的定义，否则点了没反应" % g.group(1)
            continue
        if m in MISS_ADD:
            out[m] = MISS_ADD[m]
            continue
        for pat, tpl in DYN_ADD:
            g2 = re.search(pat, m)
            if g2:
                txt = tpl
                for i, grp in enumerate(g2.groups(), 1):
                    txt = txt.replace("{%d}" % i, grp or "")
                out[m] = txt
                break
        else:
            out[m] = ("请按警告核对题面和代码，修正后重新检查。" if m.startswith("生成警告：") else "")
    return out


class _Stop:
    """生成期的两个刹车：
    1) 网页出现完整 </html> 就收尾（小模型常在其后刷废话，白花时间还容易撞上限）；
       必须匹配到闭合的 >，且每 4 步查一次——查太稀会正好切在标签中间；
    2) 同一行连续刷 12 次判为死循环，直接停（正常表格行/列表项到不了这个量，
       所以不用 no_repeat_ngram_size——那个会掐断合法的重复行）。"""

    def __init__(self, tok, html=True, step=4, times=12):
        self.tok, self.html, self.step, self.times, self.n = tok, html, step, times, 0
        self.reason = ""      # 为什么停: html=写完了 / repeat=在刷重复 / cancel=被取消 / ""=没停

    def __call__(self, input_ids, scores=None, **kw):
        self.n += 1
        if CANCEL["on"]:
            self.reason = "cancel"
            return True
        if self.n % self.step:
            return False
        tail = self.tok.decode(input_ids[0][-400:])
        if self.html and re.search(r"</\s*html\s*>", tail, re.I):
            self.reason = "html"
            return True
        lines = [l.strip() for l in tail.splitlines() if l.strip()]
        if len(lines) >= self.times and len(set(lines[-self.times:])) == 1:
            self.reason = "repeat"
            return True
        return False

    def __len__(self):
        return 1


def free_ram_mb():
    """当前空闲物理内存(MB)，失败日志里用来区分"代码问题"和"内存不够" """
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return -1
        return m.ullAvailPhys // 1048576
    except Exception:
        return -1


def load_model():
    global _TOK, _MODEL
    try:
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM
        _TOK = AutoTokenizer.from_pretrained(MODEL_DIR)
        _MODEL = AutoModelForCausalLM.from_pretrained(MODEL_DIR, dtype=torch.bfloat16)
        _MODEL.eval()
        AI["model"] = RUNTIME["name"] or os.path.basename(MODEL_DIR)
        if not RUNTIME["name"]:
            try:
                with open(os.path.join(MODEL_DIR, "config.json"), encoding="utf-8") as f:
                    AI["model"] = json.load(f).get("_name_or_path") or AI["model"]
            except Exception:
                pass
        if DEVICE.startswith("cuda") and torch.cuda.is_available():
            try:
                _MODEL = _MODEL.to("cuda")
                AI["device"] = "cuda"
                print("[ai] model ready on GPU:", torch.cuda.get_device_name(0), "|", AI["model"])
            except Exception as e:
                # 显存不够(比如同时在玩游戏)就退回 CPU, 别让整个后端起不来
                torch.cuda.empty_cache()
                _MODEL = _MODEL.to("cpu")
                torch.set_num_threads(12)
                AI["device"] = "cpu"
                AI["error"] = "GPU 加载失败已退回 CPU: " + str(e)[:160]
                print("[ai] GPU 加载失败，退回 CPU:", AI["error"])
        else:
            torch.set_num_threads(12)
            AI["device"] = "cpu"
            if DEVICE.startswith("cuda"):
                print("[ai] 配置写的是 GPU，但 torch.cuda.is_available()=False，已退回 CPU")
            print("[ai] model ready on CPU (bf16):", AI["model"])
        AI["state"] = "ready"
    except Exception as e:
        AI["state"] = "error"
        AI["error"] = str(e)[:400] + "（空闲内存 %sMB）" % free_ram_mb()
        print("[ai] load failed:", AI["error"])
        # 黑窗口里的报错很容易被关掉就没了，堆栈另外落一份，排查用
        try:
            with open(os.path.join(AI_DIR, "server_error.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + "cwd=" + os.getcwd() + "\n"
                        + traceback.format_exc() + "\n")
        except Exception:
            pass


def extract_code(text):
    m = re.findall(r"```[a-zA-Z]*\s*\n(.*?)```", text, re.S)
    if m:
        return max(m, key=len).strip()
    m = re.findall(r"```\s*\n?(.*?)```", text, re.S)
    if m:
        return max(m, key=len).strip()
    # 没等到收尾的 ``` (输出被长度上限截断, 或被 </html> 提前停住): 取开围栏之后的内容
    m = re.search(r"```[a-zA-Z]*[ \t]*\r?\n(.*)", text, re.S)
    code = (m.group(1) if m else text).strip()
    # 提前停时收尾围栏可能只写出一半(``` / `` / `), 留在这会被当成代码
    return re.sub(r"\n?`{1,3}\s*$", "", code).rstrip()


def extract_snippet(text):
    """重写片段专用：同 extract_code 但不剥行首缩进（选中的片段常带缩进，剥了拼回去就错位）"""
    m = re.findall(r"```[a-zA-Z]*\s*\n(.*?)```", text, re.S)
    if m:
        return max(m, key=len).rstrip()
    m = re.findall(r"```\s*\n?(.*?)```", text, re.S)
    if m:
        return max(m, key=len).rstrip()
    m = re.search(r"```[a-zA-Z]*[ \t]*\r?\n(.*)", text, re.S)
    body = m.group(1) if m else text
    return re.sub(r"\n?`{1,3}\s*$", "", body).rstrip()


def collect_refs(mode, text):
    """按适用范围取条目：问答取 use=qa 的，出码取 use=code 的（再按 kind 过滤同类题）。
    开关：环境变量 PCG_REFS=0 整体停用，请求体 refs:false 单条停用（A/B 用）。
    数据目录空、没命中、检索异常 → 返回 []，行为和没做这两个接口时完全一致。"""
    if retrieval is None or not REFS["on"]:
        return []
    try:
        if mode == "qa":
            return retrieval.search(text, use="qa")
        return retrieval.search(text, use="code", kind="c" if mode == "c" else "web")
    except Exception as e:
        print("[refs] 检索失败，本轮不注入:", str(e)[:120])
        return []


QTY_UNIT = r"(?:个|本|行|列|人|名|道|条|次|项|位|组|门|台|元|岁|千克|kg|KG)"


def _shape(text):
    """题面里的「数量」与排序方向。数量只认带量词/单位数字（6 个、2kg、8 元），
    因为题面里的 1）2）3）编号、0/1 开关值、8.5 折这类数字跟数组规模无关——
    之前用全部数字比较，实测连跟本题同源的 review-fruit-price（命中 0.64）都被判成
    「参数不一致」而不给骨架。方向补齐「从低到高」这类说法，同义写法要归一到同一个值，
    否则 从低到高 与 升序 会被当成两种不同方向。"""
    t = text or ""
    nums = set(re.findall(r"(\d+)\s*" + QTY_UNIT, t))
    d = set()
    for kw, val in (("升序", "asc"), ("从小到大", "asc"), ("从低到高", "asc"),
                    ("降序", "desc"), ("从大到小", "desc"), ("从高到低", "desc")):
        if kw in t:
            d.add(val)
    return nums, d


# 相近题只能讲「怎么写」，不能带来本题没要求的知识点：实测「冒泡排序。」被 c10-5 的
# 题面（输出最大值、最小值和平均值）带偏，模型真去算了 max/min/avg，排序反而没写。
C_FEATURES = (("最大值", r"最大|最值"), ("最小值", r"最小"), ("平均值", r"平均"),
              ("结构体", r"结构体|struct"), ("指针", r"指针"), ("递归", r"递归"),
              ("文件读写", r"读文件|打开文件|写文件|fopen|FILE"), ("switch", r"switch"),
              ("二维数组", r"二维|矩阵"))


def extra_features(asked, offered):
    """offered（示例条目）里出现、asked（本题题面）没提的知识点。
    不能只看示例题面：骨架代码和「这类题容易错」的要点同样会把概念带进来。"""
    a = asked or ""
    return [n for n, pat in C_FEATURES
            if re.search(pat, offered or "") and not re.search(pat, a)]


# 骨架分档：只有强命中才给整段参考写法。实测 0.30~0.40 这一档是「同族但不同题」
# （L08-2 0.351 之于「冒泡排序。」、web-vue2-core-demo 0.362 之于 Vue 题、web03 0.373 之于
#  js 查询），给要点够用，给完整代码就会被照抄——0.5B 分不清「学写法」和「抄答案」。
REF_STRONG = 0.40


def refs_block(refs, mode, topic=""):
    """归一条目 → 提示词片段，返回 (资料块, 相近题块)。
    问答只出资料块；出码只出相近题块，参数对得上才给参考骨架（C 和网页都给）。
    条目里 ref/text 要么整段给要么不给（检索层按预算整条取舍，这里再按参数一致性决定给不给骨架）。"""
    refs = refs or []
    if mode == "qa":
        lines = ["- 【%s】%s" % (h.get("title") or h.get("id"),
                                 (h.get("text") or "；".join(h.get("points") or [])).replace("\n", " "))
                 for h in refs]
        return (("\n\n可参考的资料（本机知识库，只在跟问题相关时用，无关就别抄）：\n"
                 + "\n".join(lines)) if lines else ""), ""
    q_nums, q_dir = _shape(topic)
    lines, given_ref = [], False
    for h in refs:
        # 整条按知识点门掉：示例带来的知识点本题没要求时，题面、骨架、易错点一起不给。
        # 实测「冒泡排序。」被 c10-5 的题面（输出最大值、最小值和平均值）带偏，
        # 0.5B 真去算了 max/min/avg，排序反而没写——骨架和要点同样会带概念，所以整条丢。
        # 例外：备了 expected 的条目就是为本题录的（同题锚点），不能因为题面措辞里没出现
        # 某个词就把它丢掉——实测 t2 因夹具漏了「矩阵」二字，同题条目被门掉、只剩 c10-3。
        if mode == "c" and not h.get("expected") and extra_features(topic, " ".join(
                [str(h.get("topic") or ""), str(h.get("ref") or ""),
                 " ".join(h.get("points") or [])])):
            continue
        one = "- 相近题【%s】%s" % (h.get("id"), str(h.get("topic"))[:70])
        i_nums, i_dir = _shape(h.get("topic"))
        # 空方向集也要参与比较：实测「冒泡排序。」拿到 L08-2 的完整骨架后，模型把常量 MAX 改成
        # 运行时 int arr[n]，反而编译不过；只给要点不给代码时它写对了。所以未指明按冲突处理。
        same = not (q_dir != i_dir or (q_nums and i_nums and q_nums != i_nums))
        # 分数落在弱档就只给要点。score 缺失时不降级：真实检索条目一定带 score，
        # 只有回归测试里的合成夹具会缺，那些用例考的是知识点/参数门控，不是分档。
        sc = h.get("score")
        strong = sc is None or float(sc) >= REF_STRONG
        if h.get("ref") and same and strong:
            one += "\n  参考写法：" + " ".join(str(h["ref"]).splitlines())
            given_ref = True
        elif h.get("ref"):
            one += ("\n  （这道示例跟本题不算同类，或数字/排序方向不一样——只看下面的要点，"
                    "别照它的算法和输出文案写）")
        if not h.get("ref") and h.get("text"):
            one += "\n  说明：" + str(h["text"]).replace("\n", " ")[:160]
        for p in h.get("points") or []:
            one += "\n  这类题容易错：%s" % p
        lines.append(one)
    # 43 条骨架里 29 条带着别的题的硬编码输出文案（printf("10~100 之间的奇数和 = %d\n")、
    # printf("%d 是 %d 位数\n")），只禁「抄标识符」拦不住——模型连提示语一起搬，
    # 输出就成了另一道题的答案格式。所以算法步骤和输出文案要一起点名。
    warn = ("\n（示例是另一道题的写法：变量名、数组长度、数字、类名和 id 都按本题题面重写，"
            "不要照抄示例的标识符——抄了名字没抄声明会编译不过或整页空白；"
            "算法步骤和 printf/页面里的输出文案同样不许照搬，本题没要求的内容一律不写）"
            if given_ref else "")
    return "", (("\n\n相近题型参考（只学写法和避开这些坑；与本题题面冲突时一律以题面为准，数据与要求按本题题面来）：\n"
                 + "\n".join(lines) + warn) if lines else "")


def anti_error_rules(mode, text):
    """给小模型一份短的考场防错检查表，不改写题目、不补造题目数据。"""
    key = _mode_key(mode)
    if key == "c":
        rules = [
            "先逐条拆解题目要求，只实现题面明确要求的输入、计算和输出。",
            "逐字核对边界词：大于/大于等于、小于/小于等于、包含/不包含，不要互换条件。",
            "检查变量类型、初始化、scanf_s格式符与地址参数、循环起止和更新、数组下标、分支覆盖及函数返回值。",
            "输入格式或数据范围未给出时，不臆造额外功能；必要假设用简短注释说明。",
            "按VS2019 C语言环境生成；只加需要的头文件。输出前检查括号、分号、变量名和格式字符串。",
        ]
        if re.search(r"排序|升序|降序|冒泡", text):
            rules.append("排序先确认方向；冒泡比较下标不得越过最后一个有效相邻对，每趟缩小已排序范围。")
        if re.search(r"随机|删除|结构体|图书", text):
            rules.append("删除数组元素要移动后续元素并更新有效数量；随机下标必须在当前有效范围内。")
        if re.search(r"阶乘|factorial", text, re.I):
            rules.append("阶乘累乘变量先初始化为1；每一项计算后再累加到总和，明确 0! 等边界（题面提到时）。")
        if re.search(r"平均值|平均数", text):
            rules.append("平均值使用浮点结果，避免整数除法截断；检查有效数据个数为零的情况。")
        if re.search(r"ceil|向上取整|不足.{0,4}千克|计价", text):
            rules.append("计价按题面顺序处理，明确取整对象和分段区间，折扣按题意应用一次。")
        fm = detect_form(mode, text)
        if fm == "fill":
            rules.append("填空只动 ______ 那一处，题目已给出的行原样照抄，末尾按空位逐条写说明注释。")
        elif fm == "fix":
            rules.append("改错先逐行核对再动手，未出错的行和全部原注释一字不改，末尾按错误点逐条写说明注释。")
        return rules
    if key in ("web", "plain", "split"):
        return [
            "页面内容和数据只取自题面；不编造公司资料、日期、价格、姓名或联系方式。",
            "检查HTML标签闭合、body内结构，以及id/class与脚本选择器是否一致。",
            "每个按钮和控件都要有真实可见的效果，不要只画按钮。",
            "遵从当前网页风格：纯HTML不加CSS；外链模式保持HTML、CSS、JS分离。",
            "保持离线，不引用CDN、远程图片、在线字体或网络接口；图片用同目录里真实存在的本地文件。",
        ]
    return ["只实现题面明确要求的内容，不引入题目未给出的事实或固定数据。", "输出前检查语法、名称引用和各项要求。"]


def build_prompt(mode, text, assets=None):
    """题面 → (chat 模板拼好的 prompt 原文, 命中的写法提示, 知识库/题库命中)。
    prompt 原文也要交出去: 续写时它是种子的一部分。
    assets 是浮窗推来的本地图片清单；没有清单时行为与旧版一致。"""
    p = PROMPTS[mode]
    qa_domain = "综合"
    prompt_text = text
    if mode == "qa":
        domain_match = re.match(r"【问答领域：(综合|C语言|网页)】\s*", prompt_text)
        if domain_match:
            qa_domain = domain_match.group(1)
            prompt_text = prompt_text[domain_match.end():]
        if qa_domain == "C语言":
            p = {
                "system": "你是耐心严谨的 C 语言老师，帮助初学者学懂概念、定位错误和备考。先直接回答，再说明原因；需要示例时给最短可读的 C 代码，并解释关键语句。遵守 VS2019 项目约定，输入示例使用 scanf_s，指出它与标准 C 的差异。看不到完整代码或报错时先说明依据不足，不臆测具体行号。",
                "user": "请用 C 语言知识回答下面的问题。解释概念、语法、运行结果或错误原因，必要时给一小段可编译的示例，不要擅自把问题改成完整程序生成。\n\n问题：\n",
            }
        elif qa_domain == "网页":
            p = {
                "system": "你是耐心的网页开发老师，熟悉 HTML、CSS、JavaScript、Vue 2 和 Vue 3，帮助初学者理解页面结构、样式、交互、补全缺失代码和报错。先给可直接使用的答案，再用简短文字说明理由；区分浏览器标准与本软件离线约定；不确定时说明，不编造。",
                "user": "请用网页开发知识回答下面的问题。若用户给出残缺代码或填空题，先按空缺顺序给出可直接填入的代码，再给出补全后的相关代码片段和简短理由；保留题目指定的变量名、框架和写法，无法唯一确定时说明假设。可用短小的 HTML/CSS/JavaScript/Vue 示例解释，不要把提问扩展成完整网页。\n\n问题：\n",
            }
    if mode == "qa" and "截图题目识别（请作答）：" in prompt_text:
        p = {
            "system": "你是一名谨慎的中文考试解题助手，只根据题面信息作答。遇到代码填空，给出每个空的准确代码并说明放置位置；看不清或信息不足时指出缺失处，不要编造。",
            "user": ("按题号逐题回答截图中的试题。选择题写选项和答案；填空题按空格顺序列出可直接填写的内容，代码题同时给出补全后的最小代码片段；计算题写必要步骤和结果。保留原题号，答案清楚简洁。OCR 内容不完整或存在多种合理写法时说明具体不确定点。\n\n题目：\n"),
        }
    hints = topic_hints(mode, prompt_text)
    if mode in WEBISH and re.search(r"vue\s*3|vue-3|vue3", prompt_text, re.I):
        hints = [h for h in hints if "onclick" not in h]
        hints.append('题目指定 Vue 3：必须生成可离线运行的完整 HTML，在 <head> 引用本地 <script src="./assets/vue3.js"></script>；页面只有一个 id="app" 的容器，用 Vue.createApp({ data(){ return {...}; }, computed: {...}, watch: {...}, methods: {...} }).mount("#app") 初始化；模板使用 {{ }} 插值、:属性、@click 事件和 v-if/v-show/v-for/v-model 等指令；不要使用 Vue 2 的 new Vue/el/data 初始化，不要写 onclick，也不要引用 CDN。')
    elif mode in WEBISH and re.search(r"vue\s*2|vue-2|v-bind|v-on|v-if|v-show|双大括号", prompt_text, re.I):
        hints = [h for h in hints if "onclick" not in h]
        hints.append('Vue 2页面必须先引用 ./assets/vue-2.7.16.min.js，在#app中使用 new Vue({el:"#app",data:{}})初始化，使用题目要求的Vue指令和v-on事件，不要写onclick。')
    if mode == "c" and re.search(r"求和|整数和|之和|累加", prompt_text):
        hints.append("求和用 sum 初始化为0，逐项 sum += i；题目已给固定范围且未要求键盘输入时直接计算，不写 scanf_s。")
    # 填空/改错的作答约束按题型必给，不走 topic_hints 的关键词捞取和条数上限
    if mode == "c" and detect_form(mode, prompt_text) != "plain":
        hints.append(FORM_RULES[detect_form(mode, prompt_text)])
    search_text = (qa_domain + " " + prompt_text) if mode == "qa" else prompt_text
    refs = collect_refs(mode, search_text)
    kb_txt, bank_txt = refs_block(refs, mode, search_text)
    asset_txt = assets_block(assets) if mode in WEBISH or mode == "css" else ""
    organized = prompt_text
    if mode != "qa" and SRC_HEAD not in text and len(prompt_text) < 1400:
        tasks = assist.split_tasks(prompt_text)
        if 3 <= len(tasks) <= 12 and not re.search(r"[{};]|#include|<\w|(?:^|\n)\s*\d+[.、)]",prompt_text):
            organized = "逐项实现，合成一份代码：\n" + "\n".join(f"{i}. {t}" for i,t in enumerate(tasks,1))
    user_txt = (p["user"] + organized + kb_txt
                + "\n\n回答前核对：\n- "
                + "\n- ".join(anti_error_rules(mode, prompt_text)))
    if hints:
        user_txt += "\n\n按题目要求特别注意：\n" + "\n".join(hints)
    # 相近题型参考放最后：实测题库块占 user 段 17%~41%，排在防错清单和 hints 之前时
    # 靠前的可运行代码会压过靠后的规则（T4 纯静态页被 web02 的按钮要点带出多余 <button>
    # 和 id="welcomeButton"，验收报「JS 取的 id 在页面里不存在」）。问答的 kb 资料仍紧贴题面。
    if bank_txt:
        user_txt += bank_txt
    return _TOK.apply_chat_template(
        [{"role": "system", "content": p["system"]},
         {"role": "user", "content": user_txt}],
        add_generation_prompt=True, tokenize=False), hints, refs


def tok_ids(prompt):
    ids = _TOK(prompt, return_tensors="pt")
    if AI["device"] == "cuda":
        ids = ids.to("cuda")
    return ids


def max_new(mode, text):
    """按题面条目数放宽网页上限: 十几条要求的页面 900 token 根本写不完, 写不完就撞截断护栏、
    又拒绝回写, 用户看到的就是"生成不出来"。封顶 2400 是拿时间换完整度, 再多就该拆题面了。"""
    base = MAX_NEW[mode]
    if mode in ("web", "web_plain", "web_split"):
        n = len(re.findall(r"(?m)^\s*\d{1,2}\s*[.、．)）]", text or "")) or 1
        return int(min(2400, max(base, 300 + 145 * n)))   # 注释也要占 token, 不留量就会挤掉正文
    if mode == "c" and detect_form(mode, text) != "plain":
        return 1100   # 填空/改错要把整段骨架抄回去再补说明注释, 700 会把末尾说明挤掉
    if mode == "c":
        # 多操作的编程题（结构体 + 排序/删除/改价这类）700 token 写不完，
        # 写到一半被截断就报 C1075 未闭合大括号——实测 t5 就是这么废的。
        n = (len(re.findall(r"[①②③④⑤⑥]", text or ""))
             + len(re.findall(r"(?m)^\s*\d{1,2}\s*[.、．)）]", text or "")))
        if n >= 3:
            return 1400
        return base
    return base


def repeat_loop(text, times=12):
    """同一行连刷 times 次 = 死循环。_Stop 是分段计数的, 续写前必须拿整篇再判一次,
    否则跑飞的模型每段都能重新攒满 12 次, 等于把刹车重置了三遍。"""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    return len(lines) >= times and len(set(lines[-times:])) == 1


def extend_web(mode, prompt, reply, cap, truncated, emit=None, stop_reason=""):
    """一轮没写到 </html> 就接着写: 拿已生成的原文当种子续, 每段仍是短生成(0.5B 一次写 1600 token
    容易跑飞, 拆段反而稳)。最多续两段。返回 (原文, 段数, 最后一段是否仍撞上限)。"""
    import torch
    from transformers import StoppingCriteriaList
    segs, tries = 1, 0
    looped = repeat_loop(reply)
    while tries < 2 and mode in ("web", "web_plain") and "</html" not in reply.lower():
        # 上一段是被重复刹车停的, 或整篇已经在刷重复 → 续写只会把废话续长, 直接收
        if CANCEL["on"] or looped or stop_reason == "repeat":
            break
        seed = tok_ids(prompt + reply)
        stop = _Stop(_TOK, html=True)
        t0 = time.time()
        with torch.no_grad():
            out = _MODEL.generate(**seed, max_new_tokens=cap, do_sample=False,
                                  stopping_criteria=StoppingCriteriaList([stop]))
        piece = _TOK.decode(out[0][seed["input_ids"].shape[1]:], skip_special_tokens=True)
        truncated = out.shape[1] - seed["input_ids"].shape[1] >= cap
        tries += 1
        if not piece.strip():
            break
        if emit:
            emit(piece)
        reply += piece
        segs += 1
        looped = looped or repeat_loop(reply) or stop.reason == "repeat"
        print("[ai] 第 %d 段续写 %d 字, %.1fs%s" % (
            segs, len(piece), time.time() - t0, "（检测到刷重复，停在这里）" if looped else ""))
    return reply, segs, truncated, looped


def strip_round_box(code, topic):
    """题面说方块/矩形却写了 border-radius:50% —— 那就是把方块画成圆。只删 50%，卡片圆角之类不动。"""
    if not re.search(r"方块|正方形|矩形|长方形", topic or ""):
        return code
    return re.sub(r"\s*border-radius\s*:\s*50\s*%\s*;?", "", code, flags=re.I)


STATE_RULE = {
    "dark": ".%s { background: #1a1d23; color: #e6e6e6; }",
    "hide": ".%s { display: none; }",
    "active": ".%s { color: #fff; background: #1f6feb; }",
    "other": ".%s { background: #eef4ff; border: 1px solid #1f6feb; }",
}


def define_toggled_class(code, topic):
    """JS 里 classList 切换的类名在样式里没有规则 → 点了没反应。按类名/题面猜一条基础写法补进 <style>，
    并带一条注释写明是后端补的，别让人以为模型真写对了。"""
    names = [n for n in class_names_from_js(code)
             if not re.search(r"\.%s[\s,{:>]" % re.escape(n), code)]
    if not names:
        return code
    block = []
    for n in sorted(names)[:3]:
        hint = n + " " + (topic or "")
        key = ("dark" if re.search(r"dark|night|theme|深|暗", hint, re.I) else
               "hide" if re.search(r"hide|hidden|none|隐", hint, re.I) else
               "active" if re.search(r"active|current|select|on|高亮|选中", hint, re.I) else "other")
        block.append("    /* 后端补的：JS 切换 .%s 但没有对应样式，先给一条基础写法，请按题目改 */\n    %s"
                     % (n, STATE_RULE[key] % n))
    add = "\n".join(block)
    m = re.search(r"<style[^>]*>", code, re.I)
    if m:
        return code[:m.end()] + "\n" + add + "\n" + code[m.end():]
    if re.search(r"</head\s*>", code, re.I):
        return re.sub(r"(</head\s*>)", "    <style>\n" + add + "\n    </style>\n    \\1", code, count=1, flags=re.I)
    return "<style>\n" + add + "\n</style>\n" + code


def attach_active(code, topic):
    """题面要「当前项高亮」、样式里也写了 .active，但没有任何元素挂上 → 给导航(或列表)里第一个链接挂上。"""
    if not re.search(r"高亮|当前项|选中|激活", topic or ""):
        return code
    if not re.search(r"\.active[\s,{:>]", code) or re.search(r"class=[\"'][^\"']*\bactive\b", code):
        return code
    m = re.search(r"<nav\b.*?</nav\s*>", code, re.S | re.I) or re.search(r"<ul\b.*?</ul\s*>", code, re.S | re.I)
    a, b = m.span() if m else (0, len(code))
    tag_m = re.search(r"<a\b[^>]*>", code[a:b], re.I)
    if not tag_m:
        return code
    tag = tag_m.group(0)
    pos = a + tag_m.start()
    cm = re.search(r"class\s*=\s*([\"'])(.*?)\1", tag, re.I)
    if cm:
        newtag = tag[:cm.start(2)] + (cm.group(2) + " active").strip() + tag[cm.end(2):]
    else:
        newtag = tag[:-1] + ' class="active">'
    return code[:pos] + newtag + code[pos + len(tag):]


def post_web(mode, code, topic="", assets=None, names=None):
    """网页的确定性后处理: 剪掉收尾标签之后的废话、修 head/body 重复、换掉不存在的图片、外链换 #、补 CSS，
    再补三刀小模型最容易"形对值空"的地方。外链分文件模式下样式/脚本不在这份代码里，三刀只对内联模式做。
    names 是浮窗报上来的同目录文件清单：本地真实图片原样保留，清单里没有或外链的才换占位块。
    有本地素材清单时，清单里真实存在的 <img src> 原样保留，路径写得不规范就按文件名归一。"""
    code = re.sub(r"(</\s*html\s*>).*$", r"\1", code, flags=re.S | re.I)
    code = fix_head_body(code)
    assets = clean_assets(assets) if assets else []
    if assets:
        def keep_local_img(m):
            tag = m.group(0)
            sm = re.search(r'\bsrc\s*=\s*(["\'])(.*?)\1', tag, re.I)
            actual = normalize_asset_ref(sm.group(2), assets) if sm else None
            if not actual:
                return IMG_PH
            if actual != sm.group(2):
                tag = tag[:sm.start(2)] + actual + tag[sm.end(2):]
            return tag
        code = re.sub(r"<img\b[^>]*>", keep_local_img, code, flags=re.I)
    else:
        code, _ = keep_local_images(code, names)
    # 全离线保证: 模型偶尔漏出外链, 一律替换成 #
    code = re.sub(r'((?:href|src)\s*=\s*)(["\'])https?://[^"\']*\2', r'\1\2#\2', code, flags=re.I)
    code = re.sub(r'url\(\s*https?://[^)]*\)', 'url(#)', code)
    if assets:
        def fix_local_url(m):
            raw = m.group(2).strip()
            if raw.startswith(("#", "data:", "blob:")):
                return m.group(0)
            actual = normalize_asset_ref(raw, assets)
            return "url(%s%s%s)" % (m.group(1), actual, m.group(3)) if actual else m.group(0)
        code = re.sub(r'url\(\s*(["\']?)([^)"\']+)(\1)\s*\)', fix_local_url, code, flags=re.I)
    if mode == "web":
        code = ensure_css(code)
    if mode in ("web", "web_plain"):
        code = strip_round_box(code, topic)
        code = define_toggled_class(code, topic)
        code = attach_active(code, topic)
    return fix_selector_hooks(fix_js_syntax(code))


def check_only(mode, text, code, files=None, names=None, refs=None, img_miss=None, assets=None):
    """对一段现成的代码跑和生成收尾同一套验收（不调模型、不改代码）。
    返回 (misses, compile, run, plan, form)；finish、/api/check、/api/rewrite 共用这一份规则。
    img_miss 由 finish 传入——它要在 post_web 换占位块之前对原文算，不传就自己算。"""
    form = detect_form(mode, text)
    if img_miss is None:
        img_miss = check_images(code, names) if mode in WEBISH else []
    js_miss = check_js_syntax(code, standalone=mode == "js") if mode in WEBISH or mode == "js" else []
    misses = _dedup(js_miss + check_code(mode, text, code) + img_miss
                    + check_cross(mode, code, files, names)
                    + check_asset_usage(mode, text, code, assets))[:4]
    if mode in WEBISH and ('class="c-nav"' in code or 'class="main-nav"' in code):
        from site_template import audit_site
        misses = _dedup(audit_site(text, code) + misses)
    plan = {}
    if mode == "web_split":
        amiss, plan = check_anchors(text, code)
        if not ANCHOR_RE.search(code):          # 一条锚点都没有 → 退化成承载 + 钩子数量核对
            amiss = (check_carriers(text, code) + check_hooks(text, code))[:4]
        misses = (misses + amiss)[:4]
    comp = {"state": "skip", "errors": [], "warnings": []}
    run = {"state": "skip", "stdout": "", "expected": "", "missing": [], "key": "", "match": None}
    if mode == "c":
        # 注入命中的前二条里若没有带期望输出的，就再按全库找一次：判分能力不该被注入预算卡掉
        fixed = fixed_c_task(text.split(RETRY_NOTE, 1)[0])
        key = {"id": "prompt-" + fixed[0], "expected": fixed[1]} if fixed else answer_key(refs)
        if not (key or {}).get("expected"):
            key = sample_anchor(text) or key
        fed = bool((key or {}).get("input"))
        # 编译器已经把"能编译但结果必错"的那几类喊出来了, 接回来当验收信号比再写十条正则靠谱
        probe = code
        expected_body = simple_return(mode, text)
        if expected_body and code.startswith(expected_body):
            # 单函数卷面无需提交 main。仅在编译副本中添加独立断言入口。
            name = re.match(r"int\s+(\w+)", expected_body).group(1)
            if name != "main":
                answers = (5, -2, 0) if "+" in expected_body else (6, -3, 0)
                tests = [f"{name}({a},{b}) != ({v})" for (a,b),v in zip(((2,3),(-3,1),(0,0)),answers)]
                probe += "\nint main(void){ return " + " || ".join(tests) + "; }"
                key = None
        st, errs, cmiss, rstate, rout = build_c(probe, ".c", stdin=(key or {}).get("input", ""))
        comp = {"state": st, "errors": errs, "warnings": cmiss}
        run = {"state": rstate, "stdout": rout[:600], "key": (key or {}).get("id") or "",
               "expected": ((key or {}).get("expected") or "")[:300], "missing": [], "match": None}
        if rstate in ("ok", "fail") and run["expected"]:
            same, miss_lines = fixed_c_match(fixed, rout) if fixed else out_match(rout, key["expected"])
            run["match"], run["missing"] = same, miss_lines
        # ①A: 只有编译错误算"必须重跑"的漏项; 警告照样摆出来给人看, 但用「编译警告：」前缀标开,
        #     retry_text 见到这个前缀就跳过 —— 免得为一条 C4244 白等一整轮。
        for m in cmiss:
            lab = "编译警告：" + m
            if lab not in misses:
                misses.append(lab)
        if st == "error" and errs:
            if "LNK" in errs[0]:
                misses.insert(0, "生成警告：调用了一个没定义的函数（链接失败），要么补上函数体要么别调")
            else:
                misses.insert(0, "编译不过：" + re.sub(r"^.*?\((\d+)\):\s*", r"第\1行 ", errs[0])[:90])
        elif rstate == "timeout" and (fixed or fed or not re.search(r"\bscanf", code)):
            # 只在"喂了样例还跑不完"或"压根不读输入却跑不完"时报，
            # 否则空 stdin 撞到 EOF 循环的误报会把人带去改一个没坏的地方
            misses.insert(0, "生成警告：程序能编译但没在限时内跑完（死循环或在等输入）")
        elif rstate == "crash":
            misses.insert(0, "生成警告：程序运行崩了")
        elif rstate == "fail" and (fixed or fed or expected_body):
            misses.insert(0, "生成警告：程序在题目指定条件下返回非零退出码，请检查输入和退出条件")
        elif run["match"] is False:
            misses.insert(0, "生成警告：运行输出和参考答案不一致")
        if fixed:
            source = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', "", code, flags=re.S)
            if re.search(r"\b(?:scanf(?:_s)?|getchar|gets(?:_s)?)\s*\(|\bfgets\s*\([^;]*\bstdin\b", source):
                misses.insert(0, "生成警告：题面已给定输出或行数，程序却额外读取键盘输入")
            if rstate == "skip" and st != "error":
                misses.insert(0, "未验证：程序未运行，无法确认题目指定的输出")
    return misses, comp, run, plan, form


def finish(mode, text, reply, latency, truncated, hints, cancelled=False, files=None, segs=1,
           looped=False, refs=None, names=None, assets=None):
    """模型原文 → 响应体(后处理 + 静态验收 + 漏项建议); 网页结果顺手记下来给 /preview 用"""
    if mode == "qa":
        # 问答: 模型原文就是答案, 既不能剥代码块也不能做代码验收(漏项空 → 也不会补第二轮)
        ans = reply.strip()
        if not ans:
            return {"ok": False, "reason": "模型没有返回内容", "latency_s": latency}
        return {"ok": True, "code": ans, "latency_s": latency, "model": AI["model"],
                "kind": "ai", "truncated": truncated, "cancelled": cancelled,
                "misses": [], "adds": {}, "hints": len(hints), "plan": {},
                "form": "plain", "notes": "",
                "run": {"state": "skip", "stdout": "", "expected": "",
                        "missing": [], "key": "", "match": None},
                "compile": {"state": "skip", "errors": [], "warnings": []},
                "segments": segs, "refs": refs or []}
    code = extract_code(reply)
    if not code:
        return {"ok": False, "reason": "模型没有返回代码", "latency_s": latency}
    form = detect_form(mode, text)
    notes = ""
    if mode == "c":
        # 先做安全函数改写再补说明注释：说明里引用的是「最终交上去的那行」，
        # 顺序反了会把 post_c 补的 sizeof 漏在注释外
        code = post_c(code, text)
        if form != "plain":
            code, added = ensure_form_notes(code, form, text)
            notes = "后端按差异补的" if added else "模型自己写的"
    # 图片漏项必须在 post_web 把不存在的图片换成占位块之前对原文算，所以放在外面传给 check_only
    img_miss = check_images(code, names) if mode in WEBISH else []
    if mode in WEBISH:
        code = post_web(mode, code, text, names=names, assets=assets)
        LAST_WEB.update({"code": code, "mode": mode, "ts": time.time(),
                         "assets": clean_assets(assets)})
    misses, comp, run, plan, form = check_only(mode, text, code, files, names, refs,
                                               img_miss=img_miss, assets=assets)
    if looped:
        lab = "生成警告：模型在重复同一段内容，已提前停止"
        if lab not in misses:
            misses.append(lab)
    if mode in WEBISH:
        safe = fix_vue_undeclared(code)
        if safe != code:
            code = safe
            LAST_WEB.update({"code": code, "mode": mode, "ts": time.time()})
    n_keep = 6 if _mode_key(mode) == "c" else 4
    body = {"ok": True, "code": code, "latency_s": latency,
            "model": AI["model"], "kind": "ai", "truncated": truncated, "cancelled": cancelled,
            "misses": misses[:n_keep], "adds": miss_adds(misses[:n_keep]), "hints": len(hints),
            "plan": plan, "compile": comp, "run": run, "form": form, "notes": notes,
            "segments": segs, "refs": refs or []}
    if mode == "c":
        try:
            body["g_b64"] = base64.b64encode(code.encode("gbk")).decode("ascii")
            body["enc"] = "gbk"
        except UnicodeEncodeError:
            body["enc"] = "utf8"
    return body


def gen_round(mode, text, files=None, names=None, assets=None):
    """跑一轮生成(不含漏项补做); 网页没写到 </html> 会自动分段续写"""
    import torch
    from transformers import StoppingCriteriaList
    prompt, hints, refs = build_prompt(mode, text, assets)
    ids = tok_ids(prompt)
    cap = max_new(mode, text)
    stop = _Stop(_TOK, html=mode in WEBISH)
    CANCEL["on"] = False
    t0 = time.time()
    with torch.no_grad():
        out = _MODEL.generate(**ids, max_new_tokens=cap, do_sample=False,
                              stopping_criteria=StoppingCriteriaList([stop]))
    reply = _TOK.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
    truncated = out.shape[1] - ids["input_ids"].shape[1] >= cap
    reply, segs, truncated, looped = extend_web(mode, prompt, reply, cap, truncated,
                                                None, stop.reason)
    return finish(mode, text, reply, round(time.time() - t0, 1), truncated, hints,
                  CANCEL["on"], files, segs, looped, refs=refs, names=names, assets=assets)


RETRY_NOTE = "\n\n补做（上一版漏了这几条，必须做到）：\n"


def _compile_errs(body):
    """编译器诊断 → 「第N行 原文」列表。errs 里是带临时目录路径的原始行，
    补跑提示直接引用才改得到点上（模型看不到编译日志，只能从提示里读到报错）。"""
    out = []
    for e in (body.get("compile") or {}).get("errors") or []:
        s = re.sub(r"^.*?\((\d+)\):\s*", r"第\1行 ", str(e)).strip()[:160]
        if s and s not in out:
            out.append(s)
    return out


def retry_text(base, body):
    """检查器发现可修复的确定性问题时，追加对应修复要求再生成一轮。"""
    if not body.get("ok") or CANCEL["on"]:
        return ""
    adds = body.get("adds") or {}
    misses = body.get("misses") or []
    lines = [adds[m] if adds[m].startswith("- ") else "- " + adds[m]
             for m in misses if adds.get(m)]
    if (body.get("compile") or {}).get("state") == "error":
        errs = _compile_errs(body)
        # 非 LNK 时第一条已由「编译不过：…」写进 adds，不重复列
        rest = errs[1:3] if any(str(m).startswith("编译不过") for m in misses) else errs[:3]
        if rest:
            lines.append("- 编译器报错原文（照它改，别动没报错的地方）：\n    " + "\n    ".join(rest))
    return base + RETRY_NOTE + "\n".join(lines) if lines else ""


def pick_round(b1, b2):
    """第二轮漏项更少才算赢，否则保留第一轮；两轮情况都记进 retry 给浮窗显示"""
    info = {"before": b1.get("misses") or [], "after": b2.get("misses") or [],
            "latency1": b1.get("latency_s"), "latency2": b2.get("latency_s")}
    better = (b2.get("ok") and len(b2.get("misses") or []) < len(b1.get("misses") or [])
              and not (b2.get("truncated") and not b1.get("truncated")))
    win = b2 if better else b1
    win["retry"] = dict(info, took=2 if better else 1)
    t1, t2 = b1.get("latency_s") or 0, b2.get("latency_s") or 0
    if isinstance(t1, (int, float)) and isinstance(t2, (int, float)):
        win["latency_s"] = round(t1 + t2, 1)   # 用户实际等了两轮, 状态行要说真话
    return win




def simple_return(mode, text):
    """仅处理题意明确、函数体只有一个 return 的二元整数运算。"""
    form = detect_form(mode, text)
    if form not in ("fill", "fix") or SRC_HEAD not in text:
        return None
    prompt, src = text.split(SRC_HEAD, 1)
    src = src.strip()
    ops = [op for pattern, op in ((r"之和|求和|的和|相加", "+"),
                                   (r"之积|乘积|相乘", "*")) if re.search(pattern, prompt)]
    if len(ops) != 1 or re.search("不要|不能|不允许|禁止|绝对值|平方|取模|平均|最大|最小", prompt):
        return None
    match = re.fullmatch(r"int\s+\w+\s*\(\s*int\s+(\w+)\s*,\s*int\s+(\w+)\s*\)\s*\{\s*return\s+([^;]+?)(?:\s*;\s*\})", src)
    if not match:
        return None
    a, b, expr = match.groups()
    if form == "fill" and not re.fullmatch("_{3,}", expr):
        return None
    if form == "fix" and not re.fullmatch(re.escape(a)+r"\s*[-+*/]\s*"+re.escape(b), expr):
        return None
    return src[:match.start(3)] + a + " " + ops[0] + " " + b + src[match.end(3):]


def fixed_c_task(text):
    """仅认完整的固定输出指令。带输入、算法、填空等追加条件的题照旧走原流程。"""
    prompt = text.strip()
    action = r"(?:请\s*)?(?:用\s*C\s*语言\s*)?(?:只|仅)?(?:输出|打印)\s*[：:]?\s*"
    tri = re.fullmatch(action + r"([1-9]\d?)\s*行(?:的)?直角三角形[。]?", prompt)
    if tri:
        n = int(tri[1])
        return "triangle", "\n".join("*" * i for i in range(1, n + 1))
    m = re.fullmatch(action + r'(?:字符串\s*)?(?:"([^"\r\n]{1,80})"|“([^”\r\n]{1,80})”|'
                     r'([A-Za-z0-9][A-Za-z0-9 ,.!_-]{0,80}?))(?:的完整程序)?[。]?', prompt)
    if not m:
        return None
    value = next(v for v in m.groups() if v is not None).strip()
    if not value or not value.isprintable():
        return None
    # 单个变量、表达式和数列不能凭「输出」两个字当作常量答案。
    if m[3] and not re.search("只输出|仅输出|字符串", prompt):
        if not re.fullmatch(r"[A-Za-z]{2,}(?:[, ]+[\w]+)*[.!]?|[0-9]+", value):
            return None
    try:
        value.encode("gbk")
    except UnicodeEncodeError:
        return None
    return "literal", value


def fixed_output(mode, text):
    task = fixed_c_task(text) if mode == "c" else None
    if not task:
        return None
    kind, value = task
    if kind == "triangle":
        n = len(value.splitlines())
        body = (f"    for (int i = 1; i <= {n}; ++i) {{\n"
                "        for (int j = 0; j < i; ++j) {\n"
                "            putchar('*');\n"
                "        }\n"
                "        putchar('\\n');\n"
                "    }")
    else:
        body = '    puts(' + json.dumps(value, ensure_ascii=False) + ');'
    return '#include <stdio.h>\nint main(void) {\n' + body + '\n    return 0;\n}'


def fixed_c_match(task, output):
    kind, expected = task
    actual = output.strip()
    if kind == "triangle":
        actual = re.sub(r"[ \t]", "", actual)
    # 普通输出题的题库判分会忽略换行且允许额外提示语，此处要求整份输出吻合。
    return (True, []) if actual == expected else (False, [expected[:300]])


def ensure_box_runtime(boxspec, used):
    """盒模型渲染出 vue 页时，把 Vue 运行库拷到 boxes.json 同目录，省得导出后再手动放文件"""
    name = next((str(n) for n in (used or [])
                 if str(n).replace("\\", "/").lower().endswith("vue-2.7.16.min.js")), "")
    if not name or not isinstance(boxspec, str) or not boxspec:
        return
    p = os.path.abspath(boxspec)
    if not os.path.isdir(p) and not os.path.isfile(p):
        return
    parts = name.replace("\\", "/").split("/")
    src = os.path.join(ROOT, *parts)
    dst = os.path.join(p if os.path.isdir(p) else os.path.dirname(p), *parts)
    if not os.path.isfile(src) or os.path.exists(dst):
        return
    try:
        d = os.path.dirname(dst)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        shutil.copyfile(src, dst)
    except OSError:
        pass


def _build_label():
    """拼装器命中时给响应体标个来源，浮窗按这个显示走了哪条路"""
    return {"mockup": "效果图版式拼装", "boxspec": "盒模型渲染"}.get(
        getattr(assembler, "LAST_PATH", ""), "确定性拼装器")



def _qa_drill_result(text, emit=None):
    """Resolve exact local exercise matches, including OCR screenshot wrappers.
    Deliberately uses lookup_drill's exact matching. A bare underscore is not
    enough to infer which answer belongs in a blank.
    """
    from review_exercises import lookup_drill
    query = re.sub(r"^截图题目识别（[^）]*）：\s*", "", text or "", count=1).strip()
    query = re.sub(r"(?m)^\[\d+\s*,\s*\d+\s+\d+x\d+\]\s*", "", query).strip()
    answer = lookup_drill(query)
    if not answer:
        return None
    if emit is not None:
        emit(answer)
    result = finish("qa", text, answer, 0, False, [])
    result["model"] = "本地复习题库"
    return result

def site_result(text, files=None, assets=None):
    """企业门户模板：不走 0.5B 模型，直接由内置模板按题面/素材生成完整首页。
    结构和素材由模板保证，所以速度快、质量稳定；文案是示例，浮窗仍会当成网页结果展示并允许回写。"""
    from site_template import build_site_page, audit_site
    t0 = time.time()
    code, notes = build_site_page(text, clean_assets(assets), files or {})
    LAST_WEB.update({"code": code, "mode": "site", "ts": time.time(),
                     "assets": clean_assets(assets)})
    return {"ok": True, "code": code, "latency_s": round(time.time() - t0, 2),
            "model": "企业门户模板", "kind": "template", "truncated": False, "cancelled": False,
            "misses": audit_site(text, code), "adds": {}, "hints": 0, "plan": {},
            "compile": {"state": "skip", "errors": [], "warnings": []},
            "segments": 1, "refs": [], "notes": notes or []}


def vuedemo_result(text, files=None, assets=None):
    """Vue 3 核心特性演示模板：同样不依赖 0.5B 模型，直接生成离线可运行的 Vue 3 演示页。
    包含数据绑定、v-bind/v-on/v-if/v-show/v-for/v-model、计算属性、监听器和表单。"""
    from vue3_template import build_vue3_demo_page
    t0 = time.time()
    clean = clean_assets(assets)
    code, notes = build_vue3_demo_page(text, clean, files or {})
    LAST_WEB.update({"code": code, "mode": "vuedemo", "ts": time.time(), "assets": clean})
    return {"ok": True, "code": code, "latency_s": round(time.time() - t0, 2),
            "model": "Vue 3 演示模板", "kind": "template", "truncated": False, "cancelled": False,
            "misses": [], "adds": {}, "hints": 0, "plan": {},
            "compile": {"state": "skip", "errors": [], "warnings": []},
            "segments": 1, "refs": [], "notes": notes or []}


def do_generate(mode, text, files=None, auto_retry=True, names=None, base=None, mockup=None,
                boxspec=None, stack=None, assets=None):
    if mode == "site":
        return site_result(text, files, assets)
    if mode == "vuedemo":
        return vuedemo_result(text, files, assets)
    literal = simple_return(mode, text) or fixed_output(mode, text)
    if literal:
        return finish(mode, text, literal, 0, False, [])
    if assembler is not None:
        built, used = assembler.try_build(mode, text, names, base=base, mockup=mockup,
                                          boxspec=boxspec, stack=stack)
        if built:
            ensure_box_runtime(boxspec, used)
            result = finish(mode, text, built, 0, False, [],
                            names=names if names is not None else used)
            result["model"] = _build_label()
            return result
    if mode == "qa":
        result = _qa_drill_result(text)
        if result:
            return result
    b1 = gen_round(mode, text, files, names, assets)
    t2 = retry_text(text, b1) if auto_retry else ""
    if not t2:
        return b1
    return pick_round(b1, gen_round(mode, t2, files, names, assets))


REWRITE_SYSTEM = ("你是一名严谨的代码修改老师。只改学生指定的那一小段代码，其余代码一行不动。"
                  "只输出替换这段的新代码本身，不要输出整份文件，不要解释，不要代码围栏。")
REWRITE_SYSTEM_FULL = ("你是一名严谨的代码修改老师。修改用户给出的完整代码，然后输出修改后的完整代码。"
                       "只改要求的地方，其余部分原样保留。不要解释，不要代码围栏。")
FENCE_LANG = {"c": "c", "web": "html", "web_plain": "html", "web_split": "html",
              "css": "css", "js": "js"}


def rewrite_prompt(mode, text, code, target, instruction):
    lang = FENCE_LANG.get(mode, "code")
    ask = (instruction or "").strip() or "按题面要求修正这段代码，让它符合题目"
    return ("题面：\n" + (text or "（没写题面）") +
            "\n\n完整代码（只作上下文，不要输出它）：\n```" + lang + "\n" + code +
            "\n```\n\n只重写下面这段选中的代码（其余代码保持不变）：\n```" + lang + "\n" + target +
            "\n```\n\n修改要求：" + ask +
            "\n只输出替换这段的新代码（不要整份文件、不要解释、不要 ``` 围栏），其余代码一行都不要重复。")


def full_rewrite_prompt(mode, text, code, target, instruction):
    lang = FENCE_LANG.get(mode, "code")
    ask = (instruction or "").strip() or "按题面要求修正这段代码，让它符合题目"
    return ("题面：\n" + (text or "（没写题面）") +
            "\n\n完整代码：\n```" + lang + "\n" + code + "\n```\n\n"
            "要改的位置（原文）：\n```\n" + target + "\n```\n\n"
            "修改要求：" + ask +
            "\n输出修改后的完整代码（只改这一处，其余一行不动；不要 ``` 围栏、不要解释）。")


def do_rewrite(mode, text, code, target, instruction="", files=None, names=None, refs=None, offset=None):
    """重写选中的片段：先试「只出替换片段」；0.5B 看到大围栏经常整份照抄，
    抄就退一步让它整份重出（改对整份的实测比改片段靠谱）。两条路都跑同一套验收，
    C 编译不过时带报错原文再补一轮。改动范围由浮窗预览的改动行高亮兜底。"""
    t0 = time.time()
    ask = (instruction or "").strip() or "按题面要求修正这段代码，让它符合题目"
    cap = max(300, min(1200, int(len(target) * 2) + 120))
    fcap = max(600, min(1500, int(len(code) * 2) + 200))

    def attempt(rep):
        if not rep:
            return None, None, "模型没有返回内容"
        if rep == target:
            return None, None, "模型没有改动这段代码（输出和原片段一样）"
        if target in rep and len(rep) > len(target) + 20:
            return None, None, "模型把整段代码都抄回来了，不是只改这一小段；把选区选小一点再试"
        start = code.index(target) if offset is None else offset
        new_code = code[:start] + rep + code[start+len(target):]
        if offset is not None:
            risk = assist.rewrite_risk(mode, code, new_code, target, rep)
            if risk:
                return None, None, risk
        return rep, (new_code,) + check_only(mode, text, new_code, files, names, refs), ""

    def full_try(prompt):
        if offset is not None:
            return None, None, "无法仅重写选区，已保留原文"
        rep2 = extract_code(_box_ai_gen(REWRITE_SYSTEM_FULL, prompt, fcap))
        if not rep2:
            return None, None, "模型没有返回内容"
        if rep2 == code:
            return None, None, "小模型没能改出这一段（输出和原来一样）；把要求写得更具体一点再试"
        return rep2, (rep2,) + check_only(mode, text, rep2, files, names, refs), ""

    rep, res, why = attempt(extract_snippet(
        _box_ai_gen(REWRITE_SYSTEM, rewrite_prompt(mode, text, code, target, ask), cap)))
    scope = "snippet"
    if res is None and offset is None:
        rep, res, why = full_try(full_rewrite_prompt(mode, text, code, target, ask))
        scope = "full"
    if res is None:
        return {"ok": False, "reason": why, "latency_s": round(time.time() - t0, 1)}
    retried = False
    if mode == "c" and res[2].get("state") == "error" and res[2].get("errors"):
        errs = _compile_errs({"compile": res[2]})[:2]
        if scope == "snippet":
            again = (rewrite_prompt(mode, text, code, target, ask)
                     + "\n\n你上一版替换成：\n```\n" + rep[:800]
                     + "\n```\n但拼回后编译不过：\n- " + "\n- ".join(errs)
                     + "\n请照报错重新输出替换这段的新代码（只输出片段，不要整份文件）。")
            rep2, res2, _ = attempt(extract_snippet(_box_ai_gen(REWRITE_SYSTEM, again, cap)))
        else:
            again = (full_rewrite_prompt(mode, text, code, target, ask)
                     + "\n\n你上一版输出编译不过：\n- " + "\n- ".join(errs)
                     + "\n请照报错重新输出修改后的完整代码。")
            rep2, res2, _ = full_try(again)
        if res2 is not None and (res2[2].get("state") == "ok" or len(res2[1]) <= len(res[1])):
            rep, res, retried = rep2, res2, True
    # 片段路拼回后还是编译不过：整份重出再补最后一轮（实测 0.5B 整份改对比拼片段靠谱）
    if mode == "c" and scope == "snippet" and res[2].get("state") == "error":
        errs = _compile_errs({"compile": res[2]})[:2]
        again = (full_rewrite_prompt(mode, text, code, target, ask)
                 + "\n\n你上一版拼回后编译不过：\n- " + "\n- ".join(errs)
                 + "\n请照报错输出修改后的完整代码（不要 ``` 围栏、不要解释）。")
        rep3, res3, _ = full_try(again)
        if res3 is not None and (res3[2].get("state") == "ok" or len(res3[1]) < len(res[1])):
            rep, res, scope, retried = rep3, res3, "full", True
    new_code, misses, comp, run, plan, form = res
    if offset is not None:
        reason = assist.rewrite_risk(mode, code, new_code, target, rep)
        if any(item.startswith("脚本语法错误") for item in misses):
            return {"ok":False,"reason":"改写后脚本语法错误，已保留原文"}
        if reason or comp.get("state") == "error":
            return {"ok":False,"reason":reason or "改后编译失败，已保留原文"}
    return {"ok": True, "code": new_code, "replacement": rep, "scope": scope,
            "misses": misses, "adds": miss_adds(misses), "compile": comp, "run": run,
            "plan": plan, "form": form, "retried": retried,
            "latency_s": round(time.time() - t0, 1), "model": AI["model"]}


def stream_round(mode, text, emit, files=None, names=None, assets=None):
    """流式跑一轮(含分段续写): 模型原文逐片交给 emit, emit 返回 False 表示客户端跑了"""
    import torch
    from transformers import StoppingCriteriaList, TextIteratorStreamer
    prompt, hints, refs = build_prompt(mode, text, assets)
    cap = max_new(mode, text)
    t0 = time.time()
    parts, segs = [], 0
    seed_ids = tok_ids(prompt)
    truncated = False
    while True:
        segs += 1
        stop = _Stop(_TOK, html=mode in WEBISH)
        CANCEL["on"] = False
        streamer = TextIteratorStreamer(_TOK, skip_prompt=True, skip_special_tokens=True)
        box = {}

        def run(sd=seed_ids, st=stop, strm=streamer):
            with torch.no_grad():
                box["out"] = _MODEL.generate(**sd, max_new_tokens=cap, do_sample=False,
                                             stopping_criteria=StoppingCriteriaList([st]),
                                             streamer=strm)

        th = threading.Thread(target=run, daemon=True)
        th.start()
        buf = []
        for piece in streamer:
            if not piece:
                continue
            buf.append(piece)
            if not emit(piece):
                CANCEL["on"] = True
                break
        th.join()
        out = box.get("out")
        if out is None:
            return {"ok": False, "reason": "生成被中断", "latency_s": round(time.time() - t0, 1)}
        truncated = out.shape[1] - seed_ids["input_ids"].shape[1] >= cap
        parts.append("".join(buf))
        reply = "".join(parts)
        if (CANCEL["on"] or segs >= 3 or mode not in ("web", "web_plain")
                or "</html" in reply.lower() or stop.reason == "repeat" or repeat_loop(reply)):
            break
        seed_ids = tok_ids(prompt + reply)
        print("[ai] 流式续写第 %d 段" % (segs + 1))
    return finish(mode, text, "".join(parts), round(time.time() - t0, 1), truncated, hints,
                  CANCEL["on"], files, segs, repeat_loop("".join(parts)), refs=refs, names=names, assets=assets)


def do_generate_stream(mode, text, emit, files=None, auto_retry=True, names=None, base=None, mockup=None,
                         boxspec=None, stack=None, assets=None):
    """边生成边把模型原文交给 emit; 收尾返回和 do_generate 同形状的响应体。
    后处理只能在完整文本上做, 所以流里推的是模型原文, 处理完的整份代码走最后的 done 事件。
    漏项非空时自动补第二轮(中间推一条分隔说明), 取漏项更少的那轮。"""
    if mode == "site":
        result = site_result(text, files, assets)
        emit(result["code"])
        return result
    if mode == "vuedemo":
        result = vuedemo_result(text, files, assets)
        emit(result["code"])
        return result
    literal = simple_return(mode, text) or fixed_output(mode, text)
    if literal:
        emit(literal)
        return finish(mode, text, literal, 0, False, [])
    if assembler is not None:
        built, used = assembler.try_build(mode, text, names, base=base, mockup=mockup,
                                          boxspec=boxspec, stack=stack)
        if built:
            ensure_box_runtime(boxspec, used)
            emit(built)
            result = finish(mode, text, built, 0, False, [],
                            names=names if names is not None else used)
            result["model"] = _build_label()
            return result
    if mode == "qa":
        result = _qa_drill_result(text, emit)
        if result:
            return result
    b1 = stream_round(mode, text, emit, files, names, assets)
    t2 = retry_text(text, b1) if auto_retry else ""
    if not t2:
        return b1
    emit("\n\n<!-- 上一版漏了几条，后端自动按漏项补做第二轮 -->\n")
    b2 = stream_round(mode, t2, emit, files, names, assets)
    return pick_round(b1, b2)


def inline_preview_files(code, files):
    """预览引用式页面时，把浮窗推来的 style.css / app.js 就地内联进这一份副本。
    只影响预览，回写到用户文件里的代码仍然是外链。"""
    def pick(ref):
        name = str(ref).split("/")[-1].split("?")[0]
        return files.get(name)

    def sub_css(m):
        text = pick(m.group(1))
        return "<style>\n%s\n</style>" % text if text else m.group(0)

    def sub_js(m):
        text = pick(m.group(1))
        return "<script>\n%s\n</script>" % text if text else m.group(0)
    code = re.sub(r"<link[^>]+href=[\"']([^\"']+\.css)[\"'][^>]*>", sub_css, code, flags=re.I)
    code = re.sub(r"<script[^>]+src=[\"']([^\"']+\.js)[\"'][^>]*>\s*</script>", sub_js, code, flags=re.I)
    return code


def clean_files(raw):
    """浮窗随请求带上来的同目录文件：只收 .css/.js/.html，按 basename 存，条数和单文件大小都设上限。
    服务端只用这些内容做验收和预览，绝不自己去读盘。"""
    files = {}
    for k, v in list((raw or {}).items())[:10]:
        name = os.path.basename(str(k))
        if name.lower().endswith((".css", ".js", ".html", ".htm")) \
                and isinstance(v, str) and len(v) < 200000:
            files[name] = v
    return files


def clean_names(raw):
    """浮窗报上来的同目录文件清单（相对路径）：只收名字不读内容。None 表示没报，按旧行为处理。"""
    if raw is None:
        return None
    out = set()
    for k in list(raw)[:300]:
        name = str(k).replace("\\", "/").strip()
        while name.startswith("./"):
            name = name[2:]
        if name and len(name) <= 200:
            out.add(name.lower())
    return out


def take_preview_files(d):
    r = clean_files(d.get("files"))
    LAST_WEB["files"] = r
    return {"ok": True, "count": len(r)}


def preview_asset_mime(path):
    ext = os.path.splitext(path)[1].lower()
    return {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
            ".bmp": "image/bmp", ".ico": "image/x-icon", ".avif": "image/avif"}.get(
                ext, "application/octet-stream")


def take_preview_assets(d):
    """浮窗在打开预览/生成时显式上传的图片：{path: base64} 或 [{path,data}]。
    只进内存字典 PREVIEW_ASSETS，服务端仍不读项目目录；每次上传整体替换，避免旧图残留。"""
    global PREVIEW_ASSETS
    raw = d.get("assets") if isinstance(d, dict) else None
    items = []
    if isinstance(raw, dict):
        items = [{"path": k, "data": v} for k, v in raw.items()]
    elif isinstance(raw, list):
        items = raw
    allowed = {a["path"] for a in clean_assets(items)}
    reg, total = {}, 0
    for item in items:
        if not isinstance(item, dict):
            continue
        p = str(item.get("path") or "").strip().replace("\\", "/")
        while p.startswith("./"):
            p = p[2:]
        if p not in allowed or p in reg:
            continue
        data = item.get("data") if item.get("data") is not None else item.get("b64")
        if not isinstance(data, str):
            continue
        if data.startswith("data:") and "," in data:
            data = data.split(",", 1)[1]
        try:
            blob = base64.b64decode(data, validate=False)
        except Exception:
            continue
        if not blob or len(blob) > PREVIEW_ASSET_MAX or total + len(blob) > PREVIEW_ASSET_TOTAL:
            continue
        total += len(blob)
        reg[p] = {"bytes": blob, "mime": preview_asset_mime(p)}
    PREVIEW_ASSETS = reg
    return {"ok": True, "count": len(reg), "bytes": total}


def rewrite_preview_assets(code):
    """预览副本把清单图片的相对地址改到 /preview-assets/…，运行时由内存里的图提供。
    只改 src=/href=/url() 里的地址，不改代码正文和生成结果。"""
    for path in sorted(PREVIEW_ASSETS, key=len, reverse=True):
        url = "/preview-assets/" + quote(path, safe="/")
        pp = re.escape(path)
        code = re.sub(r'(?P<pre>\b(?:src|href)\s*=\s*["\'])(?:\./)?' + pp + r'(?P<post>["\'])',
                      lambda m, u=url: m.group("pre") + u + m.group("post"), code, flags=re.I)
        code = re.sub(r'(?P<pre>url\(\s*["\']?)(?:\./)?' + pp + r'(?P<post>["\']?\s*\))',
                      lambda m, u=url: m.group("pre") + u + m.group("post"), code, flags=re.I)
    return code


def preview_page():
    """/preview 的页面: 最近一次网页生成结果 + 2 秒自动刷新。
    只吐内存里存的那份代码, 不接受路径参数——本机回环服务也不开任意文件读。
    刷新 meta 只注入在这个预览通道里, 回写到用户文件的代码不带它。"""
    meta = '<meta http-equiv="refresh" content="2">'
    code = inline_preview_files(LAST_WEB["code"], LAST_WEB.get("files") or {})
    if LAST_WEB.get("mode") in ("site", "vuedemo"):
        meta = ""  # 模板页有轮播/表单交互，预览不自动刷新以免重置状态
    # Vue 页面正式文件引用同目录离线运行库；预览在回环服务里打开，
    # 因此只在预览副本中内联运行库，不改生成代码。
    for runtime in ("vue-2.7.16.min.js", "vue3.js"):
        pat = re.compile(r"<script\b[^>]*src\s*=\s*[\"'](?:\./)?assets/%s[\"'][^>]*>\s*</script>"
                         % re.escape(runtime), re.I)
        if not pat.search(code):
            continue
        meta = ""  # Vue 演示页有交互状态，预览不自动刷新以免重置计数器
        try:
            with open(os.path.join(ROOT, "assets", runtime), "r", encoding="utf-8") as f:
                payload = f.read()
            code = pat.sub(lambda m, p=payload: ' <script src="data:text/javascript;base64,' + base64.b64encode(p.encode("utf-8")).decode("ascii") + '"></script>', code, count=1)
        except OSError:
            pass
    code = rewrite_preview_assets(code)
    if not code:
        return ('<!DOCTYPE html><html><head><meta charset="utf-8">' + meta + '<title>预览</title></head>'
                '<body style="font:16px/1.9 \'Microsoft YaHei\',sans-serif;padding:48px;color:#555">'
                '<h2 style="color:#2b5aa6">还没有网页生成记录</h2>'
                '<p>在浮窗里生成一次网页代码，这个页面就会每 2 秒自动刷新显示最新结果，'
                '之后每次重新生成都不用手动按 F5。</p></body></html>')
    m = re.search(r"<head[^>]*>", code, re.I)
    if m:
        return code[:m.end()] + meta + code[m.end():]
    m = re.search(r"<html[^>]*>", code, re.I)
    if m:
        return code[:m.end()] + "<head>" + meta + "</head>" + code[m.end():]
    return meta + code


def reload_model():
    """模型加载失败（比如内存被挤爆时报 Errno 22）之后，AI["state"] 会永远停在 error，
    浮窗只能干等 60 秒再报“后端启动失败”。给它一个重新加载的入口。"""
    if AI["state"] == "loading":
        return {"ok": True, "reloading": False, "state": "loading"}
    AI["state"] = "loading"
    AI["error"] = ""
    threading.Thread(target=load_model, daemon=True).start()
    return {"ok": True, "reloading": True, "state": "loading"}


BOX_AI_TYPES = ("文字", "列表", "导航", "滚动文字")
BOX_AI_CAP = {"文字": 320, "列表": 200, "导航": 140, "滚动文字": 110}


def _box_ai_ask(btype, box, instruction, topic):
    """按盒模型类型拼一条「只出内容」的提示词；返回 (system, user, 条数上限)"""
    w = int(box.get("w") or 0)
    h = int(box.get("h") or 0)
    theme = ("页面主题：" + topic + "\n") if topic else ""
    want = "用户要求：" + instruction + "\n"
    if btype == "导航":
        n = max(2, min(7, int(round(w / 100.0))))
        return ("你是一名网页内容编辑，只输出网页导航栏的栏目名称。",
                "请为一个网页导航栏写 %d 个栏目名称。\n"
                "- 每行只写一个名称，名称 2 到 6 个字\n"
                "- 不要编号、不要序号、不要符号、不要任何解释、不要复述用户要求\n"
                "%s%s\n栏目名称：" % (n, theme, want), n)
    if btype == "列表":
        n = max(2, min(8, int(round(h / 30.0))))
        return ("你是一名网页内容编辑，只输出网页列表的条目。",
                "请为一个网页列表写 %d 条条目。\n"
                "- 每行只写一条，每条不超过 20 个字\n"
                "- 不要编号、不要序号、不要符号、不要任何解释、不要复述用户要求\n"
                "%s%s\n条目：" % (n, theme, want), n)
    if btype == "文字":
        n = max(30, min(400, int(round(w / 14.0)) * max(1, int(round(h / 24.0)))))
        return ("你是一名网页内容编辑，只输出网页正文文字。",
                "请写一段网页正文文字，大约 %d 个字。\n"
                "- 只输出正文，不要标题、不要小标题、不要任何解释\n"
                "%s%s\n正文：" % (n, theme, want), n)
    return ("你是一名网页内容编辑，只输出一条滚动公告的文字。",
            "请写一条网页滚动公告的文字。\n"
            "- 只输出一行文字，不超过 40 个字\n"
            "- 不要编号、不要符号、不要任何解释\n"
            "%s%s\n公告文字：" % (theme, want), 1)


_AI_FENCE = re.compile(r"(?m)^\s*```.*$")
_AI_LEAD = re.compile(r"^\s*(?:\d{1,2}|[一二三四五六七八九十]+)\s*[.、．)）:：]\s*"
                      r"|^\s*[-*·•>▶]+\s*|^\s*[（(]\d{1,2}[)）]\s*")
_AI_LABEL = re.compile(r"^(栏目名称|导航栏?|条目|列表|正文|公告文字|内容)\s*[:：]\s*$")


def _ai_lines(reply):
    out = []
    for ln in _AI_FENCE.sub("", reply or "").splitlines():
        ln = ln.strip()
        if not ln or _AI_LABEL.match(ln):
            continue
        ln = _AI_LEAD.sub("", ln).strip().strip("「」“”\"'")
        if ln:
            out.append(ln)
    return out


def _is_cjk(ch):
    return ("\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f"
            or "\uff00" <= ch <= "\uffef")


def _ai_join(lines):
    """把模型分行的正文并成一段：中文行之间不加空格，中英交界才补一个空格"""
    out = ""
    for ln in lines:
        if not out:
            out = ln
        elif _is_cjk(out[-1]) and _is_cjk(ln[0]):
            out += ln
        else:
            out += " " + ln
    return out


_AI_SPLIT = re.compile(r"[、，,;；]")
_AI_COLON = re.compile(r"[:：]")
_AI_JUNK = re.compile(r"例如|如下|注意|要求|说明|不要|请写|以下是")


def _ai_parts(lines, cap):
    """一行里冒号前面常是模型复述的要求，只留冒号后面的；再按顿号/逗号拆成条目"""
    out = []
    for ln in lines:
        if _AI_COLON.search(ln):
            ln = _AI_COLON.split(ln)[-1].strip()
        for p in _AI_SPLIT.split(ln):
            p = p.strip()
            if p and len(p) <= cap and not _AI_JUNK.search(p):
                out.append(p)
    return out


def _ai_take(parts, limit):
    got, seen = [], set()
    for x in parts:
        if x in seen:
            continue
        seen.add(x)
        got.append(x)
        if len(got) >= limit:
            break
    return got


def parse_box_ai(btype, reply, limit):
    """模型原文 → 盒模型的 ai 字段；一条可用内容都没有就返回 None"""
    lines = _ai_lines(reply)
    if btype == "导航":
        got = _ai_take(_ai_parts(lines, 16), limit)
        return {"nav": got} if got else None
    if btype == "列表":
        got = _ai_take(_ai_parts(lines, 40), limit)
        return {"items": got} if got else None
    if btype == "文字":
        txt = _ai_join(lines).strip()
        return {"text": txt} if txt else None
    txt = (lines[0] if lines else "")[:60].strip()
    return {"news": txt} if txt else None


def _box_ai_gen(system, user, cap):
    import torch
    from transformers import StoppingCriteriaList
    prompt = _TOK.apply_chat_template(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        add_generation_prompt=True, tokenize=False)
    ids = tok_ids(prompt)
    stop = _Stop(_TOK, html=False)
    CANCEL["on"] = False
    with torch.no_grad():
        out = _MODEL.generate(**ids, max_new_tokens=cap, do_sample=False,
                              stopping_criteria=StoppingCriteriaList([stop]))
    return _TOK.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)


def _ai_echo_drop(items, instruction):
    """模型把用户要求原样当答案交回来（学校网站导航栏 → 学校网站导航栏）：这种条目直接扔"""
    ins = re.sub(r"\s+", "", instruction or "")
    return [x for x in items if not (len(x) >= 4 and re.sub(r"\s+", "", x) in ins)]


def _box_ai_retry_user(btype, instruction, limit):
    """第一轮没给够时的第二套说法：把要求当主题，而不是当命令"""
    label = "栏目名称" if btype == "导航" else "条目"
    return ("主题：%s\n请列出 %d 个与这个主题相关的%s，每行一个，只写%s，"
            "不要编号、不要序号、不要任何解释。" % (instruction, limit, label, label))


def do_box_ai(box, instruction, topic=""):
    """给单个盒模型出内容：模型只写内容，骨架、坐标和样式都不交给它"""
    btype = str(box.get("type") or "")
    system, user, limit = _box_ai_ask(btype, box, instruction, topic)
    key = {"导航": "nav", "列表": "items"}.get(btype, "")
    t0 = time.time()
    reply = _box_ai_gen(system, user, BOX_AI_CAP[btype])
    ai = parse_box_ai(btype, reply, limit)
    rounds = 1
    if key and ai:
        kept = _ai_echo_drop(ai[key], instruction)
        ai = {key: kept} if kept else None
    if key and (not ai or len(ai[key]) < 2):
        again = _box_ai_gen(system, _box_ai_retry_user(btype, instruction, limit), BOX_AI_CAP[btype])
        ai2 = parse_box_ai(btype, again, limit)
        if ai2:
            kept2 = _ai_echo_drop(ai2[key], instruction)
            ai2 = {key: kept2} if kept2 else None
        if ai2 and (not ai or len(ai2[key]) > len(ai[key])):
            ai, reply, rounds = ai2, again, 2
    body = {"raw": reply[:400], "latency_s": round(time.time() - t0, 1), "model": AI["model"],
            "rounds": rounds}
    if not ai:
        body.update({"ok": False, "reason": "模型没给出可用内容，把指令写具体一点（带上数量）再试"})
        return body
    body.update({"ok": True, "ai": ai, "type": btype})
    return body


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send_html(self, html):
        raw = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_json(self, obj, code=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)
        try:
            self.wfile.flush()
        except Exception:
            pass

    CTYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
              ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
              ".css": "text/css; charset=utf-8", ".json": "application/json",
              ".md": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8",
              ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp",
              ".svg": "image/svg+xml", ".ico": "image/x-icon"}

    def _serve_static(self, path):
        if path == "/":
            path = "/README.txt"
        rel = path.lstrip("/")
        fp = ""
        base = LAST_WEB.get("dir") or ""
        if base and rel.lower() in (LAST_WEB.get("names") or set()):
            # 预览页里的相对资源（图片、外链 css/js）从监听目录取，名字必须在浮窗报过的清单里
            cand = os.path.normpath(os.path.join(base, rel))
            if os.path.normcase(cand).startswith(os.path.normcase(base) + os.sep) and os.path.isfile(cand):
                fp = cand
        if not fp:
            fp = os.path.normpath(os.path.join(ROOT, rel))
            if not fp.startswith(ROOT) or not os.path.isfile(fp):
                self.send_error(404)
                return
        ext = os.path.splitext(fp)[1].lower()
        ctype = self.CTYPES.get(ext, "application/octet-stream")
        with open(fp, "rb") as f:
            raw = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        route = self.path.split("?")[0]
        if route == "/api/health":
            self._send_json({"ok": True, "ai": AI, "preview": bool(LAST_WEB["code"]),
                             "stream": True,
                             "refs": (retrieval.stats() if retrieval else {"error": "retrieval 没装"})})
            return
        if route == "/preview":
            self._send_html(preview_page())
            return
        if route.startswith("/preview-assets/"):
            key = unquote(route[len("/preview-assets/"):])
            item = PREVIEW_ASSETS.get(key)
            if not item:
                self.send_error(404)
                return
            raw = item["bytes"]
            self.send_response(200)
            self.send_header("Content-Type", item["mime"])
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return
        self._serve_static(route)

    def _stream_generate(self, mode, text, files=None, names=None, base=None, mockup=None,
                         boxspec=None, stack=None, assets=None):
        """SSE: 每来一片模型原文推一条 data: {"t": ...}, 收尾推 data: {"done": {...}}。
        不发 Content-Length(HTTP/1.0 读到连接关闭为止), 客户端断开就顺手取消生成。"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        alive = {"ok": True}

        def push(obj):
            self.wfile.write(b"data: " + json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n\n")
            self.wfile.flush()

        def emit(piece):
            if not alive["ok"]:
                return False
            try:
                push({"t": piece})
                return True
            except Exception:
                alive["ok"] = False
                return False

        try:
            body = do_generate_stream(mode, text, emit, files, names=names, base=base, mockup=mockup,
                                      boxspec=boxspec, stack=stack, assets=assets)
        except Exception:
            body = {"ok": False, "reason": traceback.format_exc(limit=3)[:400]}
        if alive["ok"]:
            try:
                push({"done": body})
            except Exception:
                pass

    def do_POST(self):
        route = self.path.split("?")[0]
        if route == "/api/cancel":
            CANCEL["on"] = True
            self._send_json({"ok": True, "cancelled": True})
            return
        if route == "/api/shutdown":
            if _gen_lock.locked():
                self._send_json({"ok": False, "reason": "正在生成，等这条完了再切设备"})
                return
            self._send_json({"ok": True, "bye": True})
            threading.Thread(target=self_exit, daemon=True).start()
            return
        if route == "/api/preview_files":
            try:
                n = int(self.headers.get("Content-Length", 0))
                self._send_json(take_preview_files(json.loads(self.rfile.read(n).decode("utf-8"))))
            except Exception:
                self._send_json({"ok": False, "reason": "请求格式错误"}, 400)
            return
        if route == "/api/preview_assets":
            try:
                n = int(self.headers.get("Content-Length", 0))
                self._send_json(take_preview_assets(json.loads(self.rfile.read(n).decode("utf-8"))))
            except Exception:
                self._send_json({"ok": False, "reason": "请求格式错误"}, 400)
            return
        if route == "/api/reload":
            self._send_json(reload_model())
            return
        if route == "/api/box_ai":
            try:
                n = int(self.headers.get("Content-Length", 0))
                req = json.loads(self.rfile.read(n).decode("utf-8"))
            except Exception:
                self._send_json({"ok": False, "reason": "请求格式错误"}, 400)
                return
            box = req.get("box")
            instruction = str(req.get("instruction") or "").strip()[:300]
            topic = str(req.get("topic") or "").strip()[:300]
            btype = str(box.get("type") or "") if isinstance(box, dict) else ""
            if not isinstance(box, dict):
                self._send_json({"ok": False, "reason": "没带盒模型"})
                return
            if btype not in BOX_AI_TYPES:
                self._send_json({"ok": False, "reason": "「%s」不用 AI 生成内容（只有文字/列表/导航/滚动文字）"
                                 % (btype or "没写类型")})
                return
            if not instruction:
                self._send_json({"ok": False, "reason": "先写一句指令"})
                return
            if AI["state"] != "ready":
                self._send_json({"ok": False, "reason": "AI 还没就绪", "state": AI["state"]}, 503)
                return
            if not _gen_lock.acquire(blocking=False):
                self._send_json({"ok": False, "reason": "上一条还在生成中，请稍候"}, 503)
                return
            try:
                self._send_json(do_box_ai(box, instruction, topic))
            except Exception:
                self._send_json({"ok": False, "reason": traceback.format_exc(limit=3)[:400]}, 500)
            finally:
                _gen_lock.release()
            return
        if route in ("/api/check", "/api/rewrite"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                req = json.loads(self.rfile.read(n).decode("utf-8"))
            except Exception:
                self._send_json({"ok": False, "reason": "请求格式错误"}, 400)
                return
            mode = req.get("mode")
            text = (req.get("text") or "").strip()
            code = str(req.get("code") or "")
            if mode not in PROMPTS or mode == "qa" or not code.strip():
                self._send_json({"ok": False, "reason": "mode 或 code 缺失"}, 400)
                return
            files = clean_files(req.get("files"))
            names = clean_names(req.get("names"))
            if route == "/api/check" and mode == "c" and req.get("repair_only") is True:
                if not _gen_lock.acquire(blocking=False):
                    self._send_json({"ok": False, "reason": "后端正在处理其他任务"},503)
                    return
                try:
                    fixed, summary, diagnostics = assist.repair_c(code, compile_check)
                    self._send_json({"ok":True,"code":fixed,"summary":summary,"diagnostics":diagnostics})
                except Exception as exc:
                    self._send_json({"ok":False,"reason":str(exc)[:200]})
                finally:
                    _gen_lock.release()
                return
            if route == "/api/check":
                REFS["on"] = REF_BASE and req.get("refs", True) is not False
                refs = collect_refs(mode, text)
                try:
                    misses, comp, run, plan, form = check_only(mode, text, code, files, names, refs)
                except Exception:
                    self._send_json({"ok": False, "reason": traceback.format_exc(limit=3)[:400]}, 500)
                    return
                self._send_json({"ok": True, "misses": misses, "adds": miss_adds(misses),
                                 "compile": comp, "run": run, "plan": plan, "form": form})
                return
            target = str(req.get("target") or "")
            if not target.strip():
                self._send_json({"ok": False, "reason": "没选中要重写的代码"}, 400)
                return
            offset = req.get("offset")
            if offset is not None and (type(offset) is not int or offset < 0 or not code.startswith(target, offset)):
                self._send_json({"ok": False, "reason": "选区已经变化"})
                return
            cnt = code.count(target)
            if offset is None and cnt != 1:
                self._send_json({"ok": False, "reason": "选中的片段在代码里出现 %d 次，没法唯一定位；选长一点或重新复制" % cnt})
                return
            if AI["state"] != "ready":
                self._send_json({"ok": False, "reason": "AI 还没就绪", "state": AI["state"]}, 503)
                return
            if not _gen_lock.acquire(blocking=False):
                self._send_json({"ok": False, "reason": "上一条还在生成中，请稍候"}, 503)
                return
            REFS["on"] = REF_BASE and req.get("refs", True) is not False
            refs = collect_refs(mode, text)
            try:
                self._send_json(do_rewrite(mode, text, code, target, str(req.get("instruction") or ""),
                                           files, names, refs, offset=offset))
            except Exception:
                self._send_json({"ok": False, "reason": traceback.format_exc(limit=3)[:400]}, 500)
            finally:
                _gen_lock.release()
            return
        if route not in ("/api/generate", "/api/generate_stream"):
            self.send_error(404)
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            self._send_json({"ok": False, "reason": "请求格式错误"}, 400)
            return
        mode = req.get("mode")
        text = (req.get("text") or "").strip()
        if mode not in set(PROMPTS) | {"site", "vuedemo"} or not text:
            self._send_json({"ok": False, "reason": "mode 或 text 缺失"}, 400)
            return
        # 填空/改错卷面的骨架：浮窗把注释块下面的正文一起送上来，常规题不会并进去
        text = with_src(text, req.get("src"))
        boxes = mode == "web" and req.get("style") == "boxes"
        if boxes and (assembler is None or not isinstance(req.get("boxspec"),dict) or not req["boxspec"].get("boxes")):
            self._send_json({"ok":False,"reason":"缺少盒模型布局"},400)
            return
        if not boxes and mode not in ("site", "vuedemo") and AI["state"] != "ready":
            self._send_json({"ok": False, "reason": "AI 还没就绪",
                             "state": AI["state"]}, 503)
            return
        if not _gen_lock.acquire(blocking=False):
            self._send_json({"ok": False, "reason": "上一条还在生成中，请稍候"}, 503)
            return
        files = clean_files(req.get("files"))
        if files:
            LAST_WEB["files"] = files
        names = clean_names(req.get("names"))
        base = str(req.get("dir") or "")
        mockup = str(req.get("mockup") or "")
        if mockup and not os.path.isfile(mockup):
            mockup = ""
        boxspec = req.get("boxspec")
        if isinstance(boxspec, str):
            if not (os.path.isdir(boxspec) or os.path.isfile(boxspec)):
                boxspec = None
        elif not isinstance(boxspec, dict):
            boxspec = None
        stack = str(req.get("stack") or "")
        if stack not in ("html", "vue"):
            stack = None
        if base and os.path.isdir(base):
            # 预览页里的相对资源按这份白名单从监听目录取；只认浮窗报过的文件名，不开任意文件读
            LAST_WEB["dir"] = os.path.abspath(base)
            LAST_WEB["names"] = names or set()
        assets = clean_assets(req.get("assets"))
        # 请求体 refs:false 单条停用（做对照用）；环境变量 PCG_REFS=0 是总闸，请求翻不开它
        REFS["on"] = REF_BASE and req.get("refs", True) is not False
        try:
            if route == "/api/generate":
                self._send_json(do_generate(mode, text, files, names=names, base=base, mockup=mockup,
                                            boxspec=boxspec, stack=stack, assets=assets))
            else:
                self._stream_generate(mode, text, files, names, base=base, mockup=mockup,
                                      boxspec=boxspec, stack=stack, assets=assets)
        except Exception:
            self._send_json({"ok": False, "reason": traceback.format_exc(limit=3)[:400]}, 500)
        finally:
            _gen_lock.release()


def self_exit():
    """切 CPU/GPU 时后端得换个 Python 重新起；自己退出让浮窗按新配置拉起。
    留 0.4 秒是为了让 HTTP 响应先发出去（os._exit 不走正常收尾）。"""
    time.sleep(0.4)
    os._exit(0)


class Server(ThreadingHTTPServer):
    # Windows 上 HTTPServer 默认的 SO_REUSEADDR 允许第二个进程绑同一个 LISTEN 端口，
    # 结果两个后端同时在跑、新连接被随机分给新旧进程(表现为"结果时对时错"，实测踩过)。
    # 关掉它，重复启动就当场报端口占用退出。
    allow_reuse_address = False
    daemon_threads = True


if __name__ == "__main__":
    threading.Thread(target=load_model, daemon=True).start()
    try:
        srv = Server(("127.0.0.1", PORT), Handler)
    except OSError as e:
        print("[server] port %d unavailable: %s" % (PORT, e))
        print("[server] maybe already running. 浮窗可直接用；无需再开第二个后端。")
        sys.exit(0)
    print("[server] listening on http://127.0.0.1:%d/  (Ctrl+C to stop)" % PORT)
    srv.serve_forever()
