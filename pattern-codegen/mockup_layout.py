# -*- coding: utf-8 -*-
"""效果图 → 布局规格：确定性「感知 + 规划」，不走模型。

感知层只用像素统计量出「哪里有什么」：
  * 整行同色且偏蓝的细行 = 段与段之间的分隔线，按它把页面切段
  * 段内整列偏蓝的列 = 列分隔线，按它把内容栏分列
  * 非白像素密度 = 图片矩形 / 文字行（高的大块是图，矮的是字）
  * 红色连通块 = LOGO 与页脚文字；白色实心块 = 搜索框；文字簇 = 导航项
规划层按包含关系与对齐线把元素归到五段（头部 / 轮播 / 内容栏 / 滚动图 / 页脚），
段内按 y 排序、按 x 分列，输出 spec；生成层（assembler）只按 spec 填页面。

量不出来就返回 None，调用方退回原模板，不猜。
"""
import os

import numpy as np
from PIL import Image

IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp", ".webp")


def _load(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.int32)


def _hex(px):
    return "#%02x%02x%02x" % (int(px[0]), int(px[1]), int(px[2]))


def _runs(mask, min_len=1, gap=0):
    """布尔序列 → [(起, 止)]；gap>0 时把间隔不超过 gap 的相邻段并成一段"""
    out, s, last = [], None, None
    for i, v in enumerate(mask):
        if v:
            if s is None:
                s = i
            last = i
        elif s is not None and i - last > gap:
            if last - s + 1 >= min_len:
                out.append((s, last))
            s = None
    if s is not None and last - s + 1 >= min_len:
        out.append((s, last))
    return out


def _rect(x0, y0, x1, y1):
    return {"x": int(x0), "y": int(y0), "w": int(x1 - x0 + 1), "h": int(y1 - y0 + 1)}


def _flat_bg(a, y0, y1):
    """段底色：只取整行颜色一致的「干净行」求中位色"""
    seg = a[y0:y1 + 1]
    std = seg.std(axis=1).mean(axis=1)
    flat = std < 12
    rows = seg[flat] if flat.sum() >= 3 else seg
    return _hex(np.median(rows.reshape(-1, 3), axis=0))


def _ink_color(a, mask):
    """墨色：只取掩码命中的像素里最暗的那一成求中位色（抗锯齿会把整块中位色拉灰）"""
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return "#000000"
    px = a[ys, xs]
    k = max(20, len(px) // 10)
    idx = np.argsort(px.mean(axis=1))[:k]
    return _hex(np.median(px[idx], axis=0))


def _red_block(a, red, y0, y1):
    seg = red[y0:y1 + 1]
    ys, xs = np.nonzero(seg)
    if len(xs) < 40:
        return None
    return {"x": int(xs.min()), "y": int(ys.min() + y0), "w": int(xs.max() - xs.min() + 1),
            "h": int(ys.max() - ys.min() + 1),
            "color": _hex(np.median(a[y0:y1 + 1][seg], axis=0))}


def _solid_white(white, y0, y1, min_w=80, min_h=12, max_h=70, col_thr=0.5, dens_thr=0.6):
    """头部里的实心白块（搜索框）：行带里逐列统计白占比，找又宽又实的那块"""
    best = None
    seg = white[y0:y1 + 1]
    for (rs, re) in _runs(seg.sum(axis=1) > 30, min_len=min_h):
        band = seg[rs:re + 1]
        if float(band.mean()) > 0.8:          # 整条都是白的行带是底色，不是框
            continue
        cols = band.mean(axis=0) >= col_thr   # 框里有字，占比不必到 1
        for (cs, ce) in _runs(cols, min_len=min_w):
            box = _rect(cs, rs + y0, ce, re + y0)
            if box["h"] > max_h or box["w"] > 0.9 * white.shape[1]:
                continue
            dens = float(band[:, cs:ce + 1].mean())
            if dens < dens_thr:
                continue
            area = box["w"] * box["h"]
            if best is None or area > best[0]:
                best = (area, box)
    return best[1] if best else None


def perceive(path):
    """感知层：段、分隔线、列分隔线、非白块、文字行、红块、白块、底色"""
    a = _load(path)
    H, W, _ = a.shape
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    lum = (r * 299 + g * 587 + b * 114) // 1000
    white = (r > 232) & (g > 232) & (b > 232)
    nonwhite = ~white
    blue = (b - r > 40) & (b > 140)
    red = (r - g > 60) & (r - b > 60) & (r > 120)
    text = (lum < 150) | ((b - r > 50) & (b > 120) & (lum < 160))

    med = np.median(a, axis=1)                      # 每行中位色
    row_std = a.std(axis=1).mean(axis=1)             # 每行离散度
    acc = _accent(a, med, row_std)
    sep_mask = blue | (np.abs(a - acc).sum(axis=2) <= 45) if acc is not None else blue
    row_blue = sep_mask.mean(axis=1)

    # 段分隔线：整行偏蓝 + 整行同色 + 细 + 上下两边的颜色都跟它明显不同
    cand = _runs(row_blue > 0.9, min_len=1)
    seps = []
    for (s, e) in cand:
        if e - s + 1 > 8 or row_std[s:e + 1].max() > 25:
            continue
        mine = med[s:e + 1].mean(axis=0)
        up = med[max(0, s - 6)]
        dn = med[min(H - 1, e + 6)]
        if np.abs(mine - up).sum() > 60 and np.abs(mine - dn).sum() > 60:
            seps.append((s, e))

    segments, prev = [], 0
    for (s, e) in seps:
        if s - 1 >= prev:
            segments.append((prev, s - 1))
        prev = e + 1
    if prev <= H - 1:
        segments.append((prev, H - 1))

    out = {"w": W, "h": H, "segments": [],
           "seps": [{"y": int(s), "h": int(e - s + 1),
                     "color": _hex(np.median(a[s:e + 1].reshape(-1, 3), axis=0))} for s, e in seps]}
    for (y0, y1) in segments:
        seg = {"y0": int(y0), "y1": int(y1), "h": int(y1 - y0 + 1)}
        sub_sep = sep_mask[y0:y1 + 1]
        vsep = _runs(sub_sep.mean(axis=0) > 0.5, min_len=1)
        seg["vsep"] = [{"x": int(s), "w": int(e - s + 1),
                        "color": _hex(np.median(a[y0:y1 + 1, s:e + 1].reshape(-1, 3), axis=0))}
                       for s, e in vsep]
        rows = nonwhite[y0:y1 + 1].mean(axis=1)
        seg["blocks"] = []
        for (bs, be) in _runs(rows > 0.02, min_len=3):
            cols = nonwhite[bs + y0:be + y0 + 1].mean(axis=0)
            seg["blocks"].append({
                "y0": int(bs + y0), "y1": int(be + y0), "h": int(be - bs + 1),
                "density": round(float(rows[bs:be + 1].mean()), 3),
                "xruns": [{"x": int(s), "w": int(e - s + 1),
                           "density": round(float(cols[s:e + 1].mean()), 3)}
                          for s, e in _runs(cols > 0.02, min_len=3, gap=6)]})
        seg["bg"] = _flat_bg(a, y0, y1)
        seg["row_std"] = round(float(row_std[y0:y1 + 1].mean()), 1)
        seg["flat_ratio"] = round(float((row_std[y0:y1 + 1] < 12).mean()), 3)
        seg["red"] = _red_block(a, red, y0, y1)
        seg["white_box"] = _solid_white(white, y0, y1)
        out["segments"].append(seg)

    out["_a"], out["_text"], out["_nonwhite"] = a, text, nonwhite
    out["_red"], out["_white"], out["_med"] = red, white, med
    return out




def _accent(a, med, row_std):
    """主题色：细、整行同色、与上下都不同的那些行里出现最多的那个颜色"""
    H = a.shape[0]
    cands = []
    for (s, e) in _runs(row_std < 25, min_len=1):
        y = s
        while y <= e:
            z = y
            while z + 1 <= e and np.abs(med[z + 1] - med[y]).sum() <= 40:
                z += 1
            if z - y + 1 <= 8:
                mine = med[y:z + 1].mean(axis=0)
                up = med[max(0, y - 6)]
                dn = med[min(H - 1, z + 6)]
                if np.abs(mine - up).sum() > 60 and np.abs(mine - dn).sum() > 60:
                    cands.append(mine)
            y = z + 1
    if len(cands) < 2:
        return None
    best, best_n = None, 0
    for c in cands:
        n = sum(1 for d in cands if np.abs(c - d).sum() <= 40)
        if n > best_n:
            best, best_n = c, n
    if best is None or best_n < 2:
        return None
    if float((np.abs(a - best).sum(axis=2) <= 45).mean()) > 0.25:   # 整页底色不算主题色
        return None
    return best


def _banner_start(per, y_lo, y_hi):
    """轮播图从哪一行开始：整行几乎全变的那条横边，上面是界面、下面是大图；取最后一条"""
    a = per["_a"]
    edge = (np.abs(a[1:] - a[:-1]).sum(axis=2) > 40).mean(axis=1)
    best = None
    for y in range(max(y_lo, 20), min(y_hi - 60, len(edge))):
        if edge[y] <= 0.85:
            continue
        above = edge[max(0, y - 20):y]
        below = edge[y + 1:y + 121]
        if len(above) >= 10 and (float(above.mean()) > 0.15 or float(above.max()) > 0.25):
            continue                                   # 上面还是照片：这是照片里的横线
        if len(below) >= 60 and float(below.mean()) > 0.05:
            best = y + 1
    return best


def _header_band(per, s0):
    """头部条带 (起, 止)：浅蓝 → 整行横边 → 底色色相，三档里取第一个认得出的"""
    med = per["_med"]
    y0, y1 = s0["y0"], s0["y1"]
    sub = med[y0:y1 + 1]
    light = (sub[:, 2] - sub[:, 0] > 25) & (sub[:, 2] > 190)
    runs = _runs(light, min_len=10, gap=8)
    b = _banner_start(per, y0, y1)
    if runs:
        hs, he = runs[0][0] + y0, runs[0][1] + y0
        if b is None or he >= b - 4:                   # 浅蓝带一直铺到轮播图跟前才算数
            return hs, he
    if b is not None and b - y0 >= 20 and y1 - b >= 60:
        return y0, b - 1
    if runs:
        return runs[0][0] + y0, runs[0][1] + y0
    c0 = med[y0]
    ch0 = c0 - c0.mean()
    n0 = float(np.abs(ch0).sum())
    if n0 >= 15:
        ch = sub - sub.mean(axis=1, keepdims=True)
        n = np.abs(ch).sum(axis=1)
        cos = (ch * ch0).sum(axis=1) / (n * n0 + 1e-6)
        same = (n >= 15) & (cos > 0.8)
    else:
        same = np.abs(sub - c0).sum(axis=1) <= 40
    runs = _runs(same, min_len=10, gap=8)
    if runs:
        return runs[0][0] + y0, runs[0][1] + y0
    return None


def _ink_block(a, mask, y0, y1, x0, x1, min_h=10):
    """掩码里最大的一块：按行带 + 列带切，返回矩形与墨色"""
    sub = mask[y0:y1 + 1, x0:x1 + 1]
    best = None
    for (rs, re) in _runs(sub.sum(axis=1) > 0, min_len=3, gap=4):
        band = sub[rs:re + 1]
        for (cs, ce) in _runs(band.sum(axis=0) > 0, min_len=3, gap=8):
            h, w = re - rs + 1, ce - cs + 1
            if h < min_h or w * h < 500:
                continue
            if best is None or w * h > best[0]:
                best = (w * h, _rect(x0 + cs, y0 + rs, x0 + ce, y0 + re))
    if not best:
        return None
    r = best[1]
    r["color"] = _ink_color(a[r["y"]:r["y"] + r["h"], r["x"]:r["x"] + r["w"]],
                            mask[r["y"]:r["y"] + r["h"], r["x"]:r["x"] + r["w"]])
    return r


def _head_ink_block(per, band, nav):
    """头部里除导航条、新闻栏、搜索框之外最大的那块墨色（LOGO 不是红色时用）"""
    a = per["_a"]
    y0, y1 = band["y0"], band["y1"]
    bg = np.median(a[y0:y1 + 1].reshape(-1, 3), axis=0)
    mask = np.abs(a - bg).sum(axis=2) > 60
    mask[:y0] = False
    mask[y1 + 1:] = False
    if nav:
        mask[nav["y1"] + 1:y1 + 1, :] = False                      # 导航条以下（新闻栏）不算
        mask[nav["y0"]:nav["y1"] + 1, nav["x"]:nav["x"] + nav["w"]] = False
    wb = band.get("white_box")
    if wb:
        mask[wb["y"]:wb["y"] + wb["h"], wb["x"]:wb["x"] + wb["w"]] = False
    return _ink_block(a, mask, y0, y1, 0, per["w"] - 1)


def _footer_text(per, seg):
    """页脚那行字：红块优先；不是红色就按「与底色明显不同」找，深底白字也认"""
    if seg["red"]:
        return seg["red"]
    a = per["_a"]
    y0, y1 = seg["y0"], seg["y1"]
    bg = np.median(a[y0:y1 + 1].reshape(-1, 3), axis=0)
    ink = np.abs(a[y0:y1 + 1] - bg).sum(axis=2) > 60
    rows = _runs(ink.sum(axis=1) > 0, min_len=3, gap=3)
    if not rows:
        return None
    s, e = rows[0]
    cols = _runs(ink[s:e + 1].sum(axis=0) > 0, min_len=1)
    if not cols:
        return None
    return {"y0": int(y0 + s), "y1": int(y0 + e), "x": int(cols[0][0]),
            "w": int(cols[-1][1] - cols[0][0] + 1),
            "color": _hex(np.median(a[y0 + s:y0 + e + 1][ink[s:e + 1]], axis=0))}


def _is_footer(seg, last):
    """页脚段：最后一段、没有列分隔线、底色干净、不是滚动图那种并排大图"""
    if not last or len(seg["vsep"]) >= 2:
        return False
    if seg["flat_ratio"] < 0.3:
        return False
    wide = sum(len([xr for xr in blk["xruns"] if xr["w"] >= 60]) for blk in seg["blocks"])
    if wide >= 2 and any(blk["h"] >= 40 for blk in seg["blocks"]):
        return False
    return bool(seg["blocks"]) or seg["red"] is not None


def _nav_by_clusters(per, band):
    """导航兜底：先按「与头部左侧底色不同」找出横向条带，取墨量最大的那条（LOGO 那块不算），
    条带里整列都是墨的窄竖线就是分项线；没有竖线就按文字簇切项"""
    a = per["_a"]
    y0, y1 = band["y0"], band["y1"]
    ref = np.median(a[y0:y1 + 1, 0:60], axis=1, keepdims=True)      # 每行左侧底色（渐变也能减掉）
    tmask = per["_text"][y0:y1 + 1] & (np.abs(a[y0:y1 + 1] - ref).sum(axis=2) > 30)
    for key in ("red", "white_box"):
        rb = band.get(key)
        if rb:
            ry0, rx0 = max(0, rb["y"] - y0), rb["x"]
            tmask[ry0:ry0 + rb["h"], rx0:rx0 + rb["w"]] = False
    ink = tmask.sum(axis=1)
    if not ink.any():
        return None
    top = int(np.argmax(ink))
    thr = max(4.0, 0.004 * float(ink.max()))
    s = e = top
    while s - 1 >= 0 and ink[s - 1] >= thr:
        s -= 1
    while e + 1 < len(ink) and ink[e + 1] >= thr:
        e += 1
    diff = np.abs(a[y0 + s:y0 + e + 1] - ref[s:e + 1]).sum(axis=2) > 30
    for key in ("red", "white_box"):
        rb = band.get(key)
        if rb and rb["y"] <= y0 + e and rb["y"] + rb["h"] - 1 >= y0 + s:
            ry0 = max(0, rb["y"] - y0 - s)
            ry1 = min(e - s + 1, rb["y"] + rb["h"] - y0 - s)
            diff[ry0:ry1, rb["x"]:rb["x"] + rb["w"]] = False
    bars = _runs(diff.mean(axis=0) > 0.2, min_len=20, gap=4)
    if not bars:
        return None
    mass = [int(tmask[s:e + 1, b0:b1 + 1].sum()) for b0, b1 in bars]
    k = int(np.argmax(mass))
    bx0, bx1 = bars[k]
    for j in range(k - 1, -1, -1):                                  # 紧挨着的条目并进来
        if bx0 - bars[j][1] > 60:
            break
        bx0 = bars[j][0]
    for j in range(k + 1, len(bars)):
        if bars[j][0] - bx1 > 60:
            break
        bx1 = bars[j][1]
    sub_ink = tmask[:, bx0:bx1 + 1].sum(axis=1)                     # 条带自己的行范围
    top = int(np.argmax(sub_ink))
    thr = max(4.0, 0.004 * float(sub_ink.max()))
    s = e = top
    while s - 1 >= 0 and sub_ink[s - 1] >= thr:
        s -= 1
    while e + 1 < len(sub_ink) and sub_ink[e + 1] >= thr:
        e += 1
    ny0, ny1 = s + y0, e + y0
    sub = a[ny0:ny1 + 1, bx0:bx1 + 1]
    local = np.abs(sub - np.median(sub.reshape(-1, 3), axis=0)).sum(axis=2) > 60
    lines = [(cs, ce) for cs, ce in _runs(local.mean(axis=0) > 0.8, min_len=1) if ce - cs + 1 <= 4]
    if len(lines) >= 4:
        edges = [lines[0][0]] + [(cs + ce) // 2 for cs, ce in lines[1:-1]] + [lines[-1][1]]
        items = []
        for q in range(len(edges) - 1):
            ix0, ix1 = edges[q], edges[q + 1]
            if ix1 - ix0 < 20:
                continue
            inner = local[:, ix0:ix1 + 1].copy()
            for (cs, ce) in lines:
                if ix0 <= cs <= ix1:
                    inner[:, max(0, cs - ix0):ce - ix0 + 1] = False
            item = {"x": int(bx0 + ix0), "w": int(ix1 - ix0 + 1),
                    "color": _ink_color(sub[:, ix0:ix1 + 1], inner)}
            tcols = _runs(inner.sum(axis=0) > 0, min_len=2)
            if tcols:
                item["text_x"] = int(bx0 + ix0 + tcols[0][0])
                item["text_w"] = int(tcols[-1][1] - tcols[0][0] + 1)
            items.append(item)
        if len(items) >= 3:
            return {"y0": int(ny0), "y1": int(ny1), "x": int(bx0 + edges[0]),
                    "w": int(edges[-1] - edges[0] + 1), "border_y": int(ny1), "items": items}
    sel = local.copy()
    sel[sel.mean(axis=1) > 0.8, :] = False                           # 整行都是墨的是横边框
    clusters = [(cs, ce) for cs, ce in _runs(sel.sum(axis=0) > 0, min_len=4, gap=14) if ce - cs + 1 >= 20]
    if len(clusters) < 3:
        return None
    items = [{"x": int(bx0 + cs), "w": int(ce - cs + 1), "text_x": int(bx0 + cs), "text_w": int(ce - cs + 1),
              "color": _ink_color(sub[:, cs:ce + 1], sel[:, cs:ce + 1])} for cs, ce in clusters]
    return {"y0": int(ny0), "y1": int(ny1), "x": int(bx0 + clusters[0][0]),
            "w": int(clusters[-1][1] - clusters[0][0] + 1), "border_y": int(ny1), "items": items}


def _nav_items(per, band):
    """头部里的导航：文字簇定条带位置，条带最暗的那一行是下边框，边框上的断口就是分项线

    band = {"y0","y1","red","white_box"}，只覆盖头部那一条
    """
    a, text = per["_a"], per["_text"]
    y0, y1 = band["y0"], band["y1"]
    tmask = text[y0:y1 + 1].copy()
    for key in ("red", "white_box"):          # LOGO 红字、搜索框里的字都不算导航
        rb = band.get(key)
        if rb:
            ry0, rx0 = max(0, rb["y"] - y0), rb["x"]
            tmask[ry0:ry0 + rb["h"], rx0:rx0 + rb["w"]] = False
    rows = _runs(tmask.sum(axis=1) > 0, min_len=3)
    if not rows:
        return None
    best = max(rows, key=lambda rr: int(tmask[rr[0]:rr[1] + 1].sum()))
    ny0, ny1 = best[0] + y0, best[1] + y0
    # 条带外框：与头部左侧渐变底色明显不同的列
    ref = np.median(a[ny0:ny1 + 1, 0:60], axis=1, keepdims=True)
    diff = (np.abs(a[ny0:ny1 + 1] - ref).sum(axis=2) > 30).mean(axis=0) > 0.2
    bars = _runs(diff, min_len=20, gap=4)
    if not bars:
        return _nav_by_clusters(per, band)
    bar = max(bars, key=lambda rr: int(tmask[ny0 - y0:ny1 - y0 + 1, rr[0]:rr[1] + 1].sum()))
    bx0, bx1 = bar
    sub = a[ny0:ny1 + 1, bx0:bx1 + 1]
    lum = np.median(sub.mean(axis=2), axis=1)          # 逐行中位亮度
    best_row, best_gaps = None, None
    for i in np.argsort(lum)[:6]:                      # 从最暗的行往下找，第一条有断口的就是下边框
        row = sub[int(i)]
        med = np.median(row, axis=0)
        # 断口 = 比边框浅的窄列；压到边框上的深色文字不算
        gapm = (np.abs(row - med).sum(axis=1) > 25) & (row.mean(axis=1) > med.mean() + 30)
        gaps = [(s, e) for s, e in _runs(gapm, min_len=2, gap=2)
                if s > 2 and e < len(row) - 3 and e - s + 1 <= 12]
        if len(gaps) >= 2:
            best_row, best_gaps = int(i), gaps
            break
    if not best_gaps:
        return _nav_by_clusters(per, band)
    bot, gaps = best_row, best_gaps
    edges = [0] + [(g[0] + g[1]) // 2 for g in gaps] + [len(sub[0]) - 1]
    inner = [r for r in range(ny0, ny1 + 1) if abs(r - (ny0 + bot)) > 2]
    items = []
    for i in range(len(edges) - 1):
        ix0, ix1 = edges[i], edges[i + 1]
        sel = tmask[[r - y0 for r in inner], bx0 + ix0:bx0 + ix1 + 1]
        tcols = _runs(sel.sum(axis=0) > 0, min_len=2)
        item = {"x": int(bx0 + ix0), "w": int(ix1 - ix0 + 1),
                "color": _ink_color(a[inner][:, bx0 + ix0:bx0 + ix1 + 1], sel)}
        if tcols:
            item["text_x"] = int(bx0 + ix0 + tcols[0][0])
            item["text_w"] = int(tcols[-1][1] - tcols[0][0] + 1)
        items.append(item)
    return {"y0": int(ny0), "y1": int(ny1), "x": int(bx0), "w": int(bx1 - bx0 + 1),
            "border_y": int(ny0 + bot), "items": items}


def _text_band(a, text, x0, x1, ya, yb, pick="first"):
    """在 [ya,yb] 行、列 [x0,x1] 里找文字行带；pick=first 取最上，last 取最下"""
    if yb - ya < 3:
        return None
    sub = text[ya:yb + 1, x0:x1 + 1]
    bands = [(s + ya, e + ya) for s, e in _runs(sub.sum(axis=1) > 0, min_len=3, gap=3)]
    if not bands:
        return None
    s, e = bands[0] if pick == "first" else bands[-1]
    cols = text[s:e + 1, x0:x1 + 1].sum(axis=0) > 0
    cs = _runs(cols, min_len=1)
    if not cs:
        return None
    return {"y0": int(s), "y1": int(e), "x": int(x0 + cs[0][0]),
            "w": int(cs[-1][1] - cs[0][0] + 1),
            "color": _ink_color(a[s:e + 1, x0:x1 + 1], text[s:e + 1, x0:x1 + 1])}


def _columns(per, seg):
    """内容栏：竖直分隔线切列；列首是标题、列尾是 More，中间是图片或正文"""
    a, text, nonwhite = per["_a"], per["_text"], per["_nonwhite"]
    y0, y1 = seg["y0"], seg["y1"]
    vs = sorted(seg["vsep"], key=lambda v: v["x"])
    edges = [(-1, 0)] + [(v["x"], v["x"] + v["w"]) for v in vs] + [(per["w"] - 1, per["w"])]
    cols = []
    for i in range(len(edges) - 1):
        x0, x1 = int(edges[i][1]), int(edges[i + 1][0] - 1)
        if x1 - x0 < 40:
            continue
        col = {"x0": x0, "x1": x1, "w": x1 - x0 + 1}
        sub = nonwhite[y0:y1 + 1, x0:x1 + 1]
        rowd = sub.mean(axis=1)
        img_band = None
        for (s, e) in _runs(rowd > 0.25, min_len=8, gap=4):
            if e - s + 1 >= 40:                       # 矮的是文字行，高的是图片
                img_band = (s + y0, e + y0)
                break
        img = None
        if img_band:
            bs, be = img_band
            cd = nonwhite[bs:be + 1, x0:x1 + 1].mean(axis=0)
            tight = _runs(cd > 0.7, min_len=30)
            if tight:
                ix0, ix1 = tight[0][0], tight[-1][1]
                while ix0 - 1 >= 0 and cd[ix0 - 1] > 0.2:      # 往两侧扩到图片白底为止
                    ix0 -= 1
                while ix1 + 1 < len(cd) and cd[ix1 + 1] > 0.2:
                    ix1 += 1
                rr = nonwhite[bs:be + 1, x0 + ix0:x0 + ix1 + 1].mean(axis=1)
                rows = _runs(rr > 0.3, min_len=20, gap=4)
                if rows:
                    img = _rect(x0 + ix0, bs + rows[0][0], x0 + ix1, bs + rows[-1][1])
        col["image"] = img
        top = img["y"] if img else y1
        bot = img["y"] + img["h"] - 1 if img else y0
        col["title"] = _text_band(a, text, x0, x1, y0, (img["y"] - 1) if img else y1, "first")
        col["more"] = _text_band(a, text, x0, x1, (bot + 1) if img else y0, y1, "last")
        if col["title"] and col["more"]:
            b0, b1 = col["title"]["y1"] + 1, col["more"]["y0"] - 1
            col["body"] = {"y0": int(b0), "y1": int(b1)} if b1 - b0 >= 20 else None
            if col["body"]:
                tb = text[b0:b1 + 1, x0:x1 + 1].copy()
                if img:                                   # 图片那块的像素不算正文墨色
                    tb[:, max(0, img["x"] - x0):img["x"] - x0 + img["w"]] = False
                col["body"]["color"] = _ink_color(a[b0:b1 + 1, x0:x1 + 1], tb)
                col["body"]["lines"] = [{"y0": int(s + b0), "y1": int(e + b0)}
                                        for s, e in _runs(tb.sum(axis=1) > 0, min_len=3, gap=3)]
        cols.append(col)
    return cols


def _scroll_items(per, seg):
    """滚动图：按 x 切成几块，每块取自己在整段里的 y 范围"""
    items = []
    blocks = [blk for blk in seg["blocks"] if blk["h"] >= 40]
    if not blocks:
        return items
    big = max(blocks, key=lambda blk: blk["h"])
    for xr in big["xruns"]:
        if xr["w"] < 60:
            continue
        sub = per["_nonwhite"][seg["y0"]:seg["y1"] + 1, xr["x"]:xr["x"] + xr["w"]]
        ys = np.nonzero(sub.sum(axis=1) > 0)[0]
        if len(ys) == 0:
            continue
        items.append(_rect(xr["x"], seg["y0"] + int(ys.min()), xr["x"] + xr["w"] - 1,
                           seg["y0"] + int(ys.max())))
    return items


def plan(per):
    """规划层：把感知结果归成五段语义结构；认不出来就返回 None"""
    segs, seps = per["segments"], per["seps"]
    if len(segs) < 3:
        return None
    # 新闻栏上边框这类线会把头部和轮播切开：头部太矮、下一段是大图就并回第一段
    if len(segs) >= 4 and segs[0]["h"] < 200 and segs[1]["h"] >= 200 and \
            float(per["_nonwhite"][segs[1]["y0"]:segs[1]["y1"] + 1].mean()) > 0.3:
        merged = {"y0": segs[0]["y0"], "y1": segs[1]["y1"],
                  "h": segs[1]["y1"] - segs[0]["y0"] + 1}
        segs, seps = [merged] + segs[2:], seps[1:]
    # 第一段里藏着「头部 + 轮播」：头部按浅蓝 → 整行横边 → 底色色相三档判
    s0 = segs[0]
    band = _header_band(per, s0)
    if not band:
        return None
    hs, he = band
    if s0["y1"] - he < 60:
        return None
    a = per["_a"]
    header = {"y0": int(hs), "y1": int(he), "h": int(he - hs + 1),
              "bg_top": _hex(np.median(a[hs:hs + 3].reshape(-1, 3), axis=0)),
              "bg_bottom": _hex(np.median(a[he - 3:he + 1].reshape(-1, 3), axis=0))}
    photo = per["_nonwhite"]
    b = _banner_start(per, hs, s0["y1"])
    if b is not None and abs(b - (he + 1)) <= 4:
        band_rows = []                       # 头部条带一直铺到轮播图跟前
    else:
        band_rows = [y for y in range(he + 1, s0["y1"] + 1) if photo[y].mean() < 0.5]
    banner = {"y0": int(band_rows[0]) if band_rows else int(he + 1), "y1": int(s0["y1"]),
              "h": int(s0["y1"] - (band_rows[0] if band_rows else he + 1) + 1)}

    spec = {"w": per["w"], "h": per["h"], "seps": seps, "header": header, "banner": banner}
    for seg in segs[1:]:
        wide = sum(len([xr for xr in blk["xruns"] if xr["w"] >= 60]) for blk in seg["blocks"])
        if len(seg["vsep"]) >= 2:
            spec["columns"] = {"y0": seg["y0"], "y1": seg["y1"], "h": seg["h"], "bg": seg["bg"],
                               "vsep": seg["vsep"], "cols": _columns(per, seg)}
        elif wide >= 2 and any(blk["h"] >= 40 for blk in seg["blocks"]):
            spec["scroll"] = {"y0": seg["y0"], "y1": seg["y1"], "h": seg["h"], "bg": seg["bg"],
                              "items": _scroll_items(per, seg)}
        elif _is_footer(seg, seg is segs[-1]):
            txt = _footer_text(per, seg)
            if txt:
                spec["footer"] = {"y0": seg["y0"], "y1": seg["y1"], "h": seg["h"], "bg": seg["bg"],
                                  "text": txt}
    if not all(k in spec for k in ("columns", "scroll", "footer")):
        return None
    white_box = _solid_white(per["_white"], hs, he) or \
        _solid_white(per["_white"], hs, he, min_w=60, col_thr=0.3, dens_thr=0.45)
    head_band = {"y0": int(hs), "y1": int(he),
                 "red": _red_block(a, per["_red"], hs, he),
                 "white_box": white_box}
    nav = _nav_items(per, head_band)
    spec["header"]["logo"] = head_band["red"] or _head_ink_block(per, head_band, nav)
    spec["header"]["search"] = head_band["white_box"]
    spec["header"]["nav"] = nav
    if not nav:
        return None
    return spec


def analyze(path):
    """效果图路径 → 布局规格；认不出五段结构就返回 None"""
    try:
        return plan(perceive(path))
    except Exception:
        return None


_CACHE = {}


def find_spec(base_dir, limit=3):
    """在目录根部找一张能认出版式的效果图；认不出返回 None"""
    if not base_dir or not os.path.isdir(base_dir):
        return None
    cands = []
    for name in sorted(os.listdir(base_dir)):
        p = os.path.join(base_dir, name)
        if os.path.isfile(p) and name.lower().endswith(IMG_EXT):
            cands.append(p)
    for p in cands[:limit]:
        key = (os.path.normcase(p), os.path.getmtime(p))
        if key not in _CACHE:
            _CACHE[key] = analyze(p)
        if _CACHE[key]:
            return _CACHE[key]
    return None


if __name__ == "__main__":
    import json
    import sys

    src = sys.argv[1] if len(sys.argv) > 1 else r"G:\小作业\模拟题1\路通汽车公司.jpg"
    got = analyze(src)
    print(json.dumps(got, ensure_ascii=False, indent=1) if got else "None")
