# -*- coding: utf-8 -*-
"""pattern-codegen 三方合并工具：基线(共同旧版) <-> 本包(主机A) <-> 本机现值(主机B)。

默认只读本机目录：把合并计划、自动合并结果、冲突三段稿写进 --out 目录，并生成 合并报告.md；
加 --apply 才会改本机目录（改前自动备份到 <TOOL>\\_merge_backup\\<时间戳>\\，冲突文件永远不碰）。

用法（在主机B上，任意 Python 3.8+ 均可；没装 Python 时用 TOOL\\ai\\py312\\python.exe）：
  python merge_tool.py --their <TOOL> --out <OUT>            # 只出计划
  python merge_tool.py --their <TOOL> --out <OUT> --apply    # 应用无冲突项
"""
import argparse
import datetime
import difflib
import hashlib
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OURS = os.path.join(HERE, "ours", "files")
DEFAULT_BASE = os.path.join(HERE, "base", "files")
DEFAULT_OUT = os.path.join(HERE, "merge_out")

# 每机各自的配置：永远不参与合并、不碰
NEVER = ("ai/runtime_config.json", "ai浮窗_config.json")
SKIP_DIR_NAMES = {"__pycache__", "ai浮窗_backup", "_patch_backup", "_merge_backup",
                  ".git", ".vs", "node_modules", "hf-cache"}
SKIP_PREFIXES = ("ai/model/", "ai/py312/", "ai/py312-cuda/", "ai/tmp/")
SKIP_FILES = {"ai浮窗_log.txt", "ai浮窗_ocr.json", "ai浮窗_shot.png", "ai/try_exam_forms.log"}
TEXT_MAX = 3 * 1024 * 1024

ST_SAME = "same"            # 双方一致（含双方都没动）
ST_OURS = "ours"            # 仅主机A有更新/新增 -> 自动采用
ST_OURS_DEL = "ours_del"    # 主机A删除、本机未动 -> 自动删除
ST_THEIRS = "theirs"        # 仅本机有更新/新增 -> 保留本机
ST_THEIRS_DEL = "theirs_del"  # 本机删除、主机A未动 -> 保持删除
ST_MERGED = "merged"        # 双方都改、自动合并成功 -> 自动采用
ST_ALREADY = "already"      # 双方都改过，但本机现值已包含双方改动 -> 不用动
ST_CONFLICT = "conflict"    # 需要人工处理

STATUS_CN = {
    ST_SAME: "一致/无差异",
    ST_OURS: "仅主机A更新(自动采用)",
    ST_OURS_DEL: "仅主机A删除(自动删除)",
    ST_THEIRS: "仅本机改动(原样保留)",
    ST_THEIRS_DEL: "本机已删(保持删除)",
    ST_MERGED: "双方都改·自动合并",
    ST_ALREADY: "无需改动(本机已含双方改动)",
    ST_CONFLICT: "冲突·需人工合并",
}


def should_skip(rel):
    if rel in NEVER or rel in SKIP_FILES:
        return True
    if rel.startswith(SKIP_PREFIXES):
        return True
    if rel.endswith((".pyc", ".pyo")):
        return True
    parts = rel.split("/")
    return any(p in SKIP_DIR_NAMES for p in parts[:-1])


def scan(root, filtered=True):
    """返回 {相对路径(正斜杠): 绝对路径}。filtered=True 时跳过模型/运行时/缓存/备份/每机配置。"""
    res = {}
    root = os.path.abspath(root)
    for dp, dn, fn in os.walk(root):
        rd = os.path.relpath(dp, root).replace("\\", "/")
        if rd == ".":
            rd = ""
        keep = []
        for d in dn:
            sub = (rd + "/" + d) if rd else d
            if filtered and (d in SKIP_DIR_NAMES or (sub + "/").startswith(SKIP_PREFIXES)):
                continue
            keep.append(d)
        dn[:] = keep
        for f in fn:
            rel = (rd + "/" + f) if rd else f
            if filtered and should_skip(rel):
                continue
            res[rel] = os.path.join(dp, f)
    return res


_read_cache = {}


def read(path):
    if path not in _read_cache:
        with open(path, "rb") as fh:
            _read_cache[path] = fh.read()
    return _read_cache[path]


def norm_eol(x):
    if x is None or b"\x00" in x[:8192]:
        return x
    return x.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def same(a, b):
    """字节相同，或只是 CRLF/LF 换行差异，视为相同。"""
    if a is None or b is None:
        return a is None and b is None
    return a == b or norm_eol(a) == norm_eol(b)


def is_binary(data):
    return b"\x00" in data[:8192]


def decode_text(data):
    """文本解码：UTF-8 优先，其次 GBK（工程里部分 .c/.bat 是 GBK），都不行按字节原样往返。"""
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gbk"), "gbk"
    except UnicodeDecodeError:
        pass
    return data.decode("utf-8", "surrogateescape"), "utf-8-s"


def encode_text(text, enc):
    if enc == "gbk":
        return text.encode("gbk", "surrogateescape")
    return text.encode("utf-8", "surrogateescape")


def _hunks(base, side):
    sm = difflib.SequenceMatcher(None, base, side, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            out.append((i1, i2, side[j1:j2]))
    return out


def _overlap(s, e, cs, ce):
    if s == e and cs == ce:
        return s == cs
    if s == e:
        return cs < s < ce
    if cs == ce:
        return s < cs < e
    return max(s, cs) < min(e, ce)


def _apply_side(base, cs, ce, items):
    res = []
    cur = cs
    for s, e, repl in sorted(items, key=lambda x: (x[0], x[1])):
        res.extend(base[cur:s])
        res.extend(repl)
        cur = e
    res.extend(base[cur:ce])
    return res


def _block(lines):
    if not lines or lines[-1].endswith("\n"):
        return list(lines)
    return list(lines) + ["\n"]


def merge3(base, ours, theirs, l_ours, l_base, l_theirs):
    """按行三方合并。返回 (合并后的行列表, 冲突块数)。"""
    items = [(s, e, r, "o") for s, e, r in _hunks(base, ours)]
    items += [(s, e, r, "t") for s, e, r in _hunks(base, theirs)]
    items.sort(key=lambda x: (x[0], x[1], 0 if x[3] == "o" else 1))
    clusters = []
    for s, e, repl, side in items:
        if clusters:
            cs, ce = clusters[-1]["span"]
            if _overlap(s, e, cs, ce):
                clusters[-1]["items"].append((s, e, repl, side))
                clusters[-1]["span"] = (min(cs, s), max(ce, e))
                continue
        clusters.append({"span": (s, e), "items": [(s, e, repl, side)]})

    out = []
    cur = 0
    conflicts = 0
    for cl in clusters:
        cs, ce = cl["span"]
        o_items = [(s, e, r) for s, e, r, sd in cl["items"] if sd == "o"]
        t_items = [(s, e, r) for s, e, r, sd in cl["items"] if sd == "t"]
        out.extend(base[cur:cs])
        if not t_items:
            out.extend(_apply_side(base, cs, ce, o_items))
        elif not o_items:
            out.extend(_apply_side(base, cs, ce, t_items))
        else:
            o_res = _apply_side(base, cs, ce, o_items)
            t_res = _apply_side(base, cs, ce, t_items)
            if o_res == t_res:
                out.extend(o_res)
            else:
                conflicts += 1
                base_seg = base[cs:ce]
                out.append("<<<<<<< %s\n" % l_ours)
                out.extend(_block(o_res))
                out.append("||||||| %s\n" % l_base)
                out.extend(_block(base_seg))
                out.append("=======\n")
                out.extend(_block(t_res))
                out.append(">>>>>>> %s\n" % l_theirs)
        cur = ce
    out.extend(base[cur:])
    return out, conflicts


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_bytes(path, data):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def out_path(out_dir, *parts):
    return os.path.join(out_dir, *[p.replace("/", os.sep) for p in parts])


def first_line(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.readline().strip()
    except OSError:
        return ""


def main():
    ap = argparse.ArgumentParser(description="pattern-codegen 三方合并工具（基线 <-> 本包 <-> 本机）")
    ap.add_argument("--their", required=True, help="本机 pattern-codegen 目录（里面有 server.py 和 ai 文件夹）")
    ap.add_argument("--ours", default=DEFAULT_OURS, help="本包新版文件目录（默认包内 ours\\files）")
    ap.add_argument("--base", default=DEFAULT_BASE, help="基线文件目录（默认包内 base\\files）")
    ap.add_argument("--out", default=DEFAULT_OUT, help="合并输出目录（默认 包内 merge_out）")
    ap.add_argument("--apply", action="store_true", help="把无冲突结果写进本机目录（改前自动备份）")
    ap.add_argument("--force", action="store_true", help="--their 里没有 server.py 也继续")
    args = ap.parse_args()

    tool = os.path.abspath(args.their)
    ours_dir = os.path.abspath(args.ours)
    base_dir = os.path.abspath(args.base)
    out_dir = os.path.abspath(args.out)

    if not os.path.isdir(ours_dir) or not os.path.isdir(base_dir):
        print("错误：找不到 ours/base 目录：%s / %s" % (ours_dir, base_dir))
        return 1
    if not os.path.isdir(tool):
        print("错误：--their 目录不存在：%s" % tool)
        return 1
    if not args.force and not os.path.isfile(os.path.join(tool, "server.py")):
        print("错误：%s 里没有 server.py，不像 pattern-codegen 安装目录（确认路径，或加 --force）。" % tool)
        return 1

    meta = {}
    meta_path = os.path.join(HERE, "META.json")
    if os.path.isfile(meta_path):
        try:
            meta = json.load(open(meta_path, encoding="utf-8"))
        except ValueError:
            meta = {}
    our_ver = meta.get("version") or first_line(os.path.join(HERE, "VERSION.txt")) or "?"
    base_ver = meta.get("base_version") or "?"
    their_ver = first_line(os.path.join(tool, "VERSION.txt")) or "无版本记录"
    L_OURS = "主机A新进度 %s" % our_ver
    L_BASE = "基线 %s" % base_ver
    L_THEIRS = "另一台主机(本机)现值"

    base_map = scan(base_dir, filtered=False)
    ours_map = scan(ours_dir, filtered=False)
    theirs_map = scan(tool, filtered=True)
    all_rels = sorted(set(base_map) | set(ours_map) | set(theirs_map))

    # 清掉上一次输出的空壳，防止残留旧冲突稿
    to_apply_dir = os.path.join(out_dir, "to_apply")
    conflicts_dir = os.path.join(out_dir, "conflicts")
    if os.path.isdir(to_apply_dir):
        import shutil
        shutil.rmtree(to_apply_dir)
    if os.path.isdir(conflicts_dir):
        import shutil
        shutil.rmtree(conflicts_dir)

    items = {}
    auto_writes = {}   # rel -> bytes
    auto_dels = []
    for rel in all_rels:
        B = read(base_map[rel]) if rel in base_map else None
        O = read(ours_map[rel]) if rel in ours_map else None
        T = read(theirs_map[rel]) if rel in theirs_map else None
        rec = {"status": None, "detail": ""}
        if same(O, T):
            rec["status"] = ST_SAME
        elif same(B, O):
            if T is None:
                rec["status"] = ST_THEIRS_DEL
            else:
                rec["status"] = ST_THEIRS
                rec["detail"] = "本机新增" if B is None else "本机修改"
        elif same(B, T):
            if O is None:
                rec["status"] = ST_OURS_DEL
                auto_dels.append(rel)
            else:
                rec["status"] = ST_OURS
                rec["detail"] = "主机A新增" if B is None else "主机A修改"
                auto_writes[rel] = O * 1
        elif O is None and T is None:
            rec["status"] = ST_SAME
        elif O is None or T is None:
            rec["status"] = ST_CONFLICT
            rec["detail"] = "主机A已删除但本机修改过" if O is None else "本机已删除但主机A修改过"
        else:
            binary = is_binary(O) or is_binary(T) or (B is not None and is_binary(B))
            if binary or len(O) + len(T) + (len(B) if B else 0) > TEXT_MAX:
                rec["status"] = ST_CONFLICT
                rec["detail"] = "二进制文件双方都改了" if binary else "文件过大，不自动合并"
                write_bytes(out_path(conflicts_dir, "files", rel + ".ours"), O)
                write_bytes(out_path(conflicts_dir, "files", rel + ".theirs"), T)
                if B is not None:
                    write_bytes(out_path(conflicts_dir, "files", rel + ".base"), B)
            else:
                b_txt = decode_text(B)[0] if B is not None else ""
                o_txt, o_enc = decode_text(O)
                t_txt, _ = decode_text(T)
                base_lines = b_txt.splitlines(keepends=True)
                merged, nconf = merge3(base_lines, o_txt.splitlines(keepends=True),
                                       t_txt.splitlines(keepends=True), L_OURS, L_BASE, L_THEIRS)
                merged_bytes = encode_text("".join(merged), o_enc)
                if nconf == 0:
                    if merged_bytes == T:
                        rec["status"] = ST_ALREADY
                        rec["detail"] = "本机现值已包含双方改动（如上一轮 --apply 合过或已手工合好），无需改动"
                    elif merged_bytes == O:
                        rec["status"] = ST_OURS
                        rec["detail"] = "主机A修改（已包含本机改动）"
                        auto_writes[rel] = merged_bytes
                    else:
                        rec["status"] = ST_MERGED
                        rec["detail"] = "两边改的不是同一处，自动合并成功"
                        auto_writes[rel] = merged_bytes
                else:
                    rec["status"] = ST_CONFLICT
                    rec["detail"] = "文本冲突 %d 处（见 .conflicted 里的 <<<<<<< 标记）" % nconf
                    write_bytes(out_path(conflicts_dir, "files", rel + ".conflicted"), merged_bytes)
                    write_bytes(out_path(conflicts_dir, "files", rel + ".ours"), O)
                    write_bytes(out_path(conflicts_dir, "files", rel + ".theirs"), T)
                    if B is not None:
                        write_bytes(out_path(conflicts_dir, "files", rel + ".base"), B)
        items[rel] = rec

    # 写出可自动应用的文件（方便查看，--apply 也从这里读）
    for rel, data in sorted(auto_writes.items()):
        write_bytes(out_path(to_apply_dir, "files", rel), data)
    os.makedirs(to_apply_dir, exist_ok=True)
    with open(out_path(to_apply_dir, "delete.txt"), "w", encoding="utf-8", newline="\n") as fh:
        for rel in sorted(auto_dels):
            fh.write(rel + "\n")

    by = {}
    for rel, rec in items.items():
        by.setdefault(rec["status"], []).append(rel)

    def cnt(st):
        return len(by.get(st, []))

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report = {
        "version": our_ver, "base_version": base_ver, "their_version": their_ver,
        "their_dir": tool, "generated": now,
        "stats": {STATUS_CN[st]: cnt(st) for st in STATUS_CN},
        "items": items,
    }
    write_bytes(os.path.join(out_dir, "report.json"),
                json.dumps(report, ensure_ascii=False, indent=1).encode("utf-8"))

    lines = []
    A = lines.append
    A("# pattern-codegen 合并报告")
    A("")
    A("- 主机A(本包): **%s**" % our_ver)
    A("- 基线(共同旧版): %s" % base_ver)
    A("- 本机目录: `%s`" % tool)
    A("- 本机版本(VERSION.txt 首行): %s" % their_ver)
    if base_ver != "?" and their_ver != base_ver:
        A("- 注意: 本机版本号与基线不一致，请确认基线对不对；不对就用 `--base <对应旧版 files 目录>` 重跑。")
    A("- 生成时间: %s" % now)
    A("")
    A("## 统计")
    A("")
    A("| 分类 | 文件数 | 含义 |")
    A("|---|---|---|")
    A("| 冲突·需人工合并 | **%d** | 两边改了同一处 / 二进制双方都改 / 一方删一方改；`--apply` 不会碰它们 |" % cnt(ST_CONFLICT))
    A("| 双方都改·自动合并 | %d | 改的不是同一处，已生成合并结果，`--apply` 自动采用 |" % cnt(ST_MERGED))
    A("| 仅主机A更新 | %d | 本机没动过，`--apply` 自动覆盖（旧文件先备份） |" % cnt(ST_OURS))
    A("| 仅主机A删除 | %d | 本机没动过，`--apply` 自动删除（先备份） |" % cnt(ST_OURS_DEL))
    A("| 仅本机改动(保留) | %d | 主机A没动过，原样保留本机文件 |" % cnt(ST_THEIRS))
    A("| 本机已删除(保持) | %d | 主机A没动过，保持本机现状 |" % cnt(ST_THEIRS_DEL))
    A("| 无需改动(已含双方改动) | %d | 两边都改过，但本机现值已经是合并后的结果 |" % cnt(ST_ALREADY))
    A("| 一致/无差异 | %d | 含双方都没动过 |" % cnt(ST_SAME))
    A("")

    A("## 1. 冲突·需要人工合并（%d）" % cnt(ST_CONFLICT))
    A("")
    if by.get(ST_CONFLICT):
        A("每个冲突文件在 `conflicts/files/` 下有对应稿件：`.conflicted`（<<<<<<< 主机A / ||||||| 基线 / ======= / >>>>>>> 本机 标记）、`.ours`（主机A版）、`.theirs`（本机版）、`.base`（基线版，新增文件没有）。")
        A("")
        A("| 文件 | 类型 | 相关稿件 |")
        A("|---|---|---|")
        for rel in by[ST_CONFLICT]:
            A("| `%s` | %s | `conflicts/files/%s.*` |" % (rel, items[rel]["detail"], rel))
    else:
        A("无冲突。直接跑 `--apply` 即可。")
    A("")

    A("## 2. 双方都改·自动合并（%d，--apply 自动采用）" % cnt(ST_MERGED))
    A("")
    if by.get(ST_MERGED):
        for rel in by[ST_MERGED]:
            A("- `%s`" % rel)
    else:
        A("无。")
    A("")

    A("## 3. 仅主机A更新/新增（%d，--apply 自动覆盖本机）" % cnt(ST_OURS))
    A("")
    for rel in by.get(ST_OURS, []):
        A("- `%s` %s" % (rel, items[rel].get("detail", "")))
    if not by.get(ST_OURS):
        A("无。")
    A("")

    A("## 4. 仅主机A删除（%d，--apply 自动删除）" % cnt(ST_OURS_DEL))
    A("")
    for rel in by.get(ST_OURS_DEL, []):
        A("- `%s`" % rel)
    if not by.get(ST_OURS_DEL):
        A("无。")
    A("")

    A("## 5. 仅本机有改动/新增 + 已含合并结果（%d，原样保留不动）" % (cnt(ST_THEIRS) + cnt(ST_ALREADY)))
    A("")
    for rel in by.get(ST_THEIRS, []):
        A("- `%s` %s" % (rel, items[rel].get("detail", "")))
    for rel in by.get(ST_ALREADY, []):
        A("- `%s` %s" % (rel, items[rel].get("detail", "")))
    if not by.get(ST_THEIRS) and not by.get(ST_ALREADY):
        A("无。")
    A("")

    A("## 6. 本机已删除（%d，保持删除，不动）" % cnt(ST_THEIRS_DEL))
    A("")
    for rel in by.get(ST_THEIRS_DEL, []):
        A("- `%s`" % rel)
    if not by.get(ST_THEIRS_DEL):
        A("无。")
    A("")
    A("## 7. 一致/无差异（%d，只计数量）" % cnt(ST_SAME))
    A("")
    if by.get(ST_SAME):
        A("无差异文件：" + "、".join("`%s`" % r for r in by[ST_SAME]))
    else:
        A("无。")
    A("")

    report_md = os.path.join(out_dir, "合并报告.md")
    write_bytes(report_md, "\n".join(lines).encode("utf-8"))

    print("版本: 主机A=%s 基线=%s 本机=%s" % (our_ver, base_ver, their_ver))
    for st in (ST_CONFLICT, ST_MERGED, ST_OURS, ST_OURS_DEL, ST_THEIRS, ST_THEIRS_DEL, ST_ALREADY, ST_SAME):
        print("  %-24s %d" % (STATUS_CN[st], cnt(st)))
    print("报告:", report_md)

    if args.apply:
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bdir = os.path.join(tool, "_merge_backup", ts)
        n_w = n_b = n_d = 0
        for rel, data in sorted(auto_writes.items()):
            dst = os.path.join(tool, rel.replace("/", os.sep))
            if os.path.isfile(dst):
                cur = read(dst)
                if cur == data:
                    continue
                write_bytes(os.path.join(bdir, rel.replace("/", os.sep)), cur)
                n_b += 1
            write_bytes(dst, data)
            n_w += 1
        for rel in sorted(auto_dels):
            dst = os.path.join(tool, rel.replace("/", os.sep))
            if os.path.isfile(dst):
                write_bytes(os.path.join(bdir, rel.replace("/", os.sep)), read(dst))
                n_b += 1
                os.remove(dst)
                n_d += 1
        print("已写入 %d 个文件，删除 %d 个，备份旧文件 %d 个 -> %s" % (n_w, n_d, n_b, bdir))
        write_bytes(os.path.join(bdir + "_合并日志.txt"),
                    ("%s\nfrom=%s to=%s\nwritten=%d deleted=%d backed_up=%d conflicts=%d\n"
                     % (now, their_ver, our_ver, n_w, n_d, n_b, cnt(ST_CONFLICT))).encode("utf-8"))
        if by.get(ST_CONFLICT):
            print("仍有 %d 个冲突文件未处理（--apply 不碰它们），见 conflicts/files/：" % cnt(ST_CONFLICT))
            for rel in by[ST_CONFLICT]:
                print("  - " + rel)
            return 2
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
