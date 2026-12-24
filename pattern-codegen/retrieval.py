# -*- coding: utf-8 -*-
"""知识库 / 题库的统一检索层。字段契约、注入协议、加源步骤见《接入规范.md》。

三个概念：
  源(source)  —— 一份数据 + 存储格式 + 默认适用范围，登记在 SOURCES；加第三个源只改这一处
  条目(entry) —— 任何源读进来都归一成 ENTRY_KEYS 这一套字段，调用方不必关心它来自哪个源
  接口(search)—— 按 use/kind 过滤打分；没命中、数据缺失、内部异常一律返回 []，绝不抛给生成

存储各留原样（知识库 md 好手写，题库 jsonl 好放代码），统一发生在读进来之后。
想换 embedding：只改 _rank 的打分，契约和注入协议都不动。
"""
import json
import math
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))

# 源注册表。format 只认 md / jsonl；要新格式就在 READERS 里加一个读取函数。
# bank 的 min_score 是 0.30 而不是 kb 的 0.15：中文二元组 TF-IDF 下 0.15 等于「沾边就注入」，
# 实测 13 个题面里真同题命中全在 0.373~0.686、跨题型干扰命中全在 0.105~0.232，0.24~0.30 是空档
# （素数题命中「几位数」0.229、阶乘求和命中「奇数求和」0.232、纯静态页命中「按钮切换文字」0.177，
#  都带着整段别的题的骨架和硬编码 printf 文案进来，把 0.5B 直接带偏）。别为了多命中把它调回去。
SOURCES = [
    {"name": "kb", "label": "知识库", "format": "md",
     "path": os.path.join(ROOT, "kb"), "use": ["qa"], "kind": "",
     "top_k": 3, "budget": 600, "min_score": 0.15},
    {"name": "bank", "label": "题库", "format": "jsonl",
     "path": os.path.join(ROOT, "bank", "bank.jsonl"), "use": ["code"], "kind": None,
     "top_k": 2, "budget": 900, "min_score": 0.30},
]

# 归一契约：这些键永远存在且类型固定，缺义就填中性值，调用方可以放心直取
# input/expected 是给运行验收用的样例（bank 里早就留了这两个字段，一直没人读）
ENTRY_KEYS = ("id", "source", "use", "kind", "title", "tags",
              "topic", "text", "ref", "points", "score", "input", "expected")

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CJK = re.compile("[\\u4e00-\\u9fff]+")


def entry(**kw):
    e = {k: "" for k in ENTRY_KEYS}
    e.update({"use": [], "points": [], "score": 0.0})
    for k, v in kw.items():
        if k in ENTRY_KEYS:
            e[k] = v
    if isinstance(e["use"], str):
        e["use"] = [x.strip() for x in e["use"].split(",") if x.strip()]
    e["points"] = [str(p) for p in (e["points"] or [])]
    return e


def tokenize(s):
    """英文标识符整词（带下划线的再拆一层），中文取字符二元组、单字兜底。"""
    out = []
    for m in _WORD.finditer(s or ""):
        w = m.group(0).lower()
        out.append(w)
        if "_" in w:
            out.extend(p for p in w.split("_") if len(p) > 1)
    for m in _CJK.finditer(s or ""):
        run = m.group(0)
        if len(run) == 1:
            out.append(run)
        else:
            out.extend(run[i:i + 2] for i in range(len(run) - 1))
    return out


def _read(path):
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return ""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


# ---- 两种存储前端 → 都归一成 ENTRY_KEYS ----

def _read_md(src):
    d = src["path"]
    if not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d)):
        if not name.endswith(".md") or name.lower().startswith("readme"):
            continue
        raw = _read(os.path.join(d, name))
        if not raw.strip():
            continue
        lines = raw.splitlines()
        i, title, tags, use = 0, name[:-3], "", list(src["use"])
        if lines and lines[0].startswith("# "):
            title, i = lines[0][2:].strip(), 1
        while i < len(lines) and (lines[i].startswith("标签:") or lines[i].startswith("使用:")):
            if lines[i].startswith("标签:"):
                tags = lines[i][3:].strip()
            else:
                use = [x.strip() for x in lines[i][3:].split(",") if x.strip()] or use
            i += 1
        out.append(entry(id=name, source=src["name"], use=use, title=title, tags=tags,
                         kind="", text="\n".join(lines[i:]).strip()))
    return out


def _read_jsonl(src):
    out = []
    for line in _read(src["path"]).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not d.get("topic"):
            continue
        d["source"] = src["name"]
        d.setdefault("use", list(src["use"]))
        out.append(entry(**{k: v for k, v in d.items() if k in ENTRY_KEYS or k == "use"}))
    return out


READERS = {"md": _read_md, "jsonl": _read_jsonl}

# ---- 索引缓存：按文件 mtime 签名，改了数据下一次查询就生效，不用重启后端 ----

_CACHE = {}


def _signature(src):
    p = src["path"]
    if os.path.isdir(p):
        items = []
        for n in sorted(os.listdir(p)):
            if n.endswith(".md") and not n.lower().startswith("readme"):
                fp = os.path.join(p, n)
                st = os.stat(fp)
                items.append((fp, int(st.st_mtime), st.st_size))
        return tuple(items)
    if os.path.isfile(p):
        st = os.stat(p)
        return ((p, int(st.st_mtime), st.st_size),)
    return ()


def _load_raw(source=None):
    """内部用：带 _toks 的条目，打分要拿它算向量"""
    docs = []
    for src in SOURCES:
        if source and src["name"] != source:
            continue
        sig = _signature(src)
        hit = _CACHE.get(src["name"])
        if hit and hit[0] == sig:
            items = hit[1]
        else:
            items = READERS[src["format"]](src)
            for e in items:
                e["_toks"] = tokenize(" ".join([e["topic"], e["title"], e["tags"],
                                                e["text"], " ".join(e["points"])]))
            _CACHE[src["name"]] = (sig, items)
        docs.extend(items)
    return docs


def load(source=None):
    """对外的条目：只含 ENTRY_KEYS（内部字段不外泄，直接进响应体也安全）。
    目录/文件不存在返回 []——这是接口约定的一部分。"""
    return [{k: e[k] for k in ENTRY_KEYS} for e in _load_raw(source)]


def load_bank():
    return load("bank")


def _vecs(docs, idf=None):
    df = {}
    for d in docs:
        for t in set(d["_toks"]):
            df[t] = df.get(t, 0) + 1
    n = len(docs)
    if idf is None:
        idf = {t: math.log((n + 1.0) / (c + 1.0)) + 1.0 for t, c in df.items()}
    vecs = []
    for d in docs:
        tf = {}
        for t in d["_toks"]:
            tf[t] = tf.get(t, 0) + 1
        v = {t: (1.0 + math.log(c)) * idf.get(t, 1.0) for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({t: x / norm for t, x in v.items()})
    return vecs, idf


def _query_vec(text, idf):
    tf = {}
    for t in tokenize(text):
        tf[t] = tf.get(t, 0) + 1
    v = {t: (1.0 + math.log(c)) * idf.get(t, 1.0) for t, c in tf.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {t: x / norm for t, x in v.items()}


def _rank(qv, docs, vecs, top_k, min_score):
    hits = []
    for d, dv in zip(docs, vecs):
        s = 0.0
        small, big = (qv, dv) if len(qv) <= len(dv) else (dv, qv)
        for t, w in small.items():
            if t in big:
                s += w * big[t]
        if s >= min_score:
            hits.append((s, d))
    hits.sort(key=lambda x: (-x[0], str(x[1]["id"])))
    return hits[:top_k]


def search(query, use=None, kind=None, source=None, top_k=None, budget=None, min_score=None):
    """统一检索入口。
    use="qa"|"code" 按适用范围筛条目（条目的 use 字段自己声明）；
    kind="c"|"web"… 只取同类的题（kind 为空的条目不受 kind 限制，知识库就是这种）；
    没给 top_k/budget/min_score 时取参与源的配置。
    返回的条目只含 ENTRY_KEYS，可直接进响应体（内部字段不外泄）。"""
    if not (query or "").strip():
        return []
    srcs = [s for s in SOURCES if (not source or s["name"] == source)
            and (not use or use in s["use"])]
    docs = []
    for e in _load_raw():
        if not any(e["source"] == s["name"] for s in srcs):
            continue
        if use and use not in e["use"]:
            continue
        if kind and e["kind"] and e["kind"] != kind:
            continue
        docs.append(e)
    if not docs:
        return []
    vecs, idf = _vecs(docs)
    cap = top_k if top_k is not None else max(s["top_k"] for s in srcs)
    room = budget if budget is not None else max(s["budget"] for s in srcs)
    floor = min_score if min_score is not None else max(s["min_score"] for s in srcs)
    out, used = [], 0
    concepts = concept_ids(query) if use == "qa" else set()
    ranked = _rank(_query_vec(query, idf), docs, vecs, len(docs), 0 if concepts else floor)
    if concepts:
        ranked = [(max(score, 0.56) if d["id"] in concepts else score, d) for score,d in ranked]
        ranked = sorted((pair for pair in ranked if pair[0] >= floor),key=lambda pair:-pair[0])
    for s, d in ranked[:cap]:
        e = {k: d[k] for k in ENTRY_KEYS}
        e["score"] = round(s, 3)
        size = len(e["topic"]) + len(e["text"]) + len(e["ref"]) + sum(len(p) for p in e["points"])
        if used + size > room:
            # 整条取舍，绝不给半截：实测截断过的参考骨架会让模型抄出未声明的变量（A1 编译不过）
            if used >= room or not e["points"]:
                break
            e["ref"], e["text"] = "", ""
            size = len(e["topic"]) + sum(len(p) for p in e["points"])
            if used + size > room:
                break
        out.append(e)
        used += size
    return out


# 同义词只补问答召回，不降低代码题库的样例匹配阈值。
CONCEPTS = (
    (r"质数|素数判断|判(?:断)?素数", "c-prime.md"),
    (r"最高分|最低分|求最值|最大数|最小数|最大值|最小值", "c-max-min.md"),
    (r"折半(?:搜索|查找)|二分(?:搜索|查找)", "c-binary-search.md"),
    (r"冒泡法|冒泡排序|bubble.?sort", "c-bubble-sort.md"),
    (r"弹性(?:盒子?|布局)|flexbox", "web-flex.md"),
    (r"网格(?:排版|布局)|css.?grid", "web-grid.md"),
    (r"双向(?:数据)?绑定|v-model", "web-vue-vmodel.md"),
    (r"侦听器|监听器|vue.?watch", "web-vue-watch.md"),
)

def concept_ids(query):
    web = re.search(r"网页|javascript|\bjs\b|vue|css|html",query,re.I)
    c = re.search(r"C语言|\bscanf\b|\bprintf\b",query,re.I)
    return {key for pattern,key in CONCEPTS if re.search(pattern,query,re.I)
            and not (web and key.startswith("c-") or c and key.startswith("web-"))}


def kb_search(query, **kw):
    """问答用（use=qa）。旧名字保留给调用方，数值默认一律交给注册表。"""
    return search(query, use="qa", **kw)


def bank_search(topic, kind=None, **kw):
    """出码用（use=code）。kind 传 c/web 只取同类题。"""
    return search(topic, use="code", kind=kind, **kw)


def stats():
    n = load()
    return {"kb": len([e for e in n if e["source"] == "kb"]),
            "bank": len([e for e in n if e["source"] == "bank"]),
            "sources": [{"name": s["name"], "use": s["use"], "format": s["format"]} for s in SOURCES]}


if __name__ == "__main__":
    import io as _io
    import sys
    sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    q = " ".join(sys.argv[1:]).lstrip("?？") or "scanf_s 和 scanf 有什么区别"
    print("查询:", q)
    print("库况:", json.dumps(stats(), ensure_ascii=False))
    for label, hits in (("问答 use=qa", kb_search(q)), ("出码 kind=c", bank_search(q, kind="c")),
                        ("出码 kind=web", bank_search(q, kind="web"))):
        print("--- %s：命中 %d 条 ---" % (label, len(hits)))
        for h in hits:
            print("  [%.3f] %s/%s use=%s | %s" % (h["score"], h["source"], h["kind"] or "-",
                                                  ",".join(h["use"]),
                                                  (h["topic"] or h["title"])[:52]))
            if h["text"]:
                print("        资料(%d 字): %s" % (len(h["text"]), h["text"][:56].replace("\n", " ")))
            if h["ref"]:
                print("        参考(%d 字): %s" % (len(h["ref"]), h["ref"][:56].replace("\n", " ")))
            for p in h["points"]:
                print("        要点:", p[:56])
