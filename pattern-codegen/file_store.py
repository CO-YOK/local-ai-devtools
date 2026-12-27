"""本地文档的编码、原子替换、备份和回写。无需导入 Tk 或启动后端。"""
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time


def atomic_write(path, data, *, expected=None):
    """在同一目录写临时文件，替换前再次核对调用方读到的原文。"""
    target = Path(path).resolve()
    tmp = NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp")
    temp = Path(tmp.name)
    try:
        with tmp:
            tmp.write(data)
        if expected is not None and target.read_bytes() != expected:
            raise OSError("文件已被其他程序修改，请重新读取")
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path, data):
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))


def read_source(path):
    """VS2019 常见 GBK / UTF-8 双兼容读取"""
    with open(path, "rb") as f:
        raw = f.read()
    return raw.decode(detect_enc(raw), errors="replace")


def detect_enc(raw):
    """和 read_source 同一判定顺序, 返回可直接用于 encode 的编码名(保留 BOM)"""
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "gbk"


class DocumentStore:
    def __init__(self, directory, log):
        self.directory = directory
        self.index_path = os.path.join(directory, "index.json")
        self.log = log

    def load_index(self):
        """备份索引 [{name, path, tag, time}]；备份文件已经不存在的条目顺手剔掉"""
        try:
            with open(self.index_path, encoding="utf-8") as f:
                rows = json.load(f)
        except (OSError, ValueError):
            return []
        if not isinstance(rows, list):
            return []
        return [r for r in rows if isinstance(r, dict) and isinstance(r.get("path"), str)
                and isinstance(r.get("name"), str) and os.path.basename(r["name"]) == r["name"]
                and os.path.isfile(os.path.join(self.directory, r["name"]))]


    def save_index(self, rows):
        try:
            os.makedirs(self.directory, exist_ok=True)
            write_json(self.index_path, rows[-200:])
            return True
        except Exception as e:
            self.log("备份索引写失败: " + repr(e)[:200])
            return False


    def backup(self, path, raw=None, tag="", record=True):
        """把文件当前字节存进 ai浮窗_backup\\(留 40 个), 返回备份文件名; 失败返回空串。
        record=True 时把「备份名 → 原文件绝对路径」记进 index.json：撤销按完整路径找，
        不同目录的同名文件不会串；撤销前留的那份不记，所以再点一次是继续往前撤而不是重做。"""
        try:
            if raw is None:
                with open(path, "rb") as f:
                    raw = f.read()
            os.makedirs(self.directory, exist_ok=True)
            name = time.strftime("%Y%m%d-%H%M%S") + "-" + str(time.time_ns()) + "-" + tag + os.path.basename(path)
            atomic_write(os.path.join(self.directory, name), raw)
            for old in sorted(x for x in os.listdir(self.directory) if re.match(r"^\d{8}-\d{6}-\d+-", x))[:-40]:
                os.remove(os.path.join(self.directory, old))
            if record:
                rows = self.load_index()
                rows.append({"name": name, "path": os.path.abspath(path), "tag": tag, "time": time.time()})
                if not self.save_index(rows):
                    return ""
            return name
        except Exception as e:
            self.log("备份失败: " + repr(e)[:200])
            return ""


    def write_back(self, path, head_end, lang, code, force=False):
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
        new_text = "".join(lines[:head_end]) + nl.join(code_lines) + nl
        if new_text.rstrip("\r\n") == text.rstrip("\r\n"):
            return "和文件里的代码一样，没改"
        try:
            data = new_text.encode(enc)
        except UnicodeEncodeError:
            enc, data = "utf-8-sig", new_text.encode("utf-8-sig")
        name = self.backup(path, raw)
        if not name:
            return "备份失败，没回写"
        try:
            atomic_write(path, data, expected=raw)
        except OSError as exc:
            return "写入失败：" + str(exc)[:80]
        self.log("回写 %s (%s)，旧文件备份 %s" % (os.path.basename(path), enc, name or "失败"))
        return "已回写到文件"


    def write_back_new_file(self, path, topic, lang, code):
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
        if not self.backup(path, raw=raw, tag="补题面前-"):
            return "旧文件备份失败，没回写"
        try:
            atomic_write(path, data, expected=raw)
        except OSError as e:
            return "写入失败：" + str(e)[:80]
        self.log("回写 %s（补题面注释，%s），旧文件备份已保存" % (os.path.basename(path), enc))
        return "已回写（并补上题面注释）"
