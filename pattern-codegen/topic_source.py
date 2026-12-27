"""题面文件解析与 C 卷面传递规则，浮窗和后端共用。"""
import os
import re

from feature_registry import HTML_EXTS, lang_by_ext
from file_store import detect_enc, read_source


FORM_BLANK = re.compile(r"_{4,}|\(\s{4,}\)")
FORM_MARK = re.compile(r"题型\s*[:：]\s*(常规|填空|改错)")
FORM_FILL = re.compile(r"填空|补全|空缺")
FORM_FIX = re.compile(r"改错|找出.{0,10}错误|错误.{0,6}并改正|有不正确|错误的地方")
# 说明注释块的头一行，check_form 按它判"有没有交代为什么这么写"
FORM_NOTE = {"fill": "// ==== 填空说明 ====", "fix": "// ==== 改错说明 ===="}
SRC_HEAD = "题目给出的代码（除要求之处外逐行保持原样）："

def needs_source(text):
    if not text or SRC_HEAD in text:
        return False
    mark = FORM_MARK.search(text)
    if mark:
        return mark.group(1) != "常规"
    return bool(FORM_BLANK.search(text) or FORM_FILL.search(text) or FORM_FIX.search(text))


def with_src(text, src):
    """仅填空或改错题传入卷面，显式常规题始终跳过。"""
    text = text or ""
    src = (src or "").strip()[:20000]
    if not src or not needs_source(text):
        return text
    return text.rstrip() + "\n\n" + SRC_HEAD + "\n" + src


def _collect_block(lines, i, first, closer, star=False):
    """first 是开注释那行、注释符后面的内容; 从 lines[i] 起续行, 直到某行含 closer 为止。
    返回 (注释正文各行以 \\n 拼接, 续行消耗的行数); 没闭合就一直吃到文件尾"""
    j = first.find(closer)
    if j >= 0:
        return first[:j], 0
    parts = [first]
    used = 0
    for raw in lines[i:]:
        used += 1
        s = raw.strip()
        j = s.find(closer)
        if j >= 0:
            s = s[:j]
        if star:
            s = re.sub(r"^\*\s?", "", s)
        parts.append(s)
        if j >= 0:
            break
    return "\n".join(parts), used


def parse_topic(text, ext):
    """从文件开头找第一处注释当题面, 注释语法决定类型:
    <!-- --> → html;  // 或 /* */ → 按扩展名(.html/.htm 为 html, 其余为 c)。
    空行、# 预处理行、<!DOCTYPE>/<?xml 行会被跳过; 题面可跨多行。
    // 写法: 续行以 // 开头; 网页文件里 // 不是真注释, 首行有 // 后面不带 // 的文字行也算题面,
    直到遇到标签(<)为止(兼容 "//1. xxx / 2. xxx //" 这种首尾包一层 // 的写法);
    C 文件里不带 // 的续行只认 "2. xxx" 这种编号行(不可能是代码), 其余视为代码开始。
    返回 (题面, 说明, 类型, 注释块结束行号, 注释块原文); 题面为空时说明里写原因, 结束行号为 0"""
    lang = lang_by_ext(ext)
    lines = text.splitlines()
    i, n = 0, len(lines)
    while i < n:
        s = lines[i].strip()
        i += 1
        if not s or s.startswith("#") or re.match(r"<\?xml|<!doctype", s, re.I):
            continue
        start = i - 1
        if s.startswith("<!--"):
            body, used = _collect_block(lines, i, s[4:], "-->")
            kind, head_end = "html", i + used
        elif s.startswith("/*"):
            body, used = _collect_block(lines, i, s[2:], "*/", star=True)
            kind, head_end = lang, i + used
        else:
            m = re.match(r"//+\s?(.*)", s)
            if not m:
                return "", "文件开头不是题面注释（当前是: " + s[:30] + "）", lang, 0, ""
            parts = [m.group(1)]
            while i < n:
                t = lines[i].strip()
                m2 = re.match(r"//+\s?(.*)", t)
                if m2:
                    parts.append(m2.group(1))
                elif t and t[0] not in "<#" and not t.startswith("/*") and (
                        lang == "html" or re.match(r"\d{1,2}\s*[.、．)）:：](?!\d)", t)):
                    parts.append(re.sub(r"\s*//+\s*$", "", t))
                else:
                    break
                i += 1
            body, kind, head_end = re.sub(r"\s*//+\s*$", "", "\n".join(parts)), lang, i
        raw = "\n".join(lines[start:head_end])
        topic = re.sub(r"^\s*题目[:：]\s*", "", body.strip()).strip()
        if not topic:
            return "", "注释是空的，把题面写在注释里", kind, 0, raw
        return topic, "", kind, head_end, raw
    return "", "文件是空的", lang, 0, ""


def extract_topic(path):
    ext = os.path.splitext(path)[1].lower()
    if not os.path.isfile(path):
        return "", "未绑定 .c/.cpp/.html/.css/.js 文件", lang_by_ext(ext), 0, ""
    return parse_topic(read_source(path), ext)


def watched_body(path):
    """注释块下面的正文：填空/改错卷面的原始代码就搁在这儿，后端要拿它对齐骨架。
    常规题后端自己会忽略这段，所以 .c 一律送也无害。"""
    if not path or not os.path.isfile(path):
        return ""
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".c", ".cpp", ".cc", ".h"):
        return ""
    body_text = read_source(path)
    topic, note, lang, head_end, raw_head = parse_topic(body_text, ext)
    if not head_end:
        return ""
    return "\n".join(body_text.splitlines()[head_end:]).strip()


def _sibling_topic_comment(path):
    """找一个同目录 HTML 文件，读取它开头第一段题面注释（只用于补回被丢掉的题面）。"""
    base = os.path.dirname(os.path.abspath(path))
    own = os.path.basename(path).lower()
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return "", ""
    # 优先 model/index，其次其它 HTML，避免碰巧拿到别的课本题面
    names.sort(key=lambda n: (0 if n.lower() == "model.html" else 1 if n.lower() == "index.html" else 2, n.lower()))
    for name in names:
        if name.lower() == own or not name.lower().endswith(HTML_EXTS):
            continue
        fp = os.path.join(base, name)
        try:
            if not os.path.isfile(fp) or os.path.getsize(fp) > 2 * 1024 * 1024:
                continue
            raw = open(fp, "rb").read()
        except OSError:
            continue
        topic, note, lang, head_end, block = parse_topic(
            raw.decode(detect_enc(raw), errors="replace"), os.path.splitext(name)[1].lower())
        if topic and not note and block.lstrip().startswith("<!--"):
            return block.strip(), name
    return "", ""
