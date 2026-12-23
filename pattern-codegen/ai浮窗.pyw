# -*- coding: utf-8 -*-
"""AI 浮窗: 监听 .c/.html 文件开头的题面注释, 自动生成参考代码, 半透明只读浮窗显示, Alt+Q 全局显隐;
注释下面已有完整代码时, 改注释保存就直接回写文件(旧文件备份到 ai浮窗_backup\\)"""
import os
import sys
import io
import re
import json
import time
import queue
import ctypes
import threading
import subprocess
import shutil
import filecmp
import difflib
import base64
import webbrowser
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import font as tkfont

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace") if hasattr(sys.stdout, "buffer") else sys.stdout

try:
    import assembler          # 只用来提示「这道题拼装器不接管」，导入失败就照旧
except Exception:
    assembler = None

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(TOOL_DIR, "ai浮窗_config.json")
SERVER = "http://127.0.0.1:9431"
LAST_MODEL = ""          # 后端这次用的是哪条路（模型 / 拼装器 / 效果图版式）
LAST_FORM = ""           # 后端判成的题型：plain / fill / fix
LAST_RUN = {}            # 后端这次的运行验收结果

DEFAULT_CFG = {
    "watch_file": "",
    "alpha": 1.0,
    "hotkey_hint": "Alt+Q",
    "style": "css",
    "auto_replace": True,
    "pos": [120, 120],
    "size": [560, 600],
    "refs_on": True
}

HOTKEYS = [
    ("Alt+Q", 0x1, 0x51),          # MOD_ALT, VK_Q
    ("Ctrl+Alt+G", 0x3, 0x47),     # MOD_CONTROL|MOD_ALT, VK_G
    ("Ctrl+Alt+Q", 0x3, 0x51),
]


def log_err(msg):
    try:
        with open(os.path.join(TOOL_DIR, "ai浮窗_log.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg + "\n")
    except Exception:
        pass


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            cfg.update(json.load(f))
    except Exception as e:
        log_err("load_cfg 失败，用默认值: " + repr(e)[:200])
    return cfg


def save_cfg(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log_err("save_cfg 失败: " + repr(e)[:200])


def read_source(path):
    """VS2019 常见 GBK / UTF-8 双兼容读取"""
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("gbk", errors="replace")


HTML_EXTS = (".html", ".htm")
JS_EXTS = (".js", ".mjs")
STYLE_NAME = {"css": "HTML+CSS", "plain": "纯 HTML", "split": "外链分文件", "vue": "Vue 2",
              "vue3": "Vue 3", "vuedemo": "Vue 演示模板", "site": "企业模板·多行业"}
LABEL_STYLE = {v: k for k, v in STYLE_NAME.items()}
MODE_BY_STYLE = {"css": "web", "plain": "web_plain", "split": "web_split", "vue": "web",
                 "vue3": "web", "vuedemo": "vuedemo", "site": "site"}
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


def ensure_vue_runtime(html_path, runtime="vue-2.7.16.min.js"):
    """随 Vue 页面一起放置本地运行库，不覆盖用户已有的不同文件。
    runtime 可以是 vue-2.7.16.min.js 或 vue3.js。"""
    source_dir = os.path.join(TOOL_DIR, "assets")
    target_dir = os.path.join(os.path.dirname(os.path.abspath(html_path)), "assets")
    source = os.path.join(source_dir, runtime)
    target = os.path.join(target_dir, runtime)
    if not os.path.isfile(source):
        raise OSError("软件目录里缺少 Vue 离线运行库：" + runtime)
    os.makedirs(target_dir, exist_ok=True)
    if os.path.exists(target):
        if not filecmp.cmp(source, target, shallow=False):
            raise OSError("目标目录已有不同版本的 Vue 文件，未覆盖")
    else:
        shutil.copy2(source, target)
    if runtime.startswith("vue-2"):
        license_source = os.path.join(source_dir, "VUE-LICENSE.txt")
        license_target = os.path.join(target_dir, "VUE-LICENSE.txt")
        if os.path.isfile(license_source) and not os.path.exists(license_target):
            shutil.copy2(license_source, license_target)


def runtime_for_code(code):
    """生成结果引用了哪个本地 Vue 运行库；写回前据此把运行库放到同目录 assets。"""
    if re.search(r"vue3(?:\.min)?\.js|assets/vue3", code or "", re.I):
        return "vue3.js"
    if re.search(r"vue-2\.7\.16\.min\.js", code or "", re.I):
        return "vue-2.7.16.min.js"
    return ""


def sibling_files(path, limit=6, cap=200000):
    """把监听文件同目录的 .css/.js/.html 内容读出来随请求交给后端：
    跨文件验收和引用式预览都要用，但后端自己不读盘（本机回环服务不能变成任意文件读）。"""
    out = {}
    d = os.path.dirname(path)
    if not path or not d or not os.path.isdir(d):
        return out
    try:
        names = sorted(os.listdir(d))
    except Exception:
        return out
    for n in names:
        if len(out) >= limit:
            break
        if not n.lower().endswith((".css", ".js", ".mjs", ".html", ".htm")):
            continue
        fp = os.path.join(d, n)
        try:
            if not os.path.isfile(fp) or os.path.getsize(fp) > cap:
                continue
            raw = open(fp, "rb").read()
        except Exception:
            continue
        out[n] = raw.decode(detect_enc(raw), errors="replace")
    return out


IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico")


def sibling_names(path, limit=200, depth=2):
    """把监听文件同目录（含一层子目录）的文件名报给后端：图片要不要保留、引用在不在都靠这份清单。
    只报名字不读内容，后端也就不会去读盘。"""
    out = []
    d = os.path.dirname(path)
    if not path or not d or not os.path.isdir(d):
        return out
    base = os.path.abspath(d)
    for root, dirs, files in os.walk(base):
        rel = os.path.relpath(root, base)
        level = 0 if rel == "." else rel.count(os.sep) + 1
        if level >= depth:
            dirs[:] = []
        for n in sorted(files):
            if not n.lower().endswith((".css", ".js", ".mjs", ".html", ".htm") + IMG_EXT):
                continue
            out.append((n if rel == "." else os.path.join(rel, n)).replace("\\", "/"))
            if len(out) >= limit:
                return out
    return out


def image_size_from_bytes(raw):
    """不需要 Pillow：从常见图片文件头里读宽高，读不出返回 (0, 0)。只用于素材清单展示/模板选图。"""
    try:
        if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) >= 24:
            return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
        if raw[:6] in (b"GIF87a", b"GIF89a") and len(raw) >= 10:
            return int.from_bytes(raw[6:8], "little"), int.from_bytes(raw[8:10], "little")
        if raw[:2] == b"BM" and len(raw) >= 26:
            return (abs(int.from_bytes(raw[18:22], "little", signed=True)),
                    abs(int.from_bytes(raw[22:26], "little", signed=True)))
        if raw[:4] == b"\x00\x00\x01\x00" and len(raw) >= 8:
            w = raw[6] or 256
            h = raw[7] or 256
            return w, h
        if raw[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(raw):
                if raw[i] != 0xFF:
                    i += 1
                    continue
                marker = raw[i + 1]
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                if marker == 0xDA:
                    break
                seg = int.from_bytes(raw[i + 2:i + 4], "big")
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h = int.from_bytes(raw[i + 5:i + 7], "big")
                    w = int.from_bytes(raw[i + 7:i + 9], "big")
                    return w, h
                if seg < 2:
                    break
                i += 2 + seg
        if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and len(raw) >= 30:
            kind = raw[12:16]
            if kind == b"VP8X":
                return (1 + int.from_bytes(raw[24:27], "little"),
                        1 + int.from_bytes(raw[27:30], "little"))
            if kind == b"VP8 ":
                k = raw.find(b"\x9d\x01\x2a", 20)
                if k >= 0 and k + 10 <= len(raw):
                    return (int.from_bytes(raw[k + 6:k + 8], "little") & 0x3FFF,
                            int.from_bytes(raw[k + 8:k + 10], "little") & 0x3FFF)
            if kind == b"VP8L" and len(raw) >= 25:
                b0, b1, b2, b3 = raw[21], raw[22], raw[23], raw[24]
                return (1 + (((b1 & 0x3F) << 8) | b0),
                        1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6)))
        head = raw[:4096].decode("utf-8", "ignore")
        if "<svg" in head.lower():
            m = re.search(r"<svg[^>]*\bwidth\s*=\s*[\"']?([\d.]+)", head, re.I)
            n = re.search(r"<svg[^>]*\bheight\s*=\s*[\"']?([\d.]+)", head, re.I)
            if m and n:
                return int(float(m.group(1))), int(float(n.group(1)))
            vb = re.search(r"\bviewBox\s*=\s*[\"']\s*[\d.-]+\s+[\d.-]+\s+([\d.]+)\s+([\d.]+)", head, re.I)
            if vb:
                return int(float(vb.group(1))), int(float(vb.group(2)))
    except Exception:
        pass
    return 0, 0


def scan_assets(path, limit=120, max_bytes=16 * 1024 * 1024):
    """扫描监听网页所在目录里的图片（最多两层子目录），返回相对路径清单：
    [{"path":"images/banner.jpg","w":1920,"h":760,"bytes":348454}]。
    只列清单、不把内容发给后端；后端看不到磁盘，因此它只能从清单里选图。"""
    if not path:
        return []
    base = os.path.dirname(os.path.abspath(path))
    if not base or not os.path.isdir(base):
        return []
    skip_dirs = {"node_modules", ".git", "__pycache__", "ai浮窗_backup", ".vscode", ".idea"}
    rows = []
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, base)
        depth = 0 if rel_dir == "." else len(rel_dir.replace("\\", "/").split("/"))
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and d not in skip_dirs and depth < 2)
        for name in sorted(filenames):
            if not name.lower().endswith(IMAGE_EXTS):
                continue
            fp = os.path.join(dirpath, name)
            try:
                if not os.path.isfile(fp):
                    continue
                size = os.path.getsize(fp)
                if size <= 0 or size > max_bytes:
                    continue
                with open(fp, "rb") as f:
                    head = f.read(65536)
                w, h = image_size_from_bytes(head)
            except OSError:
                continue
            rel = os.path.relpath(fp, base).replace("\\", "/")
            rows.append({"path": rel, "w": w, "h": h, "bytes": size})
            if len(rows) >= limit:
                break
        if len(rows) >= limit:
            break

    def rank(a):
        low = a["path"].lower()
        if "logo" in low:
            return (0, low)
        if any(k in low for k in ("banner", "hero", "slide", "carousel")):
            return (1, low)
        if (a["w"] or 0) >= 800:
            return (2, low)
        return (3, low)
    rows.sort(key=rank)
    return rows[:limit]


def asset_signature(path):
    """轻量记录站点图片（路径/大小/修改时间），用于发现新增或替换的 LOGO/Banner/配图。"""
    if not path:
        return ()
    base = os.path.dirname(os.path.abspath(path))
    if not base or not os.path.isdir(base):
        return ()
    skip_dirs = {"node_modules", ".git", "__pycache__", "ai浮窗_backup", ".vscode", ".idea"}
    rows = []
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, base)
        depth = 0 if rel_dir == "." else len(rel_dir.replace("\\", "/").split("/"))
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and d not in skip_dirs and depth < 2)
        for name in sorted(filenames):
            if not name.lower().endswith(IMAGE_EXTS):
                continue
            fp = os.path.join(dirpath, name)
            try:
                st = os.stat(fp)
                rel = os.path.relpath(fp, base).replace("\\", "/")
                rows.append((rel, st.st_size, st.st_mtime_ns))
            except OSError:
                continue
    rows.sort()
    return tuple(rows)


def preview_asset_payload(path, assets, max_total=30 * 1024 * 1024):
    """预览前把本地图片编码成 base64 传给后端内存；只传图片，后端不读磁盘。"""
    base = os.path.dirname(os.path.abspath(path))
    out, total = [], 0
    for a in assets or []:
        fp = os.path.join(base, a["path"].replace("/", os.sep))
        try:
            with open(fp, "rb") as f:
                blob = f.read()
        except OSError:
            continue
        if total + len(blob) > max_total:
            continue
        total += len(blob)
        out.append({"path": a["path"], "data": base64.b64encode(blob).decode("ascii")})
    return out


def upload_preview_assets(path):
    """把监听目录的图片推给后端，供 /preview 页面显示；返回 (张数, 字节数)。"""
    assets = scan_assets(path)
    if not assets:
        return 0, 0
    payload = {"assets": preview_asset_payload(path, assets)}
    req = urllib.request.Request(
        SERVER + "/api/preview_assets",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read().decode("utf-8"))
    return int(d.get("count") or 0), int(d.get("bytes") or 0)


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


SRC_NAME = {"kb": "知识库", "bank": "题库"}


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


def format_refs(refs):
    """引用面板的正文：按来源分组，列出分数、标题和实际注入进提示词的内容"""
    groups = {}
    for h in refs or []:
        groups.setdefault(str(h.get("source") or "其他"), []).append(h)
    out = []
    for src, hs in groups.items():
        out.append("── %s（%d 条）──" % (SRC_NAME.get(src, src), len(hs)))
        for h in hs:
            one = "[%.3f] %s%s" % (h.get("score", 0), h.get("id", ""),
                                   (" · " + h["title"]) if h.get("title") else "")
            if h.get("topic"):
                one += "\n题面：" + str(h["topic"])
            if h.get("text"):
                one += "\n" + str(h["text"])
            if h.get("ref"):
                one += "\n参考写法：\n" + str(h["ref"])
            for p in h.get("points") or []:
                one += "\n容易错：" + str(p)
            out.append(one)
    return "\n".join(out) if out else "本轮没有引用（数据目录为空，或分数没到阈值）"


def is_question(topic):
    """题面注释以 ？/? 开头 = 提问而不是出题: 走 qa 模式, 答案按纯文本显示、不回写文件"""
    return bool(topic) and topic.lstrip()[:1] in ("？", "?")


def parse_qa_command(text, default="综合"):
    """问答指令格式为「？问题」，可选「C语言：」或「网页：」指定知识领域。"""
    question = (text or "").strip()
    if question[:1] in ("？", "?"):
        question = question[1:].lstrip()
    match = re.match(r"^(C语言|C|网页|HTML|CSS|JavaScript)\s*[：:]\s*", question, re.I)
    if match:
        value = match.group(1).lower()
        default = "C语言" if value in ("c语言", "c") else "网页"
        question = question[match.end():].lstrip()
    return default, question


BACKUP_DIR = os.path.join(TOOL_DIR, "ai浮窗_backup")
INDEX_PATH = os.path.join(BACKUP_DIR, "index.json")


def _load_index():
    """备份索引 [{name, path, tag, time}]；备份文件已经不存在的条目顺手剔掉"""
    try:
        with open(INDEX_PATH, encoding="utf-8") as f:
            rows = json.load(f)
    except Exception:
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("name") and r.get("path")
            and os.path.isfile(os.path.join(BACKUP_DIR, str(r["name"])))]


def _save_index(rows):
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        with open(INDEX_PATH, "w", encoding="utf-8") as f:
            json.dump(rows[-200:], f, ensure_ascii=False, indent=1)
    except Exception as e:
        log_err("备份索引写失败: " + repr(e)[:200])


def detect_enc(raw):
    """和 read_source 同一判定顺序, 返回可直接用于 encode 的编码名(保留 BOM)"""
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "gbk"


def html_comment_head(head, nl):
    """网页文件里的 // 或 /* */ 题面不是真注释，会整段显示在页面上；回写时统一改成 <!-- -->。
    已经是 <!-- 的不动，认不出题面注释的也不动。"""
    lines = head.splitlines()
    start = None
    for i, l in enumerate(lines):
        s = l.strip()
        if not s or s.startswith("#") or re.match(r"<\?xml|<!doctype", s, re.I):
            continue
        start = i
        break
    if start is None:
        return head
    first = lines[start].strip()
    if first.startswith("<!--") or not (first.startswith("//") or first.startswith("/*")):
        return head
    body = []
    for l in lines[start:]:
        t = l.strip()
        t = re.sub(r"^//+\s?", "", t)
        t = re.sub(r"^/\*+\s?", "", t)
        t = re.sub(r"\s*\*+/$", "", t)
        body.append(t)
    while body and not body[-1]:
        body.pop()
    if not body:
        return head
    pre = "".join(x + nl for x in lines[:start])
    return pre + "<!--" + nl + nl.join(body) + nl + "-->" + nl


def write_back(path, head_end, lang, code, force=False):
    """注释块后面已有完整代码时, 用新代码替换注释块之后的全部内容, 替换前备份旧文件。
    保留注释块及其前面(空行/#include/DOCTYPE)原样; 代码开头与头部重复的行(DOCTYPE、#include)去掉;
    行尾、编码跟原文件。force=True 时即使注释下没有完整旧代码也写入（自动替换用，仍先备份）。
    返回一句说明"""
    with open(path, "rb") as f:
        raw = f.read()
    enc = detect_enc(raw)
    text = raw.decode(enc)
    lines = text.splitlines(keepends=True)
    tail_lines = lines[head_end:]
    tail = "".join(tail_lines)
    first = next((l.strip() for l in tail_lines if l.strip()), "")
    if lang == "html":
        complete = first.startswith("<") and re.search(r"</\s*html\s*>", tail, re.I)
    elif lang in ("css", "js"):
        # 样式/脚本文件：有一对以上完整的花括号就算已经有内容了
        complete = tail.count("{") >= 1 and tail.count("{") == tail.count("}")
    else:
        complete = re.search(r"\bmain\s*\(", tail)
    if not complete and not force:
        return "注释下还没有完整代码，没回写"
    head_set = {l.strip() for l in lines[:head_end]}
    code_lines = code.splitlines()
    while code_lines and code_lines[0].strip() in head_set:
        code_lines.pop(0)
    nl = "\r\n" if "\r\n" in text else "\n"
    head_text = "".join(lines[:head_end])
    if lang == "html":
        head_text = html_comment_head(head_text, nl)
    new_text = head_text + nl.join(code_lines) + nl
    if new_text.rstrip("\r\n") == text.rstrip("\r\n"):
        return "和文件里的代码一样，没改"
    try:
        data = new_text.encode(enc)
    except UnicodeEncodeError:
        enc, data = "utf-8-sig", new_text.encode("utf-8-sig")
    name = backup_file(path, raw)
    with open(path, "wb") as f:
        f.write(data)
    log_err("回写 %s (%s)，旧文件备份 %s" % (os.path.basename(path), enc, name or "失败"))
    return "已回写到文件"


def write_back_new_file(path, topic, lang, code):
    """文件还没有题面注释时：在开头补上题面注释，再写入完整新代码（先备份，沿用编码/行尾）。"""
    with open(path, "rb") as f:
        raw = f.read()
    enc = detect_enc(raw)
    try:
        text = raw.decode(enc)
    except UnicodeDecodeError:
        enc, text = "utf-8", raw.decode("utf-8", errors="replace")
    nl = "\r\n" if "\r\n" in text else "\n"
    topic_text = str(topic or "").replace("\r", " ").replace("\n", " ").strip()
    if lang == "html":
        comment = "<!-- 题目：" + topic_text.replace("-->", "—>") + " -->"
    elif lang in ("css", "js"):
        comment = "/* 题目：" + topic_text.replace("*/", "* /") + " */"
    else:
        comment = "// 题目：" + topic_text
    new_text = comment + nl + nl.join(code.splitlines()) + nl
    if new_text.rstrip("\r\n") == text.rstrip("\r\n"):
        return "和文件里的代码一样，没改"
    try:
        data = new_text.encode(enc)
    except UnicodeEncodeError:
        enc, data = "utf-8-sig", new_text.encode("utf-8-sig")
    if not backup_file(path, raw=raw, tag="补题面前-"):
        return "旧文件备份失败，没回写"
    try:
        with open(path, "wb") as f:
            f.write(data)
    except OSError as e:
        return "写入失败：" + str(e)[:80]
    log_err("回写 %s（补题面注释，%s），旧文件备份已保存" % (os.path.basename(path), enc))
    return "已回写（并补上题面注释）"


def server_up(require_ready=True):
    try:
        with urllib.request.urlopen(SERVER + "/api/health", timeout=3) as r:
            d = json.loads(r.read().decode("utf-8"))
            state = d.get("ai", {}).get("state", "")
            return (state == "ready" or not require_ready), state
    except Exception:
        return False, "off"


def backend_python():
    """后端用哪个 Python：ai/runtime_config.json 里写的优先（GPU 环境），没有就老的 py312"""
    cand = os.path.join(TOOL_DIR, "ai", "py312", "python.exe")
    try:
        with open(os.path.join(TOOL_DIR, "ai", "runtime_config.json"), encoding="utf-8") as f:
            p = str(json.load(f).get("python", "")).replace("/", os.sep)
        if p:
            full = p if os.path.isabs(p) else os.path.join(TOOL_DIR, p)
            if os.path.isfile(full):
                return full
    except Exception:
        pass
    return cand


DEV_PYTHON = {"cpu": os.path.join("ai", "py312", "python.exe"),
              "cuda": os.path.join("ai", "py312-cuda", "Scripts", "python.exe")}
RUNTIME_PATH = os.path.join(TOOL_DIR, "ai", "runtime_config.json")


def set_runtime_device(device, path=None):
    """把 ai/runtime_config.json 的 device/python 改成目标设备，返回 (写没写成, 说明)。
    GPU 环境不存在时直接不写——指到一个不存在的解释器上，后端就连不起来了。
    环境是否存在一律按配置文件所在的项目根判断（传了 path 就不会碰到真实那份）。"""
    p = path or RUNTIME_PATH
    base = os.path.dirname(os.path.dirname(os.path.abspath(p)))
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {"model_dir": "ai/model", "name": ""}
    want = "cuda" if str(device).upper() == "GPU" else "cpu"
    py = DEV_PYTHON[want]
    if not os.path.isfile(os.path.join(base, py)):
        return False, ("没找到 CUDA 环境（%s）。按《迁移部署文档》「想换成 GPU / 更大模型」装好后这里才能切。" % py)
    d["device"] = want
    d["python"] = py
    d.setdefault("name", "")
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception as e:
        return False, "配置写不进去：" + str(e)[:80]
    return True, ""


def backend_device():
    """后端真正跑在什么设备上——以 health 为准，不拿配置文件猜"""
    try:
        with urllib.request.urlopen(SERVER + "/api/health", timeout=3) as r:
            return str(json.loads(r.read().decode("utf-8")).get("ai", {}).get("device", ""))
    except Exception:
        return ""


def skeleton_text(fname, items, page):
    """骨架文件的内容：注释里就是分派给这个文件的题面条目。
    浮窗监听这个文件时直接拿这段注释当题面，不用手工再抄一遍。"""
    if fname.endswith(".css"):
        lines = ["/* 由浮窗生成的骨架（对应页面：" + page + "）"]
        if items:
            lines.append("   要实现下面这些条目：")
            lines += ["   " + it for it in items]
        else:
            lines.append("   题面写在这段注释里，改完保存即可出码")
        lines += ["*/", ""]
    else:
        lines = ["// 由浮窗生成的骨架（对应页面：" + page + "）"]
        if items:
            lines.append("// 要实现下面这些条目：")
            lines += ["// " + it for it in items]
        else:
            lines.append("// 题面写在这里，改完保存即可出码")
        lines.append("")
    return "\n".join(lines)


def make_skeletons(dirpath, plan, page, eol="\n"):
    """按分派清单在同目录建 style.css / app.js。已存在的一律跳过——绝不覆盖用户写过的东西。
    返回 (新建, 跳过)"""
    made, skip = [], []
    for fname in ("style.css", "app.js"):
        items = (plan or {}).get(fname) or []
        p = os.path.join(dirpath, fname)
        if os.path.exists(p):
            skip.append(fname)
            continue
        try:
            with open(p, "w", encoding="utf-8", newline=eol) as f:
                f.write(skeleton_text(fname, items, page))
            made.append(fname)
        except Exception as e:
            skip.append(fname + "（" + str(e)[:24] + "）")
    return made, skip


def dev_label(dev):
    """后端的 cpu/cuda 换成开关上的 CPU/GPU（对不上就返回空，开关保持原样不乱点）"""
    d = str(dev or "").lower()
    return "GPU" if d.startswith("cuda") else ("CPU" if d == "cpu" else "")


def ask_shutdown():
    """切设备要换个 Python 重开后端，让后端自己退出（生成中会被拒绝）"""
    try:
        req = urllib.request.Request(SERVER + "/api/shutdown", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            d = json.loads(r.read().decode("utf-8"))
        return bool(d.get("ok")), d.get("reason", "")
    except Exception as e:
        return False, str(e)[:60]


def ask_reload():
    """后端活着但模型加载失败（state=error）：叫它重新加载一次，别等 60 秒后直接报启动失败"""
    try:
        req = urllib.request.Request(SERVER + "/api/reload", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode("utf-8")).get("ok", False)
    except Exception:
        return False


def backend_tag():
    """状态行里标一下当前是哪个模型、跑在什么设备上"""
    try:
        with urllib.request.urlopen(SERVER + "/api/health", timeout=3) as r:
            a = json.loads(r.read().decode("utf-8")).get("ai", {})
        name = str(a.get("model", "")).split("/")[-1]
        m = re.search(r"(\d+(?:\.\d+)?B)", name, re.I)
        return (m.group(1) if m else name[:16]) + " " + ("GPU" if a.get("device") == "cuda" else "CPU")
    except Exception:
        return ""


def try_start_server():
    exe = backend_python()
    if not os.path.isfile(exe):
        return False
    # 新控制台并最小化: 报错仍可看, 又不容易被误关; 不能用 DETACHED_PROCESS(无控制台时 server.py 的 stdout 包装会崩)
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 6  # SW_MINIMIZE
    subprocess.Popen(
        [exe, "server.py"],
        cwd=TOOL_DIR,
        creationflags=subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP,
        startupinfo=si,
        stdin=subprocess.DEVNULL,
    )
    return True


def virtual_screen():
    """所有显示器合起来的虚拟桌面范围 (x, y, w, h); 取不到就只给主屏"""
    u = ctypes.windll.user32
    x, y, w, h = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    if w > 0 and h > 0:
        return x, y, w, h
    return 0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1)


def ocr_cjk_clean(t):
    """WinRT OCR 会把中文逐字拆开(识别成「课 程 卡 片」), 拼题面前把 CJK 之间的空格并掉。
    不散字归一化的话, 模型看到的是一堆碎字, 要么照抄成怪样子要么整段忽略。"""
    t = re.sub(r"(?<=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef\u2018\u2019\u201c\u201d\u2026])"
               r"\s+(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef\u2018\u2019\u201c\u201d\u2026])", "", t)
    return re.sub(r"\s{2,}", " ", t).strip()


class Busy(Exception):
    """后端同一时刻只跑一条生成，第二条拿到的就是 503；单独一个类型才好在 worker 里排队重试"""


def http_fail(e):
    """HTTPError → 该抛的异常。后端把原因写在 503/4xx 的响应体里，
    不读出来用户只看到「HTTP Error 503: Service Unavailable」，分不清是在排队还是坏了。"""
    reason = ""
    try:
        reason = str(json.loads(e.read().decode("utf-8", "replace")).get("reason") or "")
    except Exception:
        pass
    if e.code == 503:
        return Busy(reason or "后端忙")
    return RuntimeError(reason or str(e))


def call_generate(topic, mode, style=None, on_piece=None, files=None, names=None, base_dir=None,
                  mockup=None, src=None, refs=None, assets=None):
    """调后端出码, 返回 (代码, 用时, 是否截断, 漏项名列表, 漏项→建议写法)。
    给了 on_piece 就走 SSE 流式(边生成边回调); 后端是旧版没这个路由时自动退回整份接口。
    base_dir 是监听文件所在目录: 预览页的相对图片/外链资源要按它取;
    mockup 是截屏时顺手存下来的那块图, 后端量得出整页版式就按它拼。
    refs=False 关掉题库参考（请求体 refs:false）；问答走知识库不是题库，不受这个开关影响。"""
    global LAST_MODEL, LAST_FORM, LAST_RUN
    body = {"mode": mode, "text": topic}
    if refs is False and mode != "qa":
        body["refs"] = False
    if style:
        body["style"] = style
    if files:
        body["files"] = files
    if names:
        body["names"] = names
    if base_dir:
        body["dir"] = base_dir
    if mockup:
        body["mockup"] = mockup
    if src:
        body["src"] = src
    if assets:
        body["assets"] = assets
    data = json.dumps(body).encode("utf-8")
    if on_piece is not None:
        try:
            return _call_stream(data, on_piece)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    req = urllib.request.Request(
        SERVER + "/api/generate", data=data,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise http_fail(e)
    if not d.get("ok"):
        raise RuntimeError(d.get("reason", "未知错误"))
    LAST_MODEL = str(d.get("model") or "")
    LAST_FORM = str(d.get("form") or "")
    LAST_RUN = dict(d.get("run") or {})
    return (d["code"], d.get("latency_s", ""), bool(d.get("truncated")),
            list(d.get("misses") or []), d.get("adds") or {}, dict(d.get("plan") or {}),
            dict(d.get("retry") or {}), list(d.get("refs") or []))


def _call_stream(data, on_piece):
    global LAST_MODEL, LAST_FORM, LAST_RUN
    req = urllib.request.Request(
        SERVER + "/api/generate_stream", data=data,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=300)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise          # 后端是旧版没这条路由，交给 call_generate 退回整份接口
        raise http_fail(e)
    with resp as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").rstrip()
            if not line.startswith("data: "):
                continue
            try:
                d = json.loads(line[6:])
            except Exception:
                continue
            if "t" in d:
                if on_piece(d["t"]) is False:
                    break
                continue
            done = d.get("done") or {}
            if not done.get("ok"):
                raise RuntimeError(done.get("reason", "未知错误"))
            LAST_MODEL = str(done.get("model") or "")
            LAST_FORM = str(done.get("form") or "")
            LAST_RUN = dict(done.get("run") or {})
            return (done["code"], done.get("latency_s", ""), bool(done.get("truncated")),
                    list(done.get("misses") or []), done.get("adds") or {},
                    dict(done.get("plan") or {}), dict(done.get("retry") or {}),
                    list(done.get("refs") or []))
    raise RuntimeError("流式连接中断，没拿到结果")


def _post_json(path, body, timeout=300):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(SERVER + path, data=data,
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise http_fail(e)


def call_check(mode, topic, code, files=None, names=None, base_dir=None, refs=True):
    """检查当前代码（不调模型）：后端跑同一套编译/静态验收，返回 {misses, adds, compile, run, ...}"""
    body = {"mode": mode, "text": topic, "code": code}
    if files:
        body["files"] = files
    if names:
        body["names"] = names
    if base_dir:
        body["dir"] = base_dir
    if refs is False:
        body["refs"] = False
    d = _post_json("/api/check", body, timeout=180)
    if not d.get("ok"):
        raise RuntimeError(d.get("reason", "未知错误"))
    return d


def call_rewrite(mode, topic, code, target, instruction="", files=None, names=None, base_dir=None,
                 refs=True):
    """只重写选中的片段：后端只让模型出替换片段、拼回全文并验收，返回 {code(新全文), replacement, misses, ...}"""
    body = {"mode": mode, "text": topic, "code": code, "target": target, "instruction": instruction}
    if files:
        body["files"] = files
    if names:
        body["names"] = names
    if base_dir:
        body["dir"] = base_dir
    if refs is False:
        body["refs"] = False
    d = _post_json("/api/rewrite", body, timeout=300)
    if not d.get("ok"):
        raise RuntimeError(d.get("reason", "未知错误"))
    return d


def cancel_generate():
    """让后端提前收尾(生成是 greedy 的, 客户端不管了 CPU 也照烧, 必须真的叫停)"""
    try:
        req = urllib.request.Request(SERVER + "/api/cancel", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
        return True
    except Exception:
        return False


def backup_file(path, raw=None, tag="", record=True):
    """把文件当前字节存进 ai浮窗_backup\\(留 40 个), 返回备份文件名; 失败返回空串。
    record=True 时把「备份名 → 原文件绝对路径」记进 index.json：撤销按完整路径找，
    不同目录的同名文件不会串；撤销前留的那份不记，所以再点一次是继续往前撤而不是重做。"""
    try:
        if raw is None:
            with open(path, "rb") as f:
                raw = f.read()
        os.makedirs(BACKUP_DIR, exist_ok=True)
        name = time.strftime("%Y%m%d-%H%M%S") + "-" + tag + os.path.basename(path)
        with open(os.path.join(BACKUP_DIR, name), "wb") as f:
            f.write(raw)
        for old in sorted(x for x in os.listdir(BACKUP_DIR) if x != "index.json")[:-40]:
            os.remove(os.path.join(BACKUP_DIR, old))
        if record:
            rows = _load_index()
            rows.append({"name": name, "path": os.path.abspath(path), "tag": tag, "time": time.time()})
            _save_index(rows)
        return name
    except Exception as e:
        log_err("备份失败: " + repr(e)[:200])
        return ""


def make_companion_vue_page(html_path, topic=None):
    """根据当前 HTML 的题面，在同目录生成/替换 Vue 3 演示页 model.html。
    返回 (状态文字, 是否成功)。生成前备份旧 model.html，并自动放置 assets/vue3.js。"""
    path = str(html_path or "")
    if not path or not os.path.isfile(path):
        return "先绑定一个 .html 文件，再生成配套页", False
    base = os.path.dirname(os.path.abspath(path))
    target = os.path.join(base, "model.html")
    if os.path.abspath(path).lower() == os.path.abspath(target).lower():
        return "当前已经是 model.html，不需要再生成配套页", False
    if topic is None:
        topic = extract_topic(path)[0]
    topic = (topic or "").strip()
    if not topic:
        return "当前文件开头没有题面注释，无法生成配套页", False
    if is_question(topic):
        return "当前文件是问答，不能生成配套页", False
    try:
        sys.path.insert(0, TOOL_DIR)
        from vue3_template import build_vue3_demo_page
    except Exception as e:
        return "缺少 vue3_template.py：" + str(e)[:80], False
    try:
        assets = scan_assets(path)
        files = {}
        for name in os.listdir(base):
            fp = os.path.join(base, name)
            if os.path.isfile(fp) and name.lower().endswith((".html", ".htm")):
                files[name] = ""
        files["model.html"] = ""
        code, notes = build_vue3_demo_page(topic, assets, files)
        try:
            ensure_vue_runtime(target, "vue3.js")
        except OSError as e:
            return str(e) + "，未生成配套页", False
        existed = os.path.exists(target)
        if existed and not backup_file(target, tag="配套页覆盖前-"):
            return "旧 model.html 备份失败，未覆盖", False
        comment = "<!-- 题目：" + topic.replace("-->", "—>") + " -->\n"
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(comment + code)
        # model.html 生成后，顺手给当前首页加一个入口，用户从 index 里点一下就能打开它
        ensure_index_links_model(path)
        msg = ("已覆盖配套页 model.html（原文件已备份）" if existed else "已生成配套页 model.html")
        if notes:
            msg += " · " + " · ".join(notes[:3])
        log_err(("覆盖" if existed else "生成") + "配套页 model.html")
        return msg, True
    except Exception as e:
        return "生成配套页失败：" + str(e)[:120], False


def auto_make_model_if_needed(topic, write_result, watch_path):
    """首页回写成功后，如果题面里同时要求 model.html 或 Vue，就自动补配套 Vue 页。
    返回空字符串（未触发）或状态文字。"""
    if not re.search(r"model\.html|vue", topic or "", re.I):
        return ""
    if not str(write_result or "").startswith("已回写"):
        return ""
    path = str(watch_path or "")
    if not path.lower().endswith((".html", ".htm")):
        return ""
    if os.path.basename(path).lower() == "model.html":
        return ""
    msg, ok = make_companion_vue_page(path, topic)
    if ok:
        return "已按题面自动生成配套 model.html"
    return "自动生成 model.html 未完成：" + (msg or "未知原因")


def ensure_index_links_model(index_path):
    """已有首页还没有指向 model.html 的链接时，把导航里的“二手车资讯/……/会员中心”
    这类入口改成 href="model.html"；不额外塞悬浮链接。返回是否真的写了文件（写前备份）。"""
    path = str(index_path or "")
    if not path or not os.path.isfile(path) or not path.lower().endswith((".html", ".htm")):
        return False
    try:
        with open(path, "rb") as f:
            raw = f.read()
        enc = detect_enc(raw)
        text = raw.decode(enc)
    except Exception:
        return False
    labels = {"二手车资讯", "二手车咨询", "汽车资讯", "出行咨询", "旅客中心", "会员中心", "联系我们"}
    pieces, last, changed = [], 0, False
    for m in re.finditer(r'<a\b([^>]*)>(.*?)</a>', text, re.I | re.S):
        inner = re.sub(r"<[^>]+>", "", m.group(2))
        inner = re.sub(r"\s+", "", inner)
        if inner not in labels:
            continue
        attrs = m.group(1)
        href_m = re.search(r'href\s*=\s*(["\'])([^"\']*)\1', attrs, re.I)
        if href_m and href_m.group(2).strip() not in ("", "#"):
            continue
        if href_m:
            new_attrs = attrs[:href_m.start()] + 'href="model.html"' + attrs[href_m.end():]
        else:
            new_attrs = attrs + ' href="model.html"'
        if inner == "联系我们" and not re.search(r"\btarget\s*=", new_attrs, re.I):
            new_attrs += ' target="_blank" rel="noopener"'
        pieces.append(text[last:m.start()])
        pieces.append("<a" + new_attrs + ">" + m.group(2) + "</a>")
        last = m.end()
        changed = True
    if not changed:
        return False
    new_text = "".join(pieces) + text[last:]
    try:
        data = new_text.encode(enc)
    except UnicodeEncodeError:
        enc, data = "utf-8-sig", new_text.encode("utf-8-sig")
    if not backup_file(path, raw=raw, tag="加Vue入口前-"):
        return False
    try:
        with open(path, "wb") as f:
            f.write(data)
    except OSError:
        return False
    log_err("自动把 %s 的导航入口指向 model.html" % os.path.basename(path))
    return True


_BRAND_SKIP = {
    "首页", "企业概况", "新闻中心", "新闻资讯", "产品服务", "联系我们", "企业门户",
    "企业门户网站", "门户网站", "网站首页", "会员中心", "旅客中心", "出行咨询",
    "服务网络", "关于我们", "关于", "企业文化", "新手指南", "常见问题",
    "用心服务每一天", "品质车源与用车服务", "品质车源", "安心交易",
    "企业官网", "公司网站", "官方网站", "公司官网", "网站", "品牌展示",
}


def guess_brand_from_html(html_path):
    """从没有题面注释的 HTML 里认品牌（优先看 title / h1）。认不出返回空串。"""
    try:
        content = read_source(html_path)
    except Exception:
        return ""
    candidates = []
    for tag in ("title", "h1"):
        for m in re.finditer(r"<%s\b[^>]*>(.*?)</%s\s*>" % (tag, tag), content, re.S | re.I):
            plain = re.sub(r"<[^>]+>", " ", m.group(1))
            plain = re.sub(r"\s+", " ", plain).strip()
            for part in re.split(r"\s+[-—–|｜]\s*|[·•：:]", plain):
                part = re.sub(r"\s+", " ", part).strip(" ，,。；;")
                if not (2 <= len(part) <= 16) or part in _BRAND_SKIP:
                    continue
                if re.search(r"vue|核心特性|演示|首页|导航|登录|注册", part, re.I):
                    continue
                if part not in candidates:
                    candidates.append(part)
    for part in candidates:
        if re.search(r"(?:快客|集团|公司|股份|商城|平台|科技|物流|酒店|银行|学院|大学|医院|航空|旅游|客运|超市|汽车|车行)$", part):
            return part
    return candidates[0] if candidates else ""


def looks_like_vue_page(html_path):
    """粗略判断文件本身是不是 Vue 页面（用于避免把老师给的/已有的 Vue 页自动覆盖掉）。"""
    try:
        text = read_source(html_path)
    except Exception:
        return False
    return bool(re.search(r"Vue\s*\.\s*createApp\s*\(|new\s+Vue\s*\(|v-cloak|\bid\s*=\s*[\"']app[\"']",
                          text, re.I))


def default_vue_topic(html_path):
    """给没有题面注释、名字叫 model.html 的文件补一个默认 Vue 演示题面。"""
    brand = guess_brand_from_html(html_path)
    if not brand:
        sibling = os.path.join(os.path.dirname(os.path.abspath(html_path)), "index.html")
        if os.path.isfile(sibling):
            brand = guess_brand_from_html(sibling)
    name = ("“" + brand + "”的 ") if brand else ""
    return ("请用 Vue 3 制作" + name + "Vue 核心特性演示页：包含双大括号数据绑定、"
            "v-bind/v-on/v-if/v-show/v-for 指令、计算属性、监听器和表单元素。")


def make_companion_home_page(html_path, topic=None):
    """当前绑定的是 model.html 时，按同题面/同品牌/同图片生成或覆盖配套首页 index.html。
    返回 (状态文字, 是否成功)。旧 index.html 会先备份；不修改正在编辑的 model.html。"""
    path = str(html_path or "")
    if not path or not os.path.isfile(path):
        return "先绑定一个 .html 文件，再生成配套页", False
    base = os.path.dirname(os.path.abspath(path))
    target = os.path.join(base, "index.html")
    if os.path.abspath(path).lower() == os.path.abspath(target).lower():
        return "当前已经是 index.html，不需要再生成配套首页", False
    if topic is None:
        topic = extract_topic(path)[0]
    topic = (topic or "").strip()
    if topic and is_question(topic):
        return "当前文件是问答，不能生成配套页", False
    try:
        sys.path.insert(0, TOOL_DIR)
        from site_template import build_site_page
    except Exception as e:
        return "缺少 site_template.py：" + str(e)[:80], False
    try:
        site_topic = topic
        if not site_topic:
            # 老师给的 model.html / 手工改过的页面可能没有题面注释：从标题和正文里认品牌
            brand = guess_brand_from_html(path)
            site_topic = ("网站名称：" + brand) if brand != "企业门户" else (
                "企业门户网站首页：LOGO、导航栏、新闻栏、内容栏、版权声明")
        assets = scan_assets(path)
        files = {}
        for name in os.listdir(base):
            fp = os.path.join(base, name)
            if os.path.isfile(fp) and name.lower().endswith((".html", ".htm")):
                files[name] = ""
        files["index.html"] = ""
        code, notes = build_site_page(site_topic, assets, files)
        existed = os.path.exists(target)
        if existed and not backup_file(target, tag="配套首页覆盖前-"):
            return "旧 index.html 备份失败，未覆盖", False
        comment = "<!-- 题目：" + site_topic.replace("-->", "—>") + " -->\n"
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(comment + code)
        msg = ("已覆盖配套首页 index.html（原文件已备份）" if existed else "已生成配套首页 index.html")
        if notes:
            msg += " · " + " · ".join(notes[:3])
        log_err(("覆盖" if existed else "生成") + "配套首页 index.html")
        return msg, True
    except Exception as e:
        return "生成配套首页失败：" + str(e)[:120], False


def make_companion_page(html_path, topic=None):
    """生成配套页：绑定 model.html 时补 index.html，其他 HTML 时补 model.html。"""
    name = os.path.basename(str(html_path or "")).lower()
    if name == "model.html":
        return make_companion_home_page(html_path, topic)
    return make_companion_vue_page(html_path, topic)


def hotkey_loop(hint_box, on_trigger):
    """Register each fallback with a unique ID and always release it."""
    user32 = ctypes.windll.user32
    for hotkey_id, (name, mod, vk) in enumerate(HOTKEYS, start=1):
        if user32.RegisterHotKey(None, hotkey_id, mod, vk):
            hint_box[0] = name
            msg = ctypes.wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == 0x0312 and msg.wParam == hotkey_id:
                        on_trigger()
            finally:
                user32.UnregisterHotKey(None, hotkey_id)
            return
    hint_box[0] = "（热键被占用）"

def main():
    cfg = load_cfg()
    state = {
        "mtime": None,
        "topic": "",
        "generating": False,
        "pending": None,
        "visible": True,
        "hint": [cfg.get("hotkey_hint", "Alt+Q")],
        "lang": 'c',
        "style": cfg.get("style") if cfg.get("style") in STYLE_NAME else "css",
        "extra": "",
        "cancel": False,
        "gen_t0": None,
        "wait_base": "",
        "stream_n": 0,
        "stream_retry": False,
        "misses": [],
        "adds": {},
        "last_code": "",
        "last_topic": "",
        "last_mode": "",
        "refs": [],
        "refs_on": cfg.get("refs_on", True) is not False,
        "auto_replace": bool(cfg.get("auto_replace", True)),
        "style_file": "",
        "auto_topic": False,
        "asset_sig": None,
        "asset_sig_file": "",
    }

    # VS 外部工具会把当前文件路径作为 argv[1] 传进来；已有实例时改为写 cmd 文件移交
    arg_file = ""
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        arg_file = os.path.abspath(sys.argv[1])
    ctypes.windll.kernel32.CreateMutexW(None, False, "AI浮窗单实例_代码改错_v1")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        # 已有实例: 把要监听的文件(可能为空=仅要求弹出)写进 cmd 文件, 由旧实例接管
        with open(os.path.join(TOOL_DIR, "ai浮窗_cmd.json"), "w", encoding="utf-8") as f:
            json.dump({"watch_file": arg_file}, f, ensure_ascii=False)
        return
    if arg_file:
        cfg["watch_file"] = arg_file
        save_cfg(cfg)

    root = tk.Tk()
    root.withdraw()
    win = tk.Toplevel(root)
    win.title("AI 参考代码浮窗")
    win.attributes("-topmost", True)
    try:
        win.attributes("-alpha", cfg["alpha"])
    except Exception:
        pass
    win.configure(bg="#14161a")
    w, h = cfg.get("size", DEFAULT_CFG["size"])
    x, y = cfg.get("pos", DEFAULT_CFG["pos"])
    win.geometry(f"{w}x{h}+{x}+{y}")
    win.minsize(560, 620)      # 7 个网页风格按钮分两行，窗口太小会把新功能按钮挤没

    mono = tkfont.Font(family="Consolas", size=11)

    def copy_and_hide():
        # 原样复制：考试要求的区块注释（LOGO 区/导航区/…）必须留着，剥掉就不合规了
        code = txt.get("1.0", "end").rstrip("\n")
        if not code.strip():
            lbl_status.config(text="没有可复制的代码", fg="#e8a04c")
            return
        root.clipboard_clear()
        root.clipboard_append(code)
        root.update()
        state["visible"] = False
        win.withdraw()

    def backend_worker():
        ok, st = server_up()
        if ok:
            post(lambda: (btn_srv.config(text="后端就绪", state="disabled"),
                          lbl_status.config(text="后端已在运行", fg="#7aa56c")))
            return
        post(lambda: btn_srv.config(state="disabled", text="启动中…"))
        try_start_server()
        for _ in range(60):
            time.sleep(1.5)
            ok, st = server_up()
            if ok:
                break
        if ok:
            post(lambda: (btn_srv.config(text="后端就绪", state="disabled"),
                          lbl_status.config(text="后端已启动，保存文件即可生成", fg="#7aa56c")))
        else:
            post(lambda: (btn_srv.config(text="启动失败·重试", state="normal"),
                          lbl_status.config(text="启动失败：手动运行 启动.bat 看黑窗口报错", fg="#e07b6c")))

    def do_capture(x, y, w, h):
        lbl_status.config(text="识别中…", fg="#e8a04c")
        try:
            scale = ctypes.windll.shcore.GetScaleFactorForDevice(0) / 100.0
        except Exception:
            scale = 1.0
        out = os.path.join(TOOL_DIR, "ai浮窗_ocr.json")
        shot = os.path.join(TOOL_DIR, "ai浮窗_shot.png")
        ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
        args = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", os.path.join(TOOL_DIR, "ocr_screen.ps1"),
                "-X", str(int(x * scale)), "-Y", str(int(y * scale)),
                "-W", str(int(w * scale)), "-H", str(int(h * scale)),
                "-Out", out, "-Shot", shot]

        def work():
            try:
                try:
                    os.remove(out)
                except FileNotFoundError:
                    pass
                proc = subprocess.run(args, capture_output=True, timeout=90)
                if proc.returncode != 0 and not os.path.isfile(out):
                    detail = proc.stderr.decode("utf-8", "replace")[-180:]
                    raise RuntimeError("Windows OCR 未完成。" + detail)
                with open(out, encoding="utf-8-sig") as f:
                    rows = json.load(f)
                if not isinstance(rows, list):
                    raise RuntimeError("OCR 返回格式无效")
            except Exception as e:
                post(lambda: lbl_status.config(text="识别失败：" + str(e)[:100], fg="#e07b6c"))
                return
            if not rows and not os.path.isfile(shot):
                post(lambda: lbl_status.config(text="没识别到文字，请选大一点或更清晰的区域", fg="#e8a04c"))
                return
            blocks = "\n".join(
                f"[{r.get('x',0)},{r.get('y',0)} {r.get('w',0)}x{r.get('h',0)}] " + ocr_cjk_clean(str(r.get("t", "")))
                for r in rows if str(r.get("t", "")).strip())
            if not blocks.strip() and not os.path.isfile(shot):
                post(lambda: lbl_status.config(text="OCR 没有识别到可用文字", fg="#e8a04c"))
                return
            post(lambda: show_ocr_review(blocks, len(rows), shot))

        threading.Thread(target=work, daemon=True).start()

    def show_ocr_review(blocks, count, shot=None):
        """识别出的文字当题面：C / 样式 / 脚本模式自动切问答生成答案（命中本地题库时秒回）；
        网页模式按当前网页风格出码，只展示不回写。
        shot 是同一块区域的截图：能认出整页版式时后端按效果图量出来的尺寸拼。"""
        clean_text = re.sub(r"(?m)^\[\d+\s*,\s*\d+\s+\d+x\d+\]\s*", "", blocks).strip()
        win.deiconify()
        win.lift()
        state["visible"] = True
        if state["lang"] in ("c", "css", "js"):
            topic = "截图题目识别（按原来的方式自动生成答案）：\n" + clean_text
            state["topic"] = ""
            lbl_status.config(text=f"截图已识别 {count} 行，正在自动生成答案…", fg="#e8a04c")
            threading.Thread(target=worker, args=(topic, "qa"), kwargs={"write": False}, daemon=True).start()
            return
        topic = "截图识别的题目：\n" + (clean_text or "（截图里没识别到文字，按截图版式生成）")
        lbl_status.config(text=f"截图已识别 {count} 行，按当前风格生成参考代码（只展示，不回写）…", fg="#e8a04c")
        threading.Thread(target=worker, args=(topic,),
                         kwargs={"write": False, "mockup": shot}, daemon=True).start()

    def on_screenshot():
        if state["generating"]:
            lbl_status.config(text="正在生成中，稍后再截屏", fg="#e8a04c")
            return
        vx, vy, vw, vh = virtual_screen()
        sel = tk.Toplevel(root)
        sel.overrideredirect(True)
        sel.geometry(f"{vw}x{vh}+{vx}+{vy}")
        sel.attributes("-topmost", True)
        sel.configure(bg="black")
        try:
            sel.attributes("-alpha", 0.4)
        except Exception:
            pass
        cv = tk.Canvas(sel, bg="black", highlightthickness=0, cursor="cross")
        cv.pack(fill="both", expand=True)
        # 半透明层上画字会重影(分层窗口 + ClearType), 提示条单独开一个不透明小窗放主屏顶部正中
        tip = tk.Toplevel(root)
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, bg="#1f2430", fg="#ffffff", padx=16, pady=8, font=("Microsoft YaHei", 12, "bold"),
                 text="按住鼠标左键拖出一个框，框住题目文字，松开就识别并按当前风格生成参考代码（只展示，不回写）      Esc 取消",
                 highlightthickness=1, highlightbackground="#4da3ff").pack()
        tip.update_idletasks()
        tip.geometry("+%d+%d" % (max(0, (root.winfo_screenwidth() - tip.winfo_reqwidth()) // 2), 40))
        box = {"sx": 0, "sy": 0, "rect": None, "size": None}

        def close_sel():
            tip.destroy()
            sel.destroy()

        def press(e):
            box["sx"], box["sy"] = e.x, e.y
            cv.delete("sel")
            box["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="#4da3ff", width=2, tags="sel")
            box["size"] = cv.create_text(e.x, e.y, anchor="se", fill="#4da3ff",
                                         font=("Consolas", 11), text="", tags="sel")

        def move(e):
            if box["rect"] is None:
                return
            cv.coords(box["rect"], box["sx"], box["sy"], e.x, e.y)
            cv.coords(box["size"], e.x, e.y)
            cv.itemconfig(box["size"], text="%d x %d" % (abs(e.x - box["sx"]), abs(e.y - box["sy"])))

        def release(e):
            x1, y1 = min(box["sx"], e.x), min(box["sy"], e.y)
            x2, y2 = max(box["sx"], e.x), max(box["sy"], e.y)
            close_sel()
            if x2 - x1 < 10 or y2 - y1 < 10:
                lbl_status.config(text="要按住鼠标拖出一个框再松开（刚才的选区太小）", fg="#e8a04c")
                return
            # 用 after 不用 sleep: 让遮罩真的从屏幕上消失后再截屏
            root.after(300, lambda: do_capture(x1 + vx, y1 + vy, x2 - x1, y2 - y1))

        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", move)
        cv.bind("<ButtonRelease-1>", release)
        cv.bind("<Escape>", lambda e: close_sel())
        sel.bind("<Escape>", lambda e: close_sel())
        sel.focus_force()

    head = tk.Frame(win, bg="#14161a")
    head.pack(fill="x", padx=10, pady=(8, 2))
    lbl_file = tk.Label(head, text="未绑定文件", bg="#14161a", fg="#8ab4f8",
                        font=("Microsoft YaHei", 10, "bold"))
    lbl_file.pack(side="left")
    lbl_key = tk.Label(head, text="Alt+Q 显隐 · 双击文件名选文件", bg="#14161a", fg="#5f6368",
                       font=("Microsoft YaHei", 9))
    lbl_key.pack(side="right")
    btn_copy = tk.Button(head, text="复制并隐藏", command=copy_and_hide,
                         bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                         activeforeground="#ffffff", relief="flat",
                         font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_copy.pack(side="right", padx=(0, 10))
    btn_srv = tk.Button(head, text="启动后端", command=lambda: threading.Thread(
                            target=backend_worker, daemon=True).start(),
                        bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                        activeforeground="#ffffff", relief="flat",
                        font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_srv.pack(side="right", padx=(0, 8))

    devSeg = tk.Frame(head, bg="#14161a")
    devSeg.pack(side="right", padx=(0, 8))

    def paint_dev(dev):
        state["dev"] = dev
        for b in devSeg.winfo_children():
            if isinstance(b, tk.Button):
                on = b.cget("text") == dev
                b.config(bg="#3d6fb5" if on else "#1f2430", fg="#ffffff" if on else "#9aa0a6")

    def do_switch_dev(v):
        cur = dev_label(backend_device())
        if cur == v:
            post(lambda: lbl_status.config(text="后端已经在 " + v + " 上跑，没动", fg="#9aa0a6"))
            return
        done, msg = set_runtime_device(v)
        if not done:
            def bad():
                lbl_status.config(text=msg, fg="#e8a04c")
                paint_dev(cur)
            post(bad)
            return
        post(lambda: lbl_status.config(text="正在切到 " + v + "：重启后端（模型要重新加载，十几秒）…", fg="#e8a04c"))
        if cur:                                  # 后端在跑才要先让它退出；没在跑直接起
            ok, why = ask_shutdown()
            if not ok:
                post(lambda: lbl_status.config(text="后端不肯退出：" + why + "，配置已改，下次重启后端生效", fg="#e07b6c"))
                return
            for _ in range(24):                  # 等旧进程真的没了，否则新后端会撞端口直接退出
                time.sleep(0.5)
                up, stt = server_up()
                if not up and stt == "off":
                    break
        try_start_server()
        ready = False
        for _ in range(45):
            time.sleep(2)
            ok2, st2 = server_up()
            if ok2:
                ready = True
                break
            if st2 == "error":
                break
        new = dev_label(backend_device())

        def done2():
            paint_dev(new or v)
            if ready and new == v:
                lbl_status.config(text="已切到 " + v + "（" + backend_tag() + "），保存文件即按新设备生成", fg="#7aa56c")
            elif ready:
                lbl_status.config(text="后端起来了但设备显示 " + (new or "未知") + "，看一眼后端黑窗口", fg="#e8a04c")
            else:
                lbl_status.config(text="切换失败：后端没就绪（看 ai\\server_error.log）", fg="#e07b6c")
        post(done2)

    tk.Button(devSeg, text="CPU", command=lambda: threading.Thread(
        target=do_switch_dev, args=("CPU",), daemon=True).start(),
        relief="flat", font=("Microsoft YaHei", 9), padx=6, cursor="hand2").pack(side="left")
    tk.Button(devSeg, text="GPU", command=lambda: threading.Thread(
        target=do_switch_dev, args=("GPU",), daemon=True).start(),
        relief="flat", font=("Microsoft YaHei", 9), padx=6, cursor="hand2").pack(side="left")
    ALPHAS = (1.0, 0.85, 0.7, 0.5)

    def cycle_alpha():
        cur = cfg.get("alpha", 1.0)
        nxt = ALPHAS[(ALPHAS.index(cur) + 1) % len(ALPHAS)] if cur in ALPHAS else ALPHAS[0]
        cfg["alpha"] = nxt
        save_cfg(cfg)
        try:
            win.attributes("-alpha", nxt)
        except Exception:
            pass
        lbl_status.config(text="窗口透明度 %d%%（再点一次继续切换）" % round(nxt * 100), fg="#9aa0a6")

    tk.Button(head, text="透明度", command=cycle_alpha,
              bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
              activeforeground="#ffffff", relief="flat",
              font=("Microsoft YaHei", 9), padx=8, cursor="hand2").pack(side="right", padx=(0, 8))
    paint_dev("")

    lbl_status = tk.Label(win, text="就绪", bg="#14161a", fg="#9aa0a6",
                          font=("Microsoft YaHei", 9), anchor="w", justify="left", wraplength=480)
    lbl_status.pack(fill="x", padx=10)

    # 漏项单独一行: 状态行是一行 Label, 拼上漏项要 800 多像素, 520 宽的窗口会把最该看的漏项截掉
    planrow = tk.Frame(win, bg="#14161a")
    lbl_plan = tk.Label(planrow, text="", bg="#14161a", fg="#8ab4f8", font=("Microsoft YaHei", 9),
                        anchor="w", justify="left", wraplength=430)
    lbl_plan.pack(side="left")
    btn_skel = tk.Button(planrow, text="建外部文件", command=lambda: build_skel(),
                         bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                         activeforeground="#ffffff", relief="flat",
                         font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_skel.pack(side="right")

    missrow = tk.Frame(win, bg="#14161a")
    lbl_miss = tk.Label(missrow, text="", bg="#14161a", fg="#e8a04c", font=("Microsoft YaHei", 9),
                        anchor="w", justify="left", wraplength=360, cursor="hand2")
    lbl_miss.pack(side="left", fill="x", expand=True)

    # 引用行: 这轮到底从知识库/题库里塞了什么进提示词, 答错时代先能分清是检索错还是模型错
    refsrow = tk.Frame(win, bg="#14161a")
    lbl_refs = tk.Label(refsrow, text="", bg="#14161a", fg="#7fa8c9",
                        font=("Microsoft YaHei", 9), anchor="w", justify="left",
                        wraplength=360, cursor="hand2")
    lbl_refs.pack(side="left", fill="x", expand=True)

    # 题面板: 把文件开头的注释原样显示出来当提醒(就是 AI 实际拿到的题面); 点标题收起/展开, 滚轮可滚
    htmltools = tk.Frame(win, bg="#14161a")
    # 只对网页有意义的控件登记在这（(控件, pack 参数)），paint_topic 按当前文件语言切显隐
    web_only = []
    topic_open = {"on": True}
    topic_fit = {"w": 0, "lang": "", "raw": False, "qa": False}
    lbl_topic = tk.Label(win, text="题面", bg="#14161a", fg="#8ab4f8",
                          font=("Microsoft YaHei", 9, "bold"), anchor="w", cursor="hand2")
    lbl_topic.pack(fill="x", padx=10)
    topic_box = tk.Text(win, bg="#14161a", fg="#8ab4f8", font=("Consolas", 10), wrap="word",
                        height=1, bd=0, padx=10, pady=2, state="disabled",
                        selectbackground="#3a4048", selectforeground="#ffffff")

    def paint_topic():
        lang = topic_fit["lang"]
        if topic_fit["qa"]:
            mode = "问答模式 · 答案不回写"
        elif lang == "html":
            mode = "按网页出码 · " + STYLE_NAME.get(state["style"], "HTML+CSS")
        elif lang == "css":
            mode = "按样式表出码"
        elif lang == "js":
            mode = "按脚本出码"
        elif lang == "c":
            mode = "按 C 语言出码"
        else:
            mode = ""
        head = "题面（文件开头的注释" + ("，" + mode if mode else "") + "）"
        lbl_topic.config(text=head + ("  ▾ 点击收起" if topic_open["on"] else "  ▸ 点击展开"))
        topic_box.configure(height=1 if topic_open["on"] else 0)
        topic_fit["w"] = 0
        fit_topic()
        # 截屏识题对 C 卷也有用（卷面常常是文档/截图），整条工具栏留着；
        # 但「网页风格」四选一和「预览结果」在 C 文件里点了没意义，藏掉。
        if lang in ("html", "c", "css", "js"):
            if htmltools.winfo_manager() != "pack":
                htmltools.pack(fill="x", padx=10, pady=(0, 2), after=topic_box)
        elif htmltools.winfo_manager() == "pack":
            htmltools.pack_forget()
        web = lang in ("html", "css", "js")
        for w, kw in web_only:
            if web and w.winfo_manager() != "pack":
                w.pack(**kw)
            elif not web and w.winfo_manager() == "pack":
                w.pack_forget()

    def fit_topic(event=None):
        # 高度跟着内容走(最多 8 行), 窗口拉宽拉窄时重算; 不然会出现半行被切掉的样子
        if not topic_open["on"]:
            return
        w = topic_box.winfo_width()
        if w <= 1 or w == topic_fit["w"]:
            return
        topic_fit["w"] = w
        try:
            n = int(topic_box.count("1.0", "end", "displaylines")[0])
        except Exception:
            n = 1
        topic_box.configure(height=max(1, min(8, n)))

    def toggle_topic(event=None):
        topic_open["on"] = not topic_open["on"]
        paint_topic()

    def show_topic(raw, note="", lang=""):
        topic_box.configure(state="normal")
        topic_box.delete("1.0", "end")
        topic_box.insert("1.0", raw or note or "（未绑定文件，双击标题栏选一个 .c/.cpp/.html/.css/.js 文件）")
        topic_box.configure(state="disabled", fg="#8ab4f8" if raw else ("#e8a04c" if note else "#5f6368"))
        topic_fit["lang"] = lang
        paint_topic()

    topic_box.pack(fill="x", pady=(0, 4))
    lbl_topic.bind("<Button-1>", toggle_topic)
    topic_box.bind("<MouseWheel>", lambda e: topic_box.yview_scroll(-int(e.delta / 120), "units"))
    topic_box.bind("<Configure>", fit_topic)
    show_topic("", "")

    stylebar = tk.Frame(htmltools, bg="#14161a")
    stylebar.pack(fill="x")
    actionbar = tk.Frame(htmltools, bg="#14161a")
    actionbar.pack(fill="x", pady=(4, 0))
    tk.Label(stylebar, text="网页风格:", bg="#14161a", fg="#9aa0a6",
             font=("Microsoft YaHei", 9)).pack(anchor="w")
    styleSeg = tk.Frame(stylebar, bg="#14161a")
    styleSeg.pack(fill="x", pady=(2, 0))

    def paint_style(v):
        for b in styleSeg.winfo_children():
            on = LABEL_STYLE.get(b.cget("text")) == v
            b.config(bg="#3d6fb5" if on else "#1f2430", fg="#ffffff" if on else "#9aa0a6")

    def pick_style(v):
        state["style"] = v
        cfg["style"] = v          # 记住选择, 下次开浮窗还是这个风格
        save_cfg(cfg)
        paint_style(v)
        paint_topic()
        # 切了风格要马上看到区别: 用当前题面按新风格重新生成。但只展示不回写 ——
        # 只是想看一眼纯 HTML 长什么样, 不该把文件里那份 HTML+CSS 直接覆盖掉; 要落地点「回写到文件」。
        if state["lang"] == "html" and state["topic"] and not is_question(state["topic"]):
            lbl_status.config(text="已切到「" + STYLE_NAME.get(v, v)
                                     + "」，正在按新风格重新生成…", fg="#e8a04c")
            trigger(state["topic"], write=False, force=True, preview_only=True)

    style_choices = (("css", "HTML+CSS"), ("plain", "纯 HTML"), ("split", "外链分文件"),
                     ("vue", "Vue 2"), ("vue3", "Vue 3"), ("vuedemo", "Vue 演示模板"),
                     ("site", "企业模板·多行业"))
    for i, (val, label) in enumerate(style_choices):
        btn = tk.Button(styleSeg, text=label, command=lambda v=val: pick_style(v),
                        relief="flat", font=("Microsoft YaHei", 9),
                        padx=6, cursor="hand2")
        btn.grid(row=i // 4, column=i % 4, sticky="ew", padx=2, pady=2)
    for col in range(4):
        styleSeg.grid_columnconfigure(col, weight=1, uniform="style")
    paint_style(state["style"])

    def sync_auto_style(path):
        """按文件名套用自然风格：model.html 用 Vue 演示模板，index.html 用企业模板。
        只在切换到新文件时自动选一次；之后用户手动切风格不会被覆盖。"""
        ap = os.path.abspath(path).lower()
        if state.get("style_file") == ap:
            return
        state["style_file"] = ap
        want = {"model.html": "vuedemo", "index.html": "site"}.get(os.path.basename(path).lower())
        if want and state.get("style") != want:
            state["style"] = want
            cfg["style"] = want
            save_cfg(cfg)
            paint_style(want)
            paint_topic()

    btn_scr = tk.Button(actionbar, text="截屏识别", command=on_screenshot,
                        bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                        activeforeground="#ffffff", relief="flat",
                        font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_scr.pack(side="left", padx=(10, 0))
    btn_prev = tk.Button(actionbar, text="预览结果", command=lambda: open_preview(),
                         bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                         activeforeground="#ffffff", relief="flat",
                         font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_prev.pack(side="left", padx=(6, 0))
    web_only[:] = [(webgrp, {"side": "left", "before": btn_scr}),
                   (btn_prev, {"side": "left", "padx": (6, 0), "after": btn_scr})]
    paint_topic()
    btn_comp = tk.Button(actionbar, text="生成配套页", command=lambda: on_companion(),
                         bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                         activeforeground="#ffffff", relief="flat",
                         font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_comp.pack(side="left", padx=(6, 0))
    lbl_assets = tk.Label(actionbar, text="本地素材：自动扫描", bg="#14161a", fg="#5f6368",
                          font=("Microsoft YaHei", 8), anchor="e")
    lbl_assets.pack(side="right", padx=(0, 10))

    def paint_auto():
        on = bool(state.get("auto_replace"))
        btn_auto.config(text="自动替换：开" if on else "自动替换：关",
                        bg="#2e6b4f" if on else "#1f2430",
                        fg="#ffffff" if on else "#9aa0a6")

    def toggle_auto():
        state["auto_replace"] = not bool(state.get("auto_replace"))
        cfg["auto_replace"] = state["auto_replace"]
        save_cfg(cfg)
        paint_auto()
        if state["auto_replace"]:
            lbl_status.config(text="自动替换已开启：生成后直接替换当前文件注释下面的内容（先备份，可撤销）", fg="#7aa56c")
        else:
            lbl_status.config(text="自动替换已关闭：生成后需要点「回写到文件」才落地", fg="#9aa0a6")

    btn_auto = tk.Button(actionbar, text="自动替换：开", command=toggle_auto,
                         bg="#2e6b4f", fg="#ffffff", activebackground="#3a7c5d",
                         activeforeground="#ffffff", relief="flat",
                         font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_auto.pack(side="right", padx=(0, 6))
    paint_auto()
    paint_topic()

    # ---- 漏项 → 附加要求 → 重新生成 → 回写/撤销 ----
    # greedy 解码下同一份题面重跑必然得到同一份代码, 所以「重试」没有意义; 想换个结果就得改题面。
    # 附加要求就是不用切回编辑器改注释的那条捷径: 漏项点一下变成写法, 拼在题面后面重新生成。
    def build_skel():
        """按分派清单在页面同目录建 style.css / app.js：内容就是分派给它的题面条目（注释形式）。
        已存在的文件一律跳过，不覆盖。"""
        path = cfg.get("watch_file", "")
        if not path or not os.path.isfile(path):
            lbl_status.config(text="先绑定一个 .html 文件", fg="#e8a04c")
            return
        plan = state.get("plan") or {}
        if not plan:
            lbl_status.config(text="还没有分派清单：先用「外链分文件」生成一次 HTML", fg="#e8a04c")
            return
        eol = "\r\n" if "\r\n" in (state.get("last_code") or "") else "\n"
        made, skip = make_skeletons(os.path.dirname(path), plan, os.path.basename(path), eol)
        log_err("建骨架 %s：新建 %s，跳过 %s" % (os.path.dirname(path), made or "无", skip or "无"))
        if made:
            lbl_status.config(text="已建 " + "、".join(made)
                              + "；双击浮窗标题栏选它，改注释保存即出码"
                              + ("（已存在没动：" + "、".join(skip) + "）" if skip else ""), fg="#7aa56c")
        else:
            lbl_status.config(text="没建新文件（已存在：" + "、".join(skip)
                              + "）——直接双击标题栏选它们即可", fg="#e8a04c")

    def show_plan(plan):
        state["plan"] = dict(plan or {})
        if not state["plan"]:
            if planrow.winfo_manager() == "pack":
                planrow.pack_forget()
            return

        def nums(items):
            return "、".join(str(i).split(".", 1)[0] for i in items)
        lbl_plan.config(text="下一步分次生成：" + "；".join(
            k + " ← 第 " + nums(v) + " 条" for k, v in state["plan"].items()))
        anchor = missrow if missrow.winfo_manager() == "pack" else lbl_status
        if planrow.winfo_manager() != "pack":
            planrow.pack(fill="x", padx=10, after=anchor)

    def show_refs(refs):
        state["refs"] = list(refs or [])
        if not state["refs"]:
            if refsrow.winfo_manager() == "pack":
                refsrow.pack_forget()
            return
        by = {}
        for h in state["refs"]:
            by.setdefault(str(h.get("source") or "其他"), []).append(h)
        bits = [SRC_NAME.get(k, k) + " " + str(len(v)) + " 条（"
                + "、".join(str(x.get("title") or x.get("id"))[:10] for x in v) + "）"
                for k, v in by.items()]
        lbl_refs.config(text="引用: " + " · ".join(bits) + "  点击查看")
        if refsrow.winfo_manager() != "pack":
            refsrow.pack(fill="x", padx=10, after=lbl_status)

    def popup_refs(event=None):
        top = tk.Toplevel(win)
        top.title("本轮引用")
        top.attributes("-topmost", True)
        top.configure(bg="#14161a")
        box = tk.Text(top, width=84, height=24, bg="#14161a", fg="#c9d1d9",
                      font=("Consolas", 10), wrap="word", bd=0, padx=10, pady=8,
                      selectbackground="#3a4048", selectforeground="#ffffff")
        box.pack(fill="both", expand=True)
        box.insert("1.0", format_refs(state["refs"]))
        box.configure(state="disabled")
        tk.Button(top, text="关闭 (Esc)", command=top.destroy, bg="#1f2430", fg="#c9d1d9",
                  activebackground="#2a3140", relief="flat", font=("Microsoft YaHei", 9),
                  padx=10, pady=4).pack(fill="x")
        top.bind("<Escape>", lambda e: top.destroy())

    lbl_refs.bind("<Button-1>", popup_refs)

    def show_misses(misses, adds):
        state["misses"], state["adds"] = list(misses or []), dict(adds or {})
        if not state["misses"]:
            if missrow.winfo_manager() == "pack":
                missrow.pack_forget()
            return
        lbl_miss.config(text="题面这几条没看到：" + "、".join(state["misses"]))
        if missrow.winfo_manager() != "pack":
            missrow.pack(fill="x", padx=10, after=lbl_status)

    def add_misses():
        adds = state.get("adds") or {}
        lines = [adds[m] for m in (state.get("misses") or []) if adds.get(m)]
        if not lines:
            lbl_status.config(text="这一轮没有可补的漏项", fg="#e8a04c")
            return
        cur = req_box.get("1.0", "end").strip()
        new = [x for x in lines if x not in cur]
        if not new:
            lbl_status.config(text="这些写法已经在附加要求里了，点「生成」重跑", fg="#e8a04c")
            return
        req_box.insert("end", ("\n" if cur else "") + "\n".join(new))
        lbl_status.config(text="已把 %d 条写法加进附加要求，点「生成」重跑" % len(new), fg="#7aa56c")

    def manual_generate():
        if state["generating"]:
            lbl_status.config(text="正在生成中，先点「取消」或等它跑完", fg="#e8a04c")
            return
        request = req_box.get("1.0", "end").strip()
        if is_question(request):
            return manual_qa()
        if not state["topic"] or is_question(state["topic"]):
            if request:
                state["extra"] = ""
                threading.Thread(target=worker, args=(request,), kwargs={"write": False}, daemon=True).start()
                return
            lbl_status.config(text="请在输入框写生成要求，或在文件开头写题面注释", fg="#e8a04c")
            return
        state["extra"] = req_box.get("1.0", "end").strip()
        trigger(state["topic"], write=False, force=True)

    def manual_qa():
        if state["generating"]:
            lbl_status.config(text="正在生成中，先点「取消」或等它跑完", fg="#e8a04c")
            return
        question = req_box.get("1.0", "end-1c").strip()
        if not question:
            lbl_status.config(text="请在输入框写问题，例如：？例如这道题哪里有问题？", fg="#e8a04c")
            req_box.focus_set()
            return
        # 点击问答按钮本身也会启用问答。输入框保留用户熟悉的「？问题」命令写法。
        if question[:1] not in ("？", "?"):
            question = "？" + question
        domain, question = parse_qa_command(question)
        if not question:
            lbl_status.config(text="问号后面还要写具体问题", fg="#e8a04c")
            return
        state["extra"] = ""
        topic = "？" + ((domain + "：") if domain != "综合" else "") + question
        lbl_status.config(text="正在进行" + domain + "问答…", fg="#e8a04c")
        threading.Thread(target=worker, args=(topic, "qa"), kwargs={"write": False}, daemon=True).start()

    def manual_write():
        code, topic = state.get("last_code") or "", state.get("last_topic") or ""
        if not code:
            lbl_status.config(text="还没有生成结果，先生成一次", fg="#e8a04c")
            return
        if state.get("last_mode") == "qa":
            lbl_status.config(text="问答的答案不回写文件（要出码就把题面开头的 ？ 去掉）", fg="#e8a04c")
            return
        st = write_back_watched(topic, code, force=bool(state.get("auto_topic")))
        lbl_status.config(text=st, fg="#7aa56c" if st.startswith("已回写") else "#e8a04c")

    def undo_write():
        path = cfg.get("watch_file", "")
        if not path or not os.path.isfile(path):
            lbl_status.config(text="未绑定文件，没什么可撤销的", fg="#e8a04c")
            return
        full = os.path.abspath(path)
        rows = _load_index()
        mine = [r for r in rows
                if os.path.normcase(str(r["path"])) == os.path.normcase(full)
                and not str(r.get("tag", "")).startswith("撤销前")]
        if mine:
            pick = mine[-1]
        else:
            # 老备份没进索引：退回按文件名找（只影响同一台机器上早期的备份）
            base = "-" + os.path.basename(path)
            cands = sorted(f for f in os.listdir(BACKUP_DIR)
                           if f.endswith(base) and f != "index.json") if os.path.isdir(BACKUP_DIR) else []
            if not cands:
                lbl_status.config(text="没找到 " + os.path.basename(path) + " 的回写备份", fg="#e8a04c")
                return
            pick = {"name": cands[-1]}
            rows = []
        try:
            with open(os.path.join(BACKUP_DIR, pick["name"]), "rb") as f:
                old = f.read()
        except Exception as e:
            lbl_status.config(text="读备份失败：" + str(e)[:60], fg="#e07b6c")
            return
        backup_file(path, tag="撤销前-", record=False)   # 留一手，但不进索引：再点一次是继续往前撤
        with open(path, "wb") as f:
            f.write(old)
        if rows:
            _save_index([r for r in rows if r is not pick])
        state["mtime"] = os.path.getmtime(path)
        state["last_code"] = ""
        log_err("撤销回写 %s ← %s" % (os.path.basename(path), pick["name"]))
        t, note, lang, head_end, raw = extract_topic(path)
        set_topic_info(t, note, lang, raw)
        show_result(read_source(path), "已撤销到 " + pick["name"] + "（再点一次继续往前撤）", "#7aa56c")

    def on_cancel():
        if not state["generating"]:
            lbl_status.config(text="当前没有正在运行的任务", fg="#9aa0a6")
            return
        state["cancel"] = True
        btn_cancel.config(state="disabled")
        threading.Thread(target=cancel_generate, daemon=True).start()
        lbl_status.config(text="正在取消…", fg="#e8a04c")

    def open_preview():
        path = cfg.get("watch_file", "")
        lbl_status.config(text="正在准备预览（把本地图片送进预览副本）…", fg="#e8a04c")

        def work():
            n = 0
            if path and os.path.isfile(path) and state.get("last_mode") != "qa":
                try:
                    n, _ = upload_preview_assets(path)
                except Exception:
                    n = 0
            webbrowser.open(SERVER + "/preview")
            msg = "已在浏览器打开预览"
            if n:
                msg += "（已带 %d 张本地图片）" % n
            msg += "：之后每次生成 2 秒内自动刷新，不用手按 F5"

            def done():
                lbl_status.config(text=msg, fg="#7aa56c")
            post(done)
        threading.Thread(target=work, daemon=True).start()

    def on_companion():
        if state["generating"]:
            lbl_status.config(text="正在生成中，稍后再生成配套页", fg="#e8a04c")
            return
        path = cfg.get("watch_file", "")
        if os.path.basename(path).lower() == "model.html":
            lbl_status.config(text="正在根据当前题面生成配套首页 index.html…", fg="#e8a04c")
        else:
            lbl_status.config(text="正在根据当前题面生成配套 Vue 3 页面 model.html…", fg="#e8a04c")

        def work():
            msg, ok = make_companion_page(path)

            def done():
                lbl_status.config(text=msg, fg="#7aa56c" if ok else "#e8a04c")
            post(done)
        threading.Thread(target=work, daemon=True).start()

    def show_stream(text):
        """流式生成期间把模型原文实时铺进结果框(节流后调用), 收尾再换成后处理过的整份代码"""
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        txt.insert("1.0", text)
        txt.see("end")
        txt.configure(state="disabled")

    def current_code():
        """检查/重写的取材：优先读绑定文件的盘上现值，没绑定文件就退回上次生成结果"""
        watch = cfg.get("watch_file", "")
        if watch and os.path.isfile(watch):
            full = read_source(watch)
            topic, note, lang, head_end, raw = parse_topic(full, os.path.splitext(watch)[1].lower())
            body = "\n".join(full.splitlines()[head_end:])
            mode = lang if lang in ("c", "css", "js") else MODE_BY_STYLE.get(state["style"], "web")
            return topic, mode, body, os.path.getmtime(watch), watch
        if state.get("last_code") and state.get("last_mode") not in ("", "qa"):
            return (state.get("last_topic") or "", state["last_mode"], state["last_code"],
                    state.get("mtime"), "")
        return "", "", "", None, ""

    def changed_lines(old, new):
        sm = difflib.SequenceMatcher(None, old.splitlines(), new.splitlines())
        return [(j1 + 1, j2) for tag, i1, i2, j1, j2 in sm.get_opcodes()
                if tag != "equal" and j2 > j1]

    def mark_changed(ranges):
        txt.tag_remove("chg", "1.0", "end")
        for j1, j2 in ranges:
            txt.tag_add("chg", "%d.0" % j1, "%d.end" % j2)

    def wait_server():
        """检查/重写线程共用的后端拉起；起不来就抛 RuntimeError"""
        ok, st = server_up()
        if not ok:
            try_start_server()
            for _ in range(20):
                time.sleep(1.5)
                ok, st = server_up()
                if ok:
                    break
        if not ok:
            raise RuntimeError("后端启动失败，请手动运行 启动.bat")

    def manual_check():
        if state["generating"]:
            lbl_status.config(text="正在生成中，先点「取消」或等它跑完", fg="#e8a04c")
            return
        topic, mode, code, mt, path = current_code()
        if not code.strip():
            lbl_status.config(text="没有可检查的代码（先绑定文件，或先生成一次）", fg="#e8a04c")
            return
        if is_question(topic):
            lbl_status.config(text="问答的答案没法做编译/题面检查", fg="#e8a04c")
            return
        src = ("当前文件 " + os.path.basename(path)) if path else "上次生成结果"
        if not topic:
            src += " · 没找到题面，只查编译/语法"
        lbl_status.config(text="正在检查（%s）…" % src, fg="#e8a04c")

        def run():
            try:
                wait_server()
                watch = cfg.get("watch_file", "")
                d = call_check(mode, topic, code,
                               files=sibling_files(watch) if mode not in ("c", "qa") else None,
                               names=sibling_names(watch) if mode not in ("c", "qa") else None,
                               base_dir=os.path.dirname(os.path.abspath(watch)) if watch else "",
                               refs=state["refs_on"])
            except Exception as e:
                post(lambda: lbl_status.config(text="检查失败：" + str(e)[:70], fg="#e07b6c"))
                return

            def done():
                show_misses(d["misses"], d["adds"])
                show_plan(d.get("plan") or {})
                tail = ""
                rs = (d.get("run") or {}).get("state") or ""
                if rs == "ok":
                    tail = " · 运行输出不符" if d["run"].get("match") is False else " · 已运行通过"
                elif rs == "timeout":
                    tail = " · 运行没跑完"
                elif rs in ("crash", "fail"):
                    tail = " · 运行崩了" if rs == "crash" else " · 退出码非0"
                n = len(d["misses"])
                lbl_status.config(text=("检查通过（%s）：编译/语法都没问题%s" % (src, tail)) if n == 0
                                  else ("发现 %d 条问题（%s）%s" % (n, src, tail)),
                                  fg="#7aa56c" if n == 0 else "#e8a04c")
            post(done)
        threading.Thread(target=run, daemon=True).start()

    def manual_rewrite():
        if state["generating"]:
            lbl_status.config(text="正在生成中，先点「取消」或等它跑完", fg="#e8a04c")
            return
        topic, mode, code, mt, path = current_code()
        if not code.strip():
            lbl_status.config(text="没有可重写的代码（先绑定文件，或先生成一次）", fg="#e8a04c")
            return
        if is_question(topic):
            lbl_status.config(text="问答的答案没法按片段重写", fg="#e8a04c")
            return
        try:
            target, src = txt.get("sel.first", "sel.last"), "代码框选区"
        except tk.TclError:
            try:
                target, src = win.clipboard_get(), "剪贴板"
            except Exception:
                lbl_status.config(text="先在代码框里选中要重写的片段（或先复制一段代码）", fg="#e8a04c")
                return
        target = target.replace("\r\n", "\n")
        if not target.strip():
            lbl_status.config(text="选中的内容是空的，先选中要重写的片段", fg="#e8a04c")
            return
        cnt = code.count(target)
        if cnt != 1:
            stripped = target.strip()
            if stripped and code.count(stripped) == 1:
                target = stripped
            else:
                lbl_status.config(text=("选中的片段在代码里找不到（文件改过？重新选中一次）" if cnt == 0
                                        else "选中的片段在代码里出现 %d 次，选长一点让它唯一" % cnt),
                                  fg="#e8a04c")
                return
        instruction = req_box.get("1.0", "end").strip()
        state["extra"] = instruction
        lbl_status.config(text="正在重写选中片段（%s），约 5-20 秒…" % src, fg="#e8a04c")

        def run():
            try:
                wait_server()
                watch = cfg.get("watch_file", "")
                d = call_rewrite(mode, topic, code, target, instruction,
                                 files=sibling_files(watch) if mode not in ("c", "qa") else None,
                                 names=sibling_names(watch) if mode not in ("c", "qa") else None,
                                 base_dir=os.path.dirname(os.path.abspath(watch)) if watch else "",
                                 refs=state["refs_on"])
            except Busy:
                post(lambda: lbl_status.config(text="后端在忙（上一条还在生成），稍后再试", fg="#e8a04c"))
                return
            except Exception as e:
                post(lambda: lbl_status.config(text="重写失败：" + str(e)[:70], fg="#e07b6c"))
                return

            def done():
                state["mtime"] = mt   # 用读取时的 mtime 做回写守卫：文件被外部改过就落不了地
                state["last_code"], state["last_topic"], state["last_mode"] = d["code"], topic, mode
                if d.get("scope") == "full":
                    nchg = sum(j2 - j1 + 1 for j1, j2 in changed_lines(code, d["code"]))
                    bits = ["整份重出，改动 %d 行" % nchg]
                else:
                    bits = ["替换 %d 字 → %d 字" % (len(target), len(d["replacement"]))]
                if d.get("retried"):
                    bits.append("编译报错自动补了一轮")
                tail = (" · %d 条漏项" % len(d["misses"])) if d["misses"] else " · 无漏项"
                if (d.get("compile") or {}).get("state") == "error":
                    tail += " · 编译不过"
                show_result(d["code"], "已重写选中（%s）：%s%s · 点「回写到文件」落地"
                            % (src, "，".join(bits), tail),
                            "#7aa56c" if not d["misses"] else "#e8a04c")
                mark_changed(changed_lines(code, d["code"]))
                show_misses(d["misses"], d["adds"])
                show_plan(d.get("plan") or {})
            post(done)
        threading.Thread(target=run, daemon=True).start()

    # 按钮要在会撑满的控件之前 pack, 否则剩余空间被吃掉、按钮被挤没; 漏项行的按钮用 before 插到前面
    btn_addmiss = tk.Button(missrow, text="把写法补进附加要求", command=add_misses,
                            bg="#3a2f1c", fg="#e8a04c", activebackground="#4a3d24",
                            activeforeground="#ffd08a", relief="flat",
                            font=("Microsoft YaHei", 9), padx=6, cursor="hand2")
    btn_addmiss.pack(side="right", padx=(6, 0), before=lbl_miss)
    lbl_miss.bind("<Button-1>", lambda e: add_misses())

    reqrow = tk.Frame(win, bg="#14161a")
    reqrow.pack(fill="x", padx=10, pady=(4, 0))
    tk.Label(reqrow, text="要求/提问:", bg="#14161a", fg="#9aa0a6",
             font=("Microsoft YaHei", 9)).pack(side="left")
    reqbtns = tk.Frame(reqrow, bg="#14161a")
    reqbtns.pack(side="right")
    btn_go = tk.Button(reqbtns, text="生成", command=manual_generate,
                       bg="#2f4a7a", fg="#ffffff", activebackground="#3d6fb5",
                       activeforeground="#ffffff", relief="flat",
                       font=("Microsoft YaHei", 9, "bold"), padx=10, cursor="hand2")
    btn_go.pack(side="right")
    btn_qa = tk.Button(reqbtns, text="问答", command=manual_qa,
                       bg="#287a68", fg="#ffffff", activebackground="#35917c",
                       activeforeground="#ffffff", relief="flat",
                       font=("Microsoft YaHei", 9, "bold"), padx=8, cursor="hand2")
    btn_qa.pack(side="right", padx=(0, 4))
    def open_c_repair():
        if state.get("generating"):
            lbl_status.config(text="请等当前生成完成后再改错", fg="#e8a04c")
            return
        raw = req_box.get("1.0", "end-1c").strip()
        path = cfg.get("watch_file") or ""
        source = raw
        fence = chr(96) * 3
        fenced = re.search(re.escape(fence) + r"(?:c|cpp)?\s*\n?(.*?)" +
                           re.escape(fence), raw, re.I | re.S)
        if fenced:
            source = fenced.group(1).strip()
        else:
            lines = raw.splitlines()
            code_start = next((i for i, line in enumerate(lines)
                               if re.match(r"^\s*(#\s*include\b|#\s*define\b|"
                                           r"(?:int|void|char|float|double|long|short|struct)\b.*[;{])",
                                           line)), None)
            if code_start is not None:
                source = "\n".join(lines[code_start:]).strip()
        if not source and path.lower().endswith((".c", ".cpp")) and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8-sig", errors="replace") as fp:
                    source = fp.read()
            except OSError as e:
                lbl_status.config(text="读取 C 文件失败：" + str(e), fg="#e8a04c")
                return
        if not source:
            lbl_status.config(text="请在要求框粘贴 C 错误代码，或先绑定一个 C 文件", fg="#e8a04c")
            req_box.focus_set()
            return
        folder = os.path.dirname(path) if path else TOOL_DIR
        state["generating"] = True
        state["cancel"] = False
        btn_cancel.config(state="normal")
        lbl_status.config(text="正在检查 C 代码并调用本地 AI…", fg="#e8a04c")
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        txt.insert("1.0", "代码改错处理中，请稍候…")
        txt.configure(state="disabled")
        def repair_worker():
            try:
                from c_repair import repair
                fixed, summary, diagnostics = repair(
                    source, "", folder, "gcc", globals(),
                    lambda message: post(lambda message=message:
                        lbl_status.config(text=message, fg="#e8a04c")),
                    cancelled=lambda: state.get("cancel", False))
                if state.get("cancel"):
                    summary = "已取消代码改错，保留 GCC 自动修正版"
                result = fixed + ("\n\n/* GCC 检查信息 */\n" + diagnostics
                                  if diagnostics.strip() else "")
                post(lambda: show_result(result, summary, "#7ec8a0" if "通过" in summary else "#e8a04c"))
            except Exception as e:
                message = str(e)[:240]
                post(lambda message=message:
                     show_result("", "代码改错失败：" + message, "#e8a04c"))
            finally:
                state["generating"] = False
                state["gen_t0"] = None
                post(lambda: btn_cancel.config(state="disabled"))
        threading.Thread(target=repair_worker, daemon=True).start()
    btn_repair = tk.Button(reqbtns, text="代码改错", command=open_c_repair,
                           bg="#126e62", fg="white", activebackground="#168675",
                           activeforeground="white", relief="flat",
                           font=("Microsoft YaHei", 9, "bold"), padx=8, cursor="hand2")
    btn_repair.pack(side="right", padx=4)
    btn_cancel = tk.Button(reqbtns, text="取消", command=on_cancel,
                           bg="#5a2b2b", fg="#ffd9d4", activebackground="#7a3d3d",
                           activeforeground="#ffffff", relief="flat",
                           font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_cancel.pack(side="right", padx=4)
    btn_cancel.config(state="disabled")
    req_box = tk.Text(reqrow, height=2, bg="#1b1e24", fg="#c9d1d9", insertbackground="#c9d1d9",
                      font=("Consolas", 10), wrap="word", bd=0, padx=6, pady=3,
                      selectbackground="#3a4048")
    req_box.pack(side="left", fill="x", expand=True, padx=(6, 6))
    req_box.bind("<MouseWheel>", lambda e: req_box.yview_scroll(-int(e.delta / 120), "units"))

    actrow = tk.Frame(win, bg="#14161a")
    actrow.pack(fill="x", padx=10, pady=(3, 0))
    btn_undo = tk.Button(actrow, text="撤销上次回写", command=undo_write,
                         bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                         activeforeground="#ffffff", relief="flat",
                         font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_undo.pack(side="right")
    btn_write = tk.Button(actrow, text="回写到文件", command=manual_write,
                          bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                          activeforeground="#ffffff", relief="flat",
                          font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_write.pack(side="right", padx=(0, 6))

    def paint_refs():
        on = state["refs_on"]
        btn_refs.config(text="题库参考: 开" if on else "题库参考: 关",
                        bg="#1f2430" if on else "#3a2f1c",
                        fg="#c9d1d9" if on else "#e8a04c",
                        activebackground="#2a3140" if on else "#4a3d24",
                        activeforeground="#ffffff" if on else "#ffd08a")

    def toggle_refs():
        state["refs_on"] = not state["refs_on"]
        cfg["refs_on"] = state["refs_on"]
        save_cfg(cfg)
        paint_refs()
        lbl_status.config(text=("题库参考已关闭：出码不再注入题库示例（问答的知识库不受影响）"
                                if not state["refs_on"] else
                                "题库参考已开启：出码时按命中注入相近题型"),
                          fg="#e8a04c" if not state["refs_on"] else "#9aa0a6")

    btn_refs = tk.Button(actrow, text="题库参考: 开", command=toggle_refs,
                         bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                         activeforeground="#ffffff", relief="flat",
                         font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_refs.pack(side="right", padx=(0, 6))
    paint_refs()
    btn_rewrite = tk.Button(actrow, text="重写选中", command=manual_rewrite,
                            bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                            activeforeground="#ffffff", relief="flat",
                            font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_rewrite.pack(side="right", padx=(0, 6), before=btn_refs)
    btn_check = tk.Button(actrow, text="检查代码", command=manual_check,
                          bg="#1f2430", fg="#c9d1d9", activebackground="#2a3140",
                          activeforeground="#ffffff", relief="flat",
                          font=("Microsoft YaHei", 9), padx=8, cursor="hand2")
    btn_check.pack(side="right", padx=(0, 6), before=btn_rewrite)
    tk.Label(actrow, text="改完只展示，点「回写到文件」才落地", bg="#14161a", fg="#5f6368",
             font=("Microsoft YaHei", 8), anchor="w").pack(side="left", fill="x", expand=True)

    txtwrap = tk.Frame(win, bg="#14161a")
    txtwrap.pack(fill="both", expand=True, padx=6, pady=(2, 8))
    txt = tk.Text(txtwrap, bg="#14161a", fg="#b8bcc2", insertbackground="#b8bcc2",
                  font=mono, wrap="none", bd=0, padx=10, pady=6, state="disabled",
                  selectbackground="#3a4048")
    vbar = tk.Scrollbar(txtwrap, orient="vertical", command=txt.yview, bg="#14161a",
                        troughcolor="#14161a", width=10)
    hbar = tk.Scrollbar(txtwrap, orient="horizontal", command=txt.xview, bg="#14161a",
                        troughcolor="#14161a", width=10)
    txt.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
    vbar.pack(side="right", fill="y")
    hbar.pack(side="bottom", fill="x")
    txt.pack(fill="both", expand=True)
    txt.tag_configure("chg", background="#2a3a20", foreground="#d8e8c8")

    def readonly(event=None):
        return "break"

    txt.bind("<Key>", readonly)
    txt.bind("<Control-c>", lambda e: None)
    txt.bind("<Control-a>", lambda e: (txt.tag_add("sel", "1.0", "end"), "break")[1])

    def show_result(text, status, status_color):
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        txt.insert("1.0", text)
        txt.configure(state="disabled")
        lbl_status.config(text=status, fg=status_color)

    def pick_file(event=None):
        from tkinter import filedialog
        p = filedialog.askopenfilename(
            title="选择要监听的 .c / .cpp / .html / .css / .js 文件",
            filetypes=[("C/C++ 源文件", "*.c *.cpp"), ("网页文件", "*.html *.htm"),
                       ("样式表", "*.css"), ("脚本", "*.js *.mjs"), ("所有文件", "*.*")])
        if p:
            cfg["watch_file"] = p
            save_cfg(cfg)
            state["mtime"] = None
            state["asset_sig"] = None
            state["asset_sig_file"] = ""
            poll_file(force=True, write=False)

    head.bind("<Double-Button-1>", pick_file)
    lbl_file.bind("<Double-Button-1>", pick_file)
    lbl_key.bind("<Double-Button-1>", pick_file)

    def set_topic_info(topic, note, lang, raw=""):
        state["lang"] = lang
        topic_fit["qa"] = is_question(topic)
        if note:
            state["topic"] = ""
            state["extra"] = ""
            show_result("", note, "#e8a04c")
        lbl_file.config(text=os.path.basename(cfg["watch_file"]) if cfg["watch_file"] else "未绑定文件")
        show_topic(raw, note, lang)

    q = queue.Queue()

    def post(fn):
        """worker 线程禁止直接碰 tkinter 控件（非线程安全，会无声崩溃），一律投递到主线程"""
        q.put(fn)

    def worker(topic, force_mode=None, write=True, mockup=None, preview_only=False):
        state["generating"] = True
        state["cancel"] = False
        state["stream_n"] = 0
        mode = force_mode
        if mode is None:
            lang = state["lang"]
            if lang in ("c", "css", "js"):
                mode = lang
            else:
                mode = MODE_BY_STYLE.get(state["style"], "web")
        qa_domain = "综合"
        if is_question(topic):        # ？开头就是提问, 优先级高于文件类型和网页风格
            mode, write = "qa", False
            qa_domain, topic = parse_qa_command(topic, qa_domain)
            topic = "【问答领域：" + qa_domain + "】\n" + topic
        state["last_mode"] = mode
        style = state["style"] if (mode.startswith("web") or mode in ("site", "vuedemo")) else None
        is_html = mode.startswith("web") or mode in ("site", "vuedemo")
        is_qa = mode == "qa"
        extra = "" if is_qa else (state.get("extra") or "").strip()
        sent = topic + "\n\n追加要求（必须做到）：\n" + extra if extra else topic
        if is_html and style == "vue":
            sent += """

按Vue 2离线页面模式实现题面要求。页面内容、标题、文字和数据必须取自本次题面；题目没给出的内容不要编造，也不要使用固定示例资料。使用本地 ./assets/vue-2.7.16.min.js，禁止CDN和网络资源；在#app内用new Vue初始化。遵循题目实际要求演示双大括号、v-bind、v-on、v-if、v-show等指令，若题面未要求某项，不要擅自增加。保持HTML结构完整并提供必要的中文说明。
"""
        elif is_html and style == "vue3":
            sent += """

按 Vue 3 离线页面模式实现题面要求。页面内容、标题、文字和数据必须取自本次题面；题目没给出的内容不要编造，也不要使用固定示例资料。使用本地 ./assets/vue3.js（<script src="./assets/vue3.js"></script>），禁止CDN和网络资源；在 <div id="app"> 上用 Vue.createApp({ data(){...}, computed:{...}, watch:{...} }).mount('#app') 初始化。按题目实际要求演示双大括号、v-bind、v-on、v-if、v-show、v-for、计算属性和监听器；不要使用 Vue 2 的 new Vue，也不要写 onclick。保持 HTML 结构完整。
"""
        auto_replace = bool(state.get("auto_replace")) and not is_qa
        if extra and write and not auto_replace:
            write = False     # 附加要求只存在浮窗里、没进文件注释, 这轮结果不自动落地
        if auto_replace:
            write = True      # 自动替换：首次打开、切风格、首次生成也直接落地（写前备份，可撤销）
        if preview_only:
            write = False     # 仅切换风格预览时只展示，不覆盖当前文件
        acc = {"s": "", "t": 0.0}

        def on_piece(piece):
            if piece.startswith("\n\n<!-- 上一版漏了几条，后端自动按漏项补做第二轮 -->"):
                acc["s"] = ""
                post(lambda: show_stream("正在根据检查结果自动修正…"))
                return True
            acc["s"] += piece
            state["stream_n"] = len(acc["s"])
            now = time.time()
            if now - acc["t"] >= 0.15:      # 节流: 每秒最多刷 6~7 次, 别把主线程消息队列灌满
                acc["t"] = now
                snap = acc["s"]
                post(lambda: show_stream(snap))
            return True

        try:
            template_mode = mode in ("site", "vuedemo")
            ok, st = server_up(require_ready=not template_mode)
            if not ok:
                post(lambda: lbl_status.config(text="后端未就绪（" + st + "），正在尝试启动…", fg="#e8a04c"))
                if st == "error":
                    ask_reload()
                try_start_server()
                for _ in range(40):
                    time.sleep(1.5)
                    ok, st = server_up(require_ready=not template_mode)
                    if ok:
                        break
                if not ok:
                    raise RuntimeError("后端启动失败，请手动运行 启动.bat")
            base = ("AI 回答中…（约 5-20 秒）" if is_qa else
                    "Vue 3 演示模板生成中…" if mode == "vuedemo" else
                    "企业模板·多行业生成中…" if mode == "site" else
                    "AI 生成中…（约 10-30 秒）" if not is_html
                    else "AI 生成中…（网页约 15-40 秒）")
            state["wait_base"] = base + " · 已用"
            state["gen_t0"] = time.time()
            post(lambda: (show_result("", base, "#e8a04c"), show_misses([], {}), show_plan({}),
                          show_refs({}), btn_cancel.config(state="normal")))
            tag = backend_tag()
            watch = cfg.get("watch_file", "")
            sib = sibling_files(watch) if mode not in ("c", "qa") else None
            sib_names = sibling_names(watch) if mode not in ("c", "qa") else None
            base_dir = os.path.dirname(os.path.abspath(watch)) if watch and mode not in ("c", "qa") else ""
            assets = (scan_assets(cfg.get("watch_file", ""))
                      if (is_html or mode in ("css", "js")) else [])
            an = len(assets)
            post(lambda n=an: lbl_assets.config(
                text=("本地素材：%d 张" % n) if n else "本地素材：未发现图片",
                fg="#7fa8c9" if n else "#5f6368"))
            queued = 0
            while True:
                try:
                    code, lat, cut, misses, adds, plan, retry, refs = call_generate(
                        sent, mode, style, on_piece, sib, sib_names, base_dir, mockup,
                        watched_body(watch) if mode == "c" else None, refs=state["refs_on"],
                        assets=assets)
                    break
                except Busy:
                    # 后端一次只跑一条(评测脚本/另一个浮窗占着), 排队等而不是直接报 503
                    queued += 1
                    if queued > 3 or state["cancel"]:
                        raise
                    state["wait_base"] = "后端在忙（上一条还在生成），排队 %d/3 · 已用" % queued
                    time.sleep(20)
            state["last_code"], state["last_topic"] = code, topic
            if state["cancel"]:
                wb = "已取消，未回写"
            elif cut:
                wb = "生成结果太长被截断，没回写" if write else ""
            else:
                wb = write_back_watched(topic, code, force=auto_replace) if write else ""
            auto_comp = ""
            # 题面同时要求 model.html / Vue 时，一次生成把配套 Vue 页也做出来
            if mode == "site" and is_html:
                auto_comp = auto_make_model_if_needed(topic, wb, cfg.get("watch_file", ""))
                if auto_comp.startswith("已按题面"):
                    try:
                        state["mtime"] = os.path.getmtime(cfg.get("watch_file", ""))
                    except OSError:
                        pass
            tail = (" · 问答模式" if is_qa else
                    " · Vue 3 演示模板（示例数据可改）" if mode == "vuedemo" else
                    " · 企业模板·多行业（文案为示例，可继续改）" if mode == "site" else
                    " · 下载即 GBK" if not is_html
                    else " · " + STYLE_NAME.get(state["style"], "HTML+CSS"))
            rn = len(refs or [])
            if rn:
                tail += " · 引用 %d 条" % rn
            if not is_qa and not state["refs_on"]:
                tail += " · 题库参考已关"
            if LAST_FORM in ("fill", "fix"):
                tail += " · 题型:" + ("填空" if LAST_FORM == "fill" else "改错")
            rs = LAST_RUN.get("state") or ""
            if rs == "ok":
                tail += " · 运行输出不符" if LAST_RUN.get("match") is False else " · 已运行通过"
            elif rs == "timeout":
                tail += " · 运行没跑完"
            elif rs in ("crash", "fail"):
                tail += " · 运行崩了" if rs == "crash" else " · 退出码非0"
            head = ("AI 回答 · 小模型常识有限，别当权威" if is_qa
                    else "Vue 3 演示模板 · 离线结构化生成 · " if mode == "vuedemo"
                    else "企业模板·多行业 · 离线结构化生成 · " if mode == "site"
                    else "AI 生成(" + tag + ") · 需人工核验 · " if tag
                    else "AI 生成 · 需人工核验 · ")
            done_status = head + str(lat) + "s · " + time.strftime("%H:%M:%S") + tail
            if assembler is not None and mode in ("web_plain", "web_split") and assembler.detect(sent):
                done_status += " · 注意：这道题拼装器不接管，走的是模型"
            if LAST_MODEL == "效果图版式拼装":
                done_status += " · 按截图里的效果图版式拼装"
            if extra:
                done_status += " · 用了附加要求"
            if retry.get("took") == 2:
                done_status += " · 漏项自动补了一轮"
            elif retry:
                done_status += " · 补做一轮反而更差，取第一轮"
            if wb:
                done_status += " · " + wb
            if auto_comp:
                done_status += " · " + auto_comp
            color = "#e8a04c" if (misses or state["cancel"]) else "#7aa56c"
            def painted():
                show_result(code, done_status, color)
                # 出码成功就说明后端是好的，把之前残留的「启动失败·重试」清掉
                if btn_srv.cget("text") != "后端就绪":
                    btn_srv.config(text="后端就绪", state="disabled")
            post(painted)
            post(lambda: show_misses(misses, adds))
            post(lambda: show_plan(plan))
            post(lambda: show_refs(refs))
        except Exception as e:
            cancelled = state["cancel"]
            partial = acc["s"].rstrip()
            msg = "已取消，以下为已生成的部分代码（未回写，请先复制保存）" if cancelled else "生成失败：" + str(e)[:160]
            if partial:
                msg += " · 已保留 %d 字符的未完成结果" % len(partial)
            else:
                partial = "本次未收到代码内容，原有结果已保留。\n请确认后端就绪后重新点击生成。"
            log_err("generation failed mode=%s chars=%d error=%r" % (mode, len(acc["s"]), e))
            post(lambda: show_result(partial, msg, "#e8a04c" if cancelled or acc["s"] else "#e07b6c"))
        finally:
            state["generating"] = False
            state["gen_t0"] = None
            post(lambda: btn_cancel.config(state="disabled"))
            if state["pending"] is not None:
                pending = state["pending"]
                state["pending"] = None
                ptopic, pwrite = pending[0], pending[1]
                ppreview = pending[2] if len(pending) > 2 else False
                root.after(0, lambda t=ptopic, w=pwrite, pv=ppreview:
                           trigger(t, write=w, preview_only=pv))

    def write_back_watched(topic, code, force=False):
        """只回写当前监听文件; 生成期间文件被改过(或注释变了)就不写, 免得覆盖用户刚做的东西"""
        path = cfg.get("watch_file", "")
        if not path or not os.path.isfile(path):
            log_err("回写跳过：未绑定文件或文件不存在")
            return "未绑定文件，没回写"
        if os.path.getmtime(path) != state["mtime"]:
            log_err("回写跳过：文件在生成期间被改过（mtime 不一致）")
            return "文件在生成期间被改过，没回写"
        t2, note2, lang2, head_end, _ = extract_topic(path)
        no_topic = not t2
        if no_topic and not (force and lang2 == "html" and note2):
            log_err("回写跳过：题面注释被改动或为空")
            return "注释在生成期间变了，没回写"
        if not no_topic and t2 != topic:
            log_err("回写跳过：题面注释内容与本次生成不一致")
            return "注释在生成期间变了，没回写"
        # 生成结果本身不完整(没 </html> / 结尾不是 })就不写, 免得把半个文件写进去
        if lang2 == "html":
            whole = bool(re.search(r"</\s*html\s*>", code, re.I))
        elif lang2 in ("css", "js"):
            whole = code.count("{") >= 1 and code.count("{") == code.count("}")
        else:
            whole = code.rstrip().endswith("}")
        if not whole:
            log_err("回写跳过：生成结果不完整")
            return "生成结果不完整（可能太长被截断），没回写"
        if (lang2 == "html" and os.path.basename(path).lower() == "index.html"
                and "Vue.createApp(" in code):
            log_err("回写跳过：Vue 演示页不能覆盖首页 index.html")
            return "Vue 演示页不覆盖首页 index.html；请绑定 model.html 或点「生成配套页」"
        rt = runtime_for_code(code) if lang2 == "html" else ""
        if rt:
            try:
                ensure_vue_runtime(path, rt)
            except OSError as e:
                return str(e) + "，HTML未回写"
        if no_topic:
            st = write_back_new_file(path, topic, lang2, code)
        else:
            st = write_back(path, head_end, lang2, code, force=force)
        if st.startswith("已回写"):
            state["mtime"] = os.path.getmtime(path)  # 自己写的, 不再触发监听
            state["auto_topic"] = False
            if lang2 == "html" and os.path.basename(path).lower() == "model.html":
                try:
                    ensure_index_links_model(os.path.join(os.path.dirname(path), "index.html"))
                except Exception:
                    pass
        return st

    def trigger(topic, write=True, force=False, preview_only=False):
        if state["generating"]:
            # 文件轮询可能重复通知同一道题。只把用户显式点击或不同的新题加入队列。
            if not force and topic == state["topic"]:
                return
            state["pending"] = (topic, write, preview_only)
            return
        state["topic"] = topic
        threading.Thread(target=worker, args=(topic,),
                         kwargs={"write": write, "preview_only": preview_only},
                         daemon=True).start()

    def poll_file(force=False, write=True):
        path = cfg.get("watch_file", "")
        if not path or not os.path.isfile(path):
            return
        sync_auto_style(path)
        try:
            mt = os.path.getmtime(path)
        except OSError:
            return
        if not force and state["mtime"] == mt:
            return
        state["mtime"] = mt
        topic, note, lang, head_end, raw = extract_topic(path)
        auto_topic = False
        if (note and lang == "html" and os.path.basename(path).lower() == "model.html"
                and not looks_like_vue_page(path)):
            # 名字叫 model.html、但既没有题面注释又不是 Vue 页（比如误被企业模板覆盖）：
            # 自动套用 Vue 演示模板并补上题面注释，免得用户卡在“写不出来 Vue 页”。
            topic = default_vue_topic(path)
            raw = "<!-- 题目：" + topic + " -->"
            note = ""
            auto_topic = True
            log_err("model.html 无题面注释，自动套用默认 Vue 演示题面")
        state["auto_topic"] = auto_topic
        set_topic_info(topic, note, lang, raw)
        if note:
            return
        if topic != state["topic"] or force:
            trigger(topic, write=write)

    def auto_assets_check():
        """发现站点图片/LOGO 新增或被替换时，自动按当前题面重新生成一次，让新图归位。"""
        path = cfg.get("watch_file", "")
        if not path or not os.path.isfile(path):
            return
        if state["lang"] != "html" or state["style"] not in ("site", "vuedemo"):
            return
        if state["generating"]:
            return
        topic = state.get("topic") or ""
        if not topic or is_question(topic):
            return
        try:
            sig = asset_signature(path)
        except Exception:
            return
        if state.get("asset_sig_file") != path:
            state["asset_sig_file"] = path
            state["asset_sig"] = sig
            return
        if state.get("asset_sig") == sig:
            return
        state["asset_sig"] = sig
        if not state.get("auto_replace"):
            lbl_status.config(text="检测到图片 / LOGO 变化；自动替换已关闭，点「回写到文件」更新", fg="#e8a04c")
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                cur = f.read(300000)
        except OSError:
            return
        if not any(m in cur for m in ("c-columns", "portal-grid", "hero-section", "Vue 3 核心特性演示")):
            return
        log_err("检测到本地图片/LOGO 变化，自动重新生成以更新配图")
        lbl_status.config(text="检测到图片 / LOGO 变化，正在自动更新页面…", fg="#e8a04c")
        trigger(topic, write=True, force=True)

    def toggle():
        if state["visible"]:
            win.withdraw()
            state["visible"] = False
        else:
            win.deiconify()
            win.lift()
            state["visible"] = True

    def hotkey_target():
        q.put("toggle")

    def drain():
        try:
            while True:
                item = q.get_nowait()
                if callable(item):
                    item()
                else:
                    toggle()
        except queue.Empty:
            pass
        root.after(80, drain)

    threading.Thread(
        target=hotkey_loop, args=(state["hint"], hotkey_target), daemon=True).start()

    def wait_hint():
        if state["hint"][0] != cfg.get("hotkey_hint"):
            lbl_key.config(text=state["hint"][0] + " 显隐 · 双击文件名选文件")
            cfg["hotkey_hint"] = state["hint"][0]
            save_cfg(cfg)

    root.after(600, wait_hint)
    CMD_PATH = os.path.join(TOOL_DIR, "ai浮窗_cmd.json")

    def poll_loop():
        # 轮询主文件；任何异常都记录下来并继续下一轮，避免整个监听循环悄悄停掉
        try:
            # VS 外部工具再启动一个实例时, 那个实例会把文件写进 cmd 文件后退出, 这里接管
            if os.path.isfile(CMD_PATH):
                try:
                    with open(CMD_PATH, encoding="utf-8") as f:
                        d = json.load(f)
                    os.remove(CMD_PATH)
                    f2 = d.get("watch_file", "")
                    if f2 and os.path.isfile(f2):
                        if f2 != cfg.get("watch_file"):
                            cfg["watch_file"] = f2
                            save_cfg(cfg)
                            state["mtime"] = None
                            state["asset_sig"] = None
                            state["asset_sig_file"] = ""
                            lbl_file.config(text=os.path.basename(f2))
                        poll_file(force=True, write=False)
                    if not state["visible"]:
                        toggle()
                except Exception as e:
                    log_err("cmd 移交处理失败: " + repr(e)[:200])
            poll_file()
        except Exception as e:
            log_err("文件监听异常: " + repr(e)[:200])
        finally:
            root.after(1000, poll_loop)

    def asset_loop():
        # 独立于文件监听轮询：素材变化检测出错也不能拖死主监听循环
        try:
            auto_assets_check()
        except Exception as e:
            log_err("素材自动更新异常: " + repr(e)[:200])
        finally:
            root.after(1200, asset_loop)

    def ticker():
        # 等待期跑秒表: 网页 15~40 秒(长的到 100 秒), 一句静止的"生成中"看不出是在跑还是卡死了
        if state["generating"] and state["gen_t0"]:
            got = " · 已出 %d 字" % state["stream_n"] if state.get("stream_n") else ""
            lbl_status.config(text=state["wait_base"] + " %ds%s"
                              % (int(time.time() - state["gen_t0"]), got), fg="#e8a04c")
        root.after(500, ticker)

    root.after(80, drain)
    root.after(500, ticker)
    root.after(200, lambda: poll_file(force=True, write=False))

    def sync_dev():
        # 后端可能比浮窗晚起、也可能被切过设备：指示灯要跟着实际状态走，不能只在启动时同步一次
        d = dev_label(backend_device())
        if d != state.get("dev", ""):
            post(lambda: paint_dev(d))

    def sync_dev_loop():
        threading.Thread(target=sync_dev, daemon=True).start()
        root.after(3000, sync_dev_loop)

    root.after(900, sync_dev_loop)
    root.after(1400, poll_loop)
    root.after(1700, asset_loop)

    def on_move_save(event):
        cfg["pos"] = [win.winfo_x(), win.winfo_y()]
        cfg["size"] = [win.winfo_width(), win.winfo_height()]
        save_cfg(cfg)
        w = win.winfo_width()
        if w > 200:      # 状态行/漏项行跟着窗口宽度换行, 不然漏项被右边缘切掉
            lbl_status.configure(wraplength=w - 24)
            lbl_miss.configure(wraplength=max(160, w - 200))
    win.bind("<Configure>", on_move_save)
    def quit_app():
        # 关窗口就是真退出（后端留着，下次开浮窗直接复用）；只想藏起来按 Alt+Q
        try:
            save_cfg(cfg)
        except Exception:
            pass
        win.destroy()
        root.destroy()

    win.protocol("WM_DELETE_WINDOW", quit_app)

    if cfg.get("watch_file"):
        lbl_file.config(text=os.path.basename(cfg["watch_file"]))

    root.mainloop()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        st = sys.argv[sys.argv.index("--selftest") + 1]
        topic, note, lang, head_end, raw = extract_topic(st)
        print("注释块结束行号(从 0 数):", head_end)
        print("注释原文:\n" + raw)
        mode = ("web_plain" if "--plain" in sys.argv else "web") if lang == "html" else "c"
        if is_question(topic):
            mode = "qa"
        print("题面:", topic or "(无)", "| 说明:", note or "无", "| 模式:", mode)
        if topic:
            up, state_ = server_up()
            print("后端:", "就绪" if up else state_)
            if up:
                t0 = time.time()
                code, lat, cut, misses, adds, plan, retry, refs = call_generate(
                    topic, mode, "plain" if "--plain" in sys.argv else None,
                    None, sibling_files(st) if mode not in ("c", "qa") else None,
                    sibling_names(st) if mode not in ("c", "qa") else None,
                    src=watched_body(st) if mode == "c" else None)
                print("引用:", format_refs(refs).replace("\n", " ⏎ ")[:220])
                print("用时:", lat, "s", "| 被截断:", cut, "| 没做到:", "、".join(misses) or "无",
                      "| 分派:", plan or "无", "| 补轮:", (retry or {}).get("took", "未补"))
                for m in misses:
                    if adds.get(m):
                        print("   补法:", adds[m])
                print(code[:600])
    elif "--testrefs" in sys.argv:
        # 引用面板正文的离线断言（不碰后端，也不起窗）
        R = [{"id": "k.md", "source": "kb", "use": ["qa"], "title": "标题一", "tags": "c, 输入",
              "text": "正文一\n第二行", "topic": "", "ref": "", "points": [], "score": 0.31, "kind": ""},
             {"id": "c10-5", "source": "bank", "use": ["code"], "kind": "c", "title": "数组最值",
              "topic": "题面五", "text": "", "ref": "int main(void) {\nint a[10];",
              "points": ["漏了 return 0", "会越界"], "score": 0.42}]
        t = format_refs(R)
        assert "── 知识库（1 条）──" in t and "── 题库（1 条）──" in t, t[:120]
        assert "[0.310] k.md · 标题一" in t and "正文一" in t and "第二行" in t, t[:200]
        assert "[0.420] c10-5 · 数组最值" in t and "题面：题面五" in t, t[:260]
        assert "int main(void) {" in t and t.count("容易错：") == 2, t
        for empty in ([], None, {}):
            assert "没有引用" in format_refs(empty), repr(empty)
        # 缺字段、来源没登记过都不能炸（并行会话改后端字段时最坏就是这样）
        assert "没有引用" not in format_refs([{"id": "x", "topic": "T", "score": 0.2}])
        assert "没有引用" not in format_refs([{"id": "y", "source": "notes", "title": "笔记"}])
        print("   分组与缺字段容错 OK")
        print("--- 引用面板格式 PASS ---")
    elif "--testscaffold" in sys.argv:
        # 建骨架全程在临时目录里跑，不碰任何真实项目
        import shutil
        import tempfile
        td = tempfile.mkdtemp(prefix="testscaffold_", dir=os.path.join(TOOL_DIR, "ai", "tmp"))
        try:
            plan = {"style.css": ["1.方块居中", "2.悬停变蓝"], "app.js": ["3.点击切换"]}

            def ck(name, cond, extra=""):
                print(("PASS" if cond else "FAIL"), name, extra)
                assert cond, name

            made, skip = make_skeletons(td, plan, "page.html")
            ck("一次建两个", made == ["style.css", "app.js"] and not skip, str(made) + str(skip))
            with open(os.path.join(td, "style.css"), encoding="utf-8") as fh:
                css = fh.read()
            with open(os.path.join(td, "app.js"), encoding="utf-8") as fh:
                js = fh.read()
            ck("css 骨架是注释块", css.startswith("/*") and "1.方块居中" in css and "*/" in css)
            ck("js 骨架是 // 行", js.startswith("//") and "3.点击切换" in js)
            t, note, lang, head, raw = parse_topic(css, ".css")
            ck("css 骨架能被当题面", lang == "css" and "方块居中" in t, repr(t)[:40] + note)
            t2, note2, lang2, head2, raw2 = parse_topic(js, ".js")
            ck("js 骨架能被当题面", lang2 == "js" and "点击切换" in t2, repr(t2)[:40] + note2)
            made2, skip2 = make_skeletons(td, plan, "page.html")
            ck("已存在不覆盖", not made2 and len(skip2) == 2, str(made2) + str(skip2))
            with open(os.path.join(td, "style.css"), "w", encoding="utf-8") as fh:
                fh.write("/* 我写过的 */\n.a{}")
            made3, skip3 = make_skeletons(td, {"style.css": ["1.x"], "app.js": ["2.y"]}, "page.html")
            with open(os.path.join(td, "style.css"), encoding="utf-8") as fh:
                keep = fh.read()
            ck("已存在的文件内容一个字没动", not made3 and len(skip3) == 2 and keep == "/* 我写过的 */\n.a{}")
            print("--- 建骨架 PASS ---")
        finally:
            shutil.rmtree(td, ignore_errors=True)
    elif "--testdev" in sys.argv:
        # CPU/GPU 开关的离线回归：全程在临时目录里，绝不碰真实的 ai/runtime_config.json
        import shutil
        import tempfile
        td = tempfile.mkdtemp(prefix="testdev_", dir=os.path.join(TOOL_DIR, "ai", "tmp"))
        try:
            os.makedirs(os.path.join(td, "ai", "py312"), exist_ok=True)
            with open(os.path.join(td, "ai", "py312", "python.exe"), "wb") as fh:
                fh.write(b"x")
            cfgp = os.path.join(td, "ai", "runtime_config.json")
            with open(cfgp, "w", encoding="utf-8") as fh:
                json.dump({"python": "ai/py312/python.exe", "model_dir": "ai/model",
                           "device": "cpu", "name": "0.5B"}, fh, ensure_ascii=False)

            def rd(p):
                with open(p, encoding="utf-8") as fh:
                    return json.load(fh)

            def ck(name, cond):
                print(("PASS" if cond else "FAIL"), name)
                assert cond, name

            ok, msg = set_runtime_device("GPU", cfgp)
            ck("没 CUDA 环境时拒绝", not ok and "迁移部署文档" in msg)
            ck("配置没被改坏", rd(cfgp)["device"] == "cpu")
            os.makedirs(os.path.join(td, "ai", "py312-cuda", "Scripts"), exist_ok=True)
            with open(os.path.join(td, "ai", "py312-cuda", "Scripts", "python.exe"), "wb") as fh:
                fh.write(b"x")
            ok, msg = set_runtime_device("GPU", cfgp)
            d = rd(cfgp)
            ck("有环境后写入 device/python", ok and d["device"] == "cuda" and "py312-cuda" in d["python"])
            ck("模型字段保留", d["model_dir"] == "ai/model" and d["name"] == "0.5B")
            ck("切回 CPU", set_runtime_device("CPU", cfgp)[0] and rd(cfgp)["device"] == "cpu"
               and "cuda" not in rd(cfgp)["python"])
            ck("dev_label 映射", dev_label("cuda") == "GPU" and dev_label("cpu") == "CPU" and dev_label("") == "")
            print("--- 设备切换 PASS ---")
        finally:
            shutil.rmtree(td, ignore_errors=True)
    elif "--testtopic" in sys.argv:
        # (名称, 文件内容, 扩展名, 期望题面, 期望类型); 期望题面 None 表示只要求有说明(失败提示)
        C1 = "#include <stdio.h>\n// 题目：打印 5 行直角三角形\nint main(void){return 0;}\n"
        H1 = "<!DOCTYPE html>\r\n<!-- 题目：个人主页\r\n要求：有导航和页脚\r\n-->\r\n<html lang=\"en\">\r\n"
        H2 = "<!-- 1. 新建 HTML5 基础结构文件\r\n2. 标题栏显示页签\r\n-->\r\n<!DOCTYPE html>\r\n<html>\r\n"
        H3 = "<!DOCTYPE html>\r\n//1. 新建 HTML5 基础结构文件\r\n//2. 标题显示页签//\r\n<html>\r\n"
        C2 = "// 打印菱形\n// 行数从键盘读\n#include <stdio.h>\n"
        C3 = "#include <stdio.h>\n/* 题目：求 1!+2!+…+10!\n * 用循环嵌套 */\nint main(void){}\n"
        C4 = "#include <stdio.h>\n<!-- 这其实是网页题 -->\n"
        E1 = "<!DOCTYPE html>\n<!-- -->\n<html></html>\n"
        E2 = "<!DOCTYPE html>\n<html lang=\"en\">\n<!-- 题目：太靠下了 -->\n"
        E3 = "#include <stdio.h>\n\nint main(void){return 0;}\n"
        E4 = ""
        H4 = ('<!DOCTYPE html>\r\n//1. 使用正确的 HTML5 文档结构；\r\n2. 网页标题显示为“我的第一个网页”；\r\n'
              '3. 页面正文中有一个一级标题“你好，网页！”；\r\n4. 页面正文中有一段文字“这是一段测试文字。”。//\r\n'
              '<html lang="en">\r\n</html>\r\n')
        C5 = "#include <stdio.h>\n// 题目：打印九九乘法表\n2. 用循环嵌套\nint main(void){return 0;}\n"
        C6 = "#include <stdio.h>\n// 题目：求平均值\n1.5 ;\nint main(void){return 0;}\n"
        CS1 = "/* 题目：导航栏当前项高亮 */\n.nav a { color: #333; }\n"
        CS2 = "/* 题目：\n * 导航栏当前项高亮\n * 方块居中\n */\n.a { color: red; }\n"
        JS1 = "// 题目：点击按钮切换深色\nfunction old() {}\n"
        Q1 = "#include <stdio.h>\n//？太阳系的行星名字都是什么//\nint main(void){return 0;}\n"
        Q2 = "<!DOCTYPE html>\n<!-- ？scanf 和 scanf_s 有什么区别 -->\n<html></html>\n"
        cases = [
            ("C 单行 // 题目：前缀", C1, ".c", "打印 5 行直角三角形", "c", 2),
            ("HTML 多行 <!-- --> 在 DOCTYPE 后", H1, ".html", "个人主页\n要求：有导航和页脚", "html", 4),
            ("HTML 多行 <!-- --> 在 DOCTYPE 前", H2, ".html", "1. 新建 HTML5 基础结构文件\n2. 标题栏显示页签", "html", 3),
            ("HTML 里连续 // 行(.html 仍按网页)", H3, ".html", "1. 新建 HTML5 基础结构文件\n2. 标题显示页签", "html", 3),
            ("C 无 #include 也能取", C2, ".c", "打印菱形\n行数从键盘读", "c", 2),
            ("C 块注释 /* */ 多行去星号", C3, ".cpp", "求 1!+2!+…+10!\n用循环嵌套", "c", 3),
            ("C 文件里写 <!-- --> 按注释判为网页", C4, ".c", "这其实是网页题", "html", 2),
            ("大写扩展名 .HTML 按网页", C2, ".HTML", "打印菱形\n行数从键盘读", "html", 2),
            ("CSS 文件里单行 /* */ 按样式表", CS1, ".css", "导航栏当前项高亮", "css", 1),
            ("CSS 文件里多块注释去星号", CS2, ".css", "导航栏当前项高亮\n方块居中", "css", 4),
            ("JS 文件里 // 按脚本", JS1, ".js", "点击按钮切换深色", "js", 1),
            ("HTML 首行 // 后跟不带 // 的编号行、尾行 // 收尾", H4, ".html",
             "1. 使用正确的 HTML5 文档结构；\n2. 网页标题显示为“我的第一个网页”；\n"
             "3. 页面正文中有一个一级标题“你好，网页！”；\n4. 页面正文中有一段文字“这是一段测试文字。”。", "html", 5),
            ("C 里不带 // 的编号续行也当题面", C5, ".c", "打印九九乘法表\n2. 用循环嵌套", "c", 3),
            ("C 里数字开头的代码行不当题面", C6, ".c", "求平均值", "c", 2),
            ("C 里 ？ 开头的提问，尾部 // 也剥掉", Q1, ".c", "？太阳系的行星名字都是什么", "c", 2),
            ("HTML 里 ？ 开头的提问", Q2, ".html", "？scanf 和 scanf_s 有什么区别", "html", 2),
            ("空注释报说明", E1, ".html", None, "html", 0),
            ("注释太靠下(前面已有标签)报说明", E2, ".html", None, "html", 0),
            ("开头没注释报说明", E3, ".c", None, "c", 0),
            ("空文件报说明", E4, ".html", None, "html", 0),
        ]
        for name, text, ext, want, want_lang, want_head in cases:
            topic, note, lang, head, raw = parse_topic(text, ext)
            ok = (lang == want_lang and head == want_head
                  and (bool(note) if want is None else (topic == want and not note))
                  and (not raw or (raw in "\n".join(text.splitlines())
                                   and raw.lstrip().startswith(("<!--", "/*", "//")))))
            print(("PASS" if ok else "FAIL"), name, "|", repr(topic)[:60], "|", note or lang, "| 注释结束行", head, "| 原文", repr(raw)[:60])
            assert ok, name
        assert parse_topic(C1, ".c")[4] == "// 题目：打印 5 行直角三角形"
        assert parse_topic(H1, ".html")[4] == "<!-- 题目：个人主页\n要求：有导航和页脚\n-->"
        assert parse_topic(C2, ".c")[4] == "// 打印菱形\n// 行数从键盘读"
        assert parse_topic(C3, ".cpp")[4] == "/* 题目：求 1!+2!+…+10!\n * 用循环嵌套 */"
        assert is_question(parse_topic(Q1, ".c")[0]), "C 提问没判成问答"
        assert is_question(parse_topic(Q2, ".html")[0]), "HTML 提问没判成问答"
        assert not is_question(parse_topic(C1, ".c")[0]), "普通题面被误判成问答"
        print("--- 题面识别 PASS ---")
    elif "--testwrite" in sys.argv:
        import shutil
        import tempfile
        before = set(os.listdir(BACKUP_DIR)) if os.path.isdir(BACKUP_DIR) else set()
        td = tempfile.mkdtemp(prefix="testwrite_", dir=os.path.join(TOOL_DIR, "ai", "tmp"))

        def mk(name, data):
            p = os.path.join(td, name)
            with open(p, "wb") as f:
                f.write(data)
            return p

        def rd(p):
            with open(p, "rb") as f:
                return f.read()

        def check(name, cond):
            print(("PASS" if cond else "FAIL"), name)
            assert cond, name

        bom = b"\xef\xbb\xbf"
        try:
            # a. HTML 带 BOM + CRLF: 注释、BOM、行尾都保留, 新代码替换旧代码
            p = mk("a.html", bom + "<!-- 题目：个人主页 -->\r\n<html>\r\n<head><title>旧</title></head>\r\n<body>旧内容</body>\r\n</html>\r\n".encode("utf-8"))
            t, n, lang, head, _ = extract_topic(p)
            check("a 识别", t == "个人主页" and lang == "html" and head == 1)
            st = write_back(p, head, lang, "<!DOCTYPE html>\n<html>\n<head><title>新</title></head>\n<body>新内容</body>\n</html>\n")
            raw = rd(p)
            txt = raw.decode("utf-8-sig")
            check("a 回写", st.startswith("已回写") and raw.startswith(bom) and raw.count(b"\n") == raw.count(b"\r\n"))
            check("a 内容", txt.startswith("<!-- 题目：个人主页 -->\r\n<!DOCTYPE html>\r\n<html>\r\n") and "新内容" in txt and "旧" not in txt)
            # b. DOCTYPE 在注释前面: 新代码开头的 DOCTYPE 去重, 两行题面原样保留
            p = mk("b.html", "<!DOCTYPE html>\r\n<!-- 题目：个人主页\r\n两行题面 -->\r\n<html>\r\n</html>\r\n".encode("utf-8"))
            t, n, lang, head, _ = extract_topic(p)
            check("b 识别", t == "个人主页\n两行题面" and head == 3)
            st = write_back(p, head, lang, "<!DOCTYPE html>\n<html>\n<body>新</body>\n</html>\n")
            txt = rd(p).decode("utf-8")
            check("b 去重 DOCTYPE", st.startswith("已回写") and txt.lower().count("<!doctype html>") == 1
                  and txt.startswith("<!DOCTYPE html>\r\n<!-- 题目：个人主页\r\n两行题面 -->\r\n<html>\r\n<body>新</body>")
                  and "\n" not in txt.replace("\r\n", ""))
            # c. C 文件 GBK + LF: 编码不变, #include 去重, 中文正常
            p = mk("c.c", "#include <stdio.h>\n// 题目：打印你好\nint main(void){ printf(\"旧\"); return 0; }\n".encode("gbk"))
            t, n, lang, head, _ = extract_topic(p)
            check("c 识别", t == "打印你好" and lang == "c" and head == 2)
            st = write_back(p, head, lang, "#include <stdio.h>\n\nint main(void)\n{\n    printf(\"你好\\n\");\n    return 0;\n}\n")
            raw = rd(p)
            txt = raw.decode("gbk")
            check("c 回写 GBK/LF", st.startswith("已回写") and not raw.startswith(bom) and b"\r" not in raw and "你好" in txt and "旧" not in txt)
            check("c 去重 include", txt.startswith("#include <stdio.h>\n// 题目：打印你好\n\nint main(void)\n{"))
            # d. 注释下面没代码: 不回写, 文件不动
            p = mk("d.html", "<!-- 题目：个人主页 -->\n".encode("utf-8"))
            orig = rd(p)
            st = write_back(p, 1, "html", "<html></html>")
            check("d 没代码不回写", "没回写" in st and rd(p) == orig)
            # d2. 自动替换 force：注释下面还没有代码也允许写入（先备份）
            p = mk("d2.html", "<!-- 题目：自动替换测试 -->\n".encode("utf-8"))
            st = write_back(p, 1, "html", "<!DOCTYPE html>\n<html><body>自动替换新内容</body></html>", force=True)
            txt = rd(p).decode("utf-8")
            check("d2 自动替换允许空文件回写",
                  st.startswith("已回写") and "自动替换新内容" in txt
                  and txt.startswith("<!-- 题目：自动替换测试 -->\n<!DOCTYPE html>\n"))
            # e. flex.html 式的 //…// 包裹: 不带 // 的续行也算题面, 注释后面是完整代码 → 回写
            flex = ('<!DOCTYPE html>\n//1. 使用正确的 HTML5 文档结构；\n2. 网页标题显示为"我的第一个网页"；\n'
                    '<html lang="en"><head></head><body></body></html>\n')
            p = mk("e.html", flex.encode("utf-8"))
            t, n, lang, head, _ = extract_topic(p)
            check("e 识别", t.startswith("1. 使用正确的 HTML5 文档结构；\n2. 网页标题显示为") and t.endswith("；") and head == 3)
            st = write_back(p, head, lang, "<!DOCTYPE html>\n<html><body>新</body></html>")
            txt = rd(p).decode("utf-8")
            # 网页文件里的 // 题面回写时统一换成 <!-- -->，不换会整段显示在页面上
            check("e 包裹写法回写", st.startswith("已回写") and txt.startswith(
                '<!DOCTYPE html>\n<!--\n1. 使用正确的 HTML5 文档结构；\n2. 网页标题显示为"我的第一个网页"；\n-->\n')
                and txt.endswith("-->\n<html><body>新</body></html>\n"))
            t2, _, lang2, head2, _ = extract_topic(p)
            check("e 回写后仍能识别题面", t2.startswith("1. 使用正确的 HTML5 文档结构；\n2. 网页标题显示为")
                  and lang2 == "html" and head2 == 5)
            # f. 生成结果和文件里一样: 不改
            p = mk("f.html", "<!-- 题目：个人主页 -->\n<html></html>\n".encode("utf-8"))
            orig = rd(p)
            st = write_back(p, 1, "html", "<html></html>")
            check("f 一样没改", "没改" in st and rd(p) == orig)
            # h. 样式表：改注释保存 → 只换注释之后的规则，CRLF 与注释保留
            p = mk("h.css", "/* 题目：导航栏当前项高亮 */\r\n.nav a { color: #333; }\r\n".encode("utf-8"))
            t, n, lang, head, _ = extract_topic(p)
            check("h 识别样式表", t == "导航栏当前项高亮" and lang == "css" and head == 1)
            st = write_back(p, head, lang, ".nav a.active { color: #fff; background: #1f6feb; }")
            txt = rd(p).decode("utf-8")
            check("h 回写样式表", st.startswith("已回写") and txt.startswith(
                "/* 题目：导航栏当前项高亮 */\r\n.nav a.active { color: #fff; background: #1f6feb; }\r\n"))
            # i. 脚本：注释下已有函数才回写，旧函数被整段换掉
            p = mk("i.js", "// 题目：点击按钮切换深色\r\nfunction old() {}\r\n".encode("utf-8"))
            t, n, lang, head, _ = extract_topic(p)
            check("i 识别脚本", t == "点击按钮切换深色" and lang == "js" and head == 1)
            st = write_back(p, head, lang,
                            "document.getElementById('btn').addEventListener('click', function () {\n"
                            "    document.body.classList.toggle('dark');\n});")
            txt = rd(p).decode("utf-8")
            check("i 回写脚本", st.startswith("已回写") and "addEventListener" in txt
                  and "old" not in txt and "\n" not in txt.replace("\r\n", ""))
            # j. 空样式表（注释下没内容）不回写
            p = mk("j.css", "/* 题目：只要一条注释 */\n".encode("utf-8"))
            orig = rd(p)
            t, n, lang, head, _ = extract_topic(p)
            st = write_back(p, head, lang, "body { margin: 0; }")
            check("j 空文件不回写", "没回写" in st and rd(p) == orig)
            # g. 旧文件进了备份目录, 内容是改前的原始字节
            bks = [b for b in os.listdir(BACKUP_DIR) if b not in before]
            check("g 备份文件", any(b.endswith("-a.html") for b in bks) and any(b.endswith("-c.c") for b in bks))
            check("g 备份内容", "旧" in rd(os.path.join(BACKUP_DIR, [b for b in bks if b.endswith("-c.c")][-1])).decode("gbk"))
            print("--- 回写 PASS ---")
        finally:
            shutil.rmtree(td, ignore_errors=True)
            if os.path.isdir(BACKUP_DIR):
                for b in os.listdir(BACKUP_DIR):
                    if b not in before:
                        os.remove(os.path.join(BACKUP_DIR, b))
    else:
        import ctypes.wintypes  # noqa: F401  (hotkey_loop 需要)
        main()

