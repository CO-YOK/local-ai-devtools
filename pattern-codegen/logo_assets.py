# -*- coding: utf-8 -*-
"""LOGO 素材小工具：不依赖 Pillow，自动把带 logo/标志/标识 的 PSD 合成图导出为 PNG。

AI 浮窗以前只扫描浏览器能直接显示的图片，用户把 PSD 放进站点目录后
自动替换一直找不到 LOGO。这里用纯标准库读取 PSD 的合并图（8 位 RGB/灰度，
原始或 RLE 压缩），写成标准 PNG，供浮窗当作本地图片素材使用。

只做一件事：导出“合并后的可见画面”，不还原图层，不改动 PSD 文件。
"""
import os
import re
import struct
import time
import zlib

PSD_EXT = ".psd"
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif")
LOGO_WORDS = ("logo", "标志", "标识")
MARK_WORDS = ("logo-mark", "logo_mark", "logomark", "logo-icon", "logo_icon", "favicon",
              "-mark.", "_mark.", "brand-mark", "brand_mark")
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "ai浮窗_backup", ".vscode", ".idea",
             "ai浮窗_backup"}
MAX_PSD_BYTES = 120 * 1024 * 1024


def _png_chunk(tag, payload):
    return (struct.pack(">I", len(payload)) + tag + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))


def _pack_png(width, height, planes, gray=False, alpha=False):
    """planes: 每个通道一条完整像素数据（行优先）。写成标准 8 位 PNG 字节串。"""
    if gray:
        color_type = 4 if alpha else 0
        use = 2 if alpha else 1
    else:
        color_type = 6 if alpha else 2
        use = 4 if alpha else 3
    if len(planes) < use:
        raise ValueError("通道数量不足")
    n = width * height
    if use == 1:
        inter = planes[0]
    else:
        buf = bytearray(n * use)
        for c in range(use):
            buf[c::use] = planes[c]
        inter = bytes(buf)
    stride = width * use
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw += inter[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + _png_chunk(b"IEND", b""))


def _unpack_bits(row, need):
    """PSD RLE 一行按 PackBits 解码。"""
    out = bytearray()
    i, n = 0, len(row)
    while i < n:
        c = row[i]
        i += 1
        if c < 128:
            out += row[i:i + c + 1]
            i += c + 1
        elif c > 128:
            if i >= n:
                break
            out += bytes((row[i],)) * (257 - c)
            i += 1
        if len(out) >= need:
            break
    if len(out) < need:
        out += b"\x00" * (need - len(out))
    return bytes(out[:need])


def psd_to_png_bytes(path):
    """读取 PSD 合并图并返回 PNG 字节串。支持 8 位 RGB / 灰度，原始或 RLE。"""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 26 or data[:4] != b"8BPS":
        raise ValueError("不是 PSD 文件")
    version = int.from_bytes(data[4:6], "big")
    if version != 1:
        raise ValueError("暂不支持 PSB 大文档格式")
    channels = int.from_bytes(data[12:14], "big")
    rows = int.from_bytes(data[14:18], "big")
    cols = int.from_bytes(data[18:22], "big")
    depth = int.from_bytes(data[22:24], "big")
    mode = int.from_bytes(data[24:26], "big")
    if depth != 8 or mode not in (1, 3) or cols <= 0 or rows <= 0 or cols * rows > 80_000_000:
        raise ValueError("只支持 8 位 RGB/灰度 PSD")
    pos = 26
    for _ in range(3):                     # 颜色模式数据 / 图像资源 / 图层与蒙版
        if pos + 4 > len(data):
            raise ValueError("PSD 段落不完整")
        seg_len = int.from_bytes(data[pos:pos + 4], "big")
        pos += 4 + seg_len
        if pos > len(data):
            raise ValueError("PSD 段落越界")
    if pos + 2 > len(data):
        raise ValueError("缺少图像数据")
    compression = int.from_bytes(data[pos:pos + 2], "big")
    pos += 2
    pixel_count = cols * rows
    all_channels = channels if mode == 3 else max(channels, 1)
    # 合并图通道：RGB = 3；带透明 = 4。多余通道忽略了，只取前三/第一个和可能的透明通道。
    raw_planes = []
    if compression == 0:
        for c in range(all_channels):
            if pos + pixel_count > len(data):
                raise ValueError("PSD 原始图像数据不足")
            raw_planes.append(data[pos:pos + pixel_count])
            pos += pixel_count
    elif compression == 1:
        rows_total = rows * all_channels
        counts_end = pos + rows_total * 2
        if counts_end > len(data):
            raise ValueError("PSD RLE 行表不完整")
        counts = struct.unpack(">" + "H" * rows_total, data[pos:counts_end])
        pos = counts_end
        for c in range(all_channels):
            plane = bytearray()
            base = c * rows
            for r in range(rows):
                n = counts[base + r]
                if pos + n > len(data):
                    raise ValueError("PSD RLE 数据不足")
                plane += _unpack_bits(data[pos:pos + n], cols)
                pos += n
            raw_planes.append(bytes(plane[:pixel_count]))
    else:
        raise ValueError("暂不支持该 PSD 图像压缩方式（仅支持原始/RLE）")

    gray = mode == 1
    if gray:
        planes = [raw_planes[0]]
        has_alpha = all_channels >= 2 and len(raw_planes) >= 2
        if has_alpha:
            planes.append(raw_planes[1])
    else:
        if len(raw_planes) < 3:
            raise ValueError("RGB PSD 合并图不足 3 个通道")
        has_alpha = all_channels >= 4 and len(raw_planes) >= 4
        planes = raw_planes[:3] + ([raw_planes[3]] if has_alpha else [])
    return _pack_png(cols, rows, planes, gray=gray, alpha=has_alpha)


def _looks_like_logo(name):
    low = (name or "").lower()
    return any(w in low for w in LOGO_WORDS)


def _looks_like_mark(name):
    low = (name or "").lower()
    return any(w in low for w in MARK_WORDS)


def _newer_full_logo_exists(base, psd_path):
    """站点里是否已经有比这张 PSD 更新的完整组合 LOGO 图片（纯图形 mark 不算）。"""
    try:
        psd_mtime = os.path.getmtime(psd_path)
    except OSError:
        return False
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, base)
        depth = 0 if rel_dir == "." else len(rel_dir.replace("\\", "/").split("/"))
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS and depth < 2]
        for name in filenames:
            low = name.lower()
            if not low.endswith(IMAGE_EXTS) or not _looks_like_logo(name) or _looks_like_mark(name):
                continue
            fp = os.path.join(dirpath, name)
            if os.path.abspath(fp).lower() == os.path.abspath(psd_path).lower():
                continue
            try:
                if os.path.getmtime(fp) >= psd_mtime:
                    return True
            except OSError:
                continue
    return False


def find_logo_psds(watch_path, depth_limit=2, limit=8):
    """查找监听网页所在目录及两层子目录里的 LOGO PSD（文件名带 logo/标志/标识）。"""
    if not watch_path:
        return []
    base = os.path.dirname(os.path.abspath(watch_path))
    if not os.path.isdir(base):
        return []
    found = []
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, base)
        depth = 0 if rel_dir == "." else len(rel_dir.replace("\\", "/").split("/"))
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS and depth < depth_limit)
        for name in sorted(filenames):
            if not name.lower().endswith(PSD_EXT) or not _looks_like_logo(name):
                continue
            fp = os.path.join(dirpath, name)
            try:
                if not os.path.isfile(fp):
                    continue
                if os.path.getsize(fp) <= 128 or os.path.getsize(fp) > MAX_PSD_BYTES:
                    continue
                found.append(fp)
            except OSError:
                continue
            if len(found) >= limit:
                return found
    return found


def export_psd_logos(watch_path, log=None):
    """把站点目录里的 LOGO PSD 导出为同名 PNG（优先放进旁边的 images/）。

    目标 PNG 比 PSD 新时跳过，所以重复调用不会反复写文件。
    返回实际导出的 PNG 绝对路径列表；失败不抛异常，可选 log(msg) 记录。
    """
    base = os.path.dirname(os.path.abspath(watch_path)) if watch_path else ""
    results = []
    for psd in find_logo_psds(watch_path):
        try:
            if base and _newer_full_logo_exists(base, psd):
                continue
            stem = os.path.splitext(os.path.basename(psd))[0]
            psd_dir = os.path.dirname(psd)
            images_dir = os.path.join(base, "images")
            if os.path.abspath(psd_dir).lower() == os.path.abspath(base).lower() and os.path.isdir(images_dir):
                out_dir = images_dir
            else:
                out_dir = psd_dir
            target = os.path.join(out_dir, stem + ".png")
            if os.path.isfile(target) and os.path.getmtime(target) >= os.path.getmtime(psd):
                continue
            png = psd_to_png_bytes(psd)
            tmp = target + ".tmp"
            with open(tmp, "wb") as f:
                f.write(png)
            os.replace(tmp, target)
            results.append(target)
            if callable(log):
                try:
                    log("已自动把 PSD LOGO 导出为 PNG：" + os.path.relpath(target, base).replace("\\", "/"))
                except Exception:
                    pass
        except Exception as e:
            if callable(log):
                try:
                    log("PSD LOGO 自动导出失败 " + os.path.basename(psd) + "：" + str(e)[:160])
                except Exception:
                    pass
            continue
    return results


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        data = psd_to_png_bytes(p)
        out = os.path.splitext(p)[0] + ".test.png"
        with open(out, "wb") as f:
            f.write(data)
        print("OK", out, len(data))
