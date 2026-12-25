# -*- coding: utf-8 -*-
"""问答历史、连续追问截图副本、API token 用量与费用估算（纯标准库）。

文件都放工具目录（离线、本地）：
- ai浮窗_qa_history.jsonl   每次问答一行，存问题、回答、模型、用时、token 与估算费用
- ai浮窗_api_usage.jsonl    每次联网调用的 token 用量（用于今日/本月/累计统计与提醒）
- ai浮窗_qa_shots/         截图副本，供历史查看和连续追问引用
"""
import datetime
import json
import os
import shutil
import threading
import time
import uuid


HISTORY_FILE = "ai浮窗_qa_history.jsonl"
USAGE_FILE = "ai浮窗_api_usage.jsonl"
SHOT_DIR = "ai浮窗_qa_shots"
DEFAULT_BUDGET = 10.0
MAX_SHOTS = 80
BEIJING = datetime.timezone(datetime.timedelta(hours=8), "Asia/Shanghai")
_LOCK = threading.Lock()

# DeepSeek 官方价（人民币 / 百万 tokens，2026-12-14 档位）。高峰：北京时间周一至周五
# 9:00-12:00、14:00-18:00；其余为空闲价。法定节假日调休需以官网账单为准。
PRICING = {
    "deepseek-flash": {
        "peak": {"cache_hit": 0.04, "cache_miss": 2.00, "output": 8.00},
        "off": {"cache_hit": 0.02, "cache_miss": 1.00, "output": 4.00},
    },
    "deepseek-v4-pro": {
        "peak": {"cache_hit": 0.30, "cache_miss": 9.00, "output": 27.00},
        "off": {"cache_hit": 0.15, "cache_miss": 4.50, "output": 13.50},
    },
}


def _append_jsonl(path, entry):
    with _LOCK:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")


def _read_jsonl(path):
    if not os.path.isfile(path):
        return []
    items = []
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                    if isinstance(d, dict):
                        items.append(d)
                except Exception:
                    continue
    except OSError:
        return []
    return items


def history_path(tool_dir):
    return os.path.join(tool_dir, HISTORY_FILE)


def usage_path(tool_dir):
    return os.path.join(tool_dir, USAGE_FILE)


def shot_dir(tool_dir):
    return os.path.join(tool_dir, SHOT_DIR)


def save_shot_copy(tool_dir, source_path, ts=None):
    """保存本次截图的独立副本（防止下一次截图覆盖，供历史/继续追问引用）。"""
    if not source_path or not os.path.isfile(source_path):
        return ""
    folder = shot_dir(tool_dir)
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(ts or time.time()))
    ext = os.path.splitext(source_path)[1].lower() or ".png"
    target = os.path.join(folder, "shot_%s_%s%s" % (stamp, uuid.uuid4().hex[:6], ext))
    try:
        shutil.copy2(source_path, target)
    except OSError:
        return ""
    # 只保留最近若干张截图副本
    try:
        files = [os.path.join(folder, n) for n in os.listdir(folder)
                 if os.path.isfile(os.path.join(folder, n))]
        files.sort(key=os.path.getmtime, reverse=True)
        for old in files[MAX_SHOTS:]:
            try:
                os.remove(old)
            except OSError:
                pass
    except OSError:
        pass
    return target


def append_history(tool_dir, entry):
    """写入一条问答历史，返回写入的字典。"""
    e = dict(entry or {})
    e.setdefault("ts", time.time())
    e.setdefault("question", "")
    e.setdefault("answer", "")
    e.setdefault("mode", "offline")
    e.setdefault("model", "")
    e.setdefault("usage", {})
    e.setdefault("cost_cny", None)
    e.setdefault("latency", 0)
    e.setdefault("image", "")
    e.setdefault("cancelled", False)
    _append_jsonl(history_path(tool_dir), e)
    return e


def load_history(tool_dir, limit=200):
    """返回按时间倒序（新的在前）的问答历史。"""
    items = _read_jsonl(history_path(tool_dir))
    items.sort(key=lambda d: float(d.get("ts") or 0), reverse=True)
    return items[:max(1, int(limit or 200))]


def clear_history(tool_dir):
    for p in (history_path(tool_dir), usage_path(tool_dir)):
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass
    folder = shot_dir(tool_dir)
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


def pricing_for_model(model):
    low = str(model or "").lower()
    if "v4-pro" in low or "deepseek-reasoner" in low:
        return "deepseek-v4-pro", PRICING["deepseek-v4-pro"]
    if "flash" in low or "deepseek-chat" in low:
        return "deepseek-flash", PRICING["deepseek-flash"]
    return "", None


def is_peak(ts=None):
    """北京时间工作日 9-12、14-18 为高峰（不含法定节假日调休，仅用于估算）。"""
    dt = datetime.datetime.fromtimestamp(float(ts if ts is not None else time.time()), BEIJING)
    if dt.weekday() >= 5:
        return False
    return (9 <= dt.hour < 12) or (14 <= dt.hour < 18)


def _to_int(value):
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def estimate_cost(model, usage, ts=None):
    """估算一次调用的人民币费用，返回 (cost_cny|None, detail)。"""
    key, table = pricing_for_model(model)
    peak = is_peak(ts)
    if not table:
        return None, {"model_key": key, "peak": peak, "note": "未知模型，未估算费用"}
    u = usage if isinstance(usage, dict) else {}
    prompt = _to_int(u.get("prompt_tokens"))
    hit = _to_int(u.get("prompt_cache_hit_tokens"))
    miss = _to_int(u.get("prompt_cache_miss_tokens"))
    completion = _to_int(u.get("completion_tokens"))
    if hit == 0 and miss == 0:
        miss = prompt
    elif miss == 0 and prompt > hit:
        miss = prompt - hit
    price = table["peak" if peak else "off"]
    cost = (hit * price["cache_hit"] + miss * price["cache_miss"] + completion * price["output"]) / 1000000.0
    return round(cost, 6), {
        "model_key": key, "peak": peak,
        "cache_hit_tokens": hit, "cache_miss_tokens": miss,
        "completion_tokens": completion, "price": price, "cost_cny": round(cost, 6),
    }


def record_usage(tool_dir, entry):
    e = dict(entry or {})
    e.setdefault("ts", time.time())
    if e.get("cost_cny") is None:
        e["cost_cny"], _detail = estimate_cost(e.get("model"), e.get("usage") or {}, e["ts"])
    _append_jsonl(usage_path(tool_dir), e)
    return e


def load_usage(tool_dir):
    return _read_jsonl(usage_path(tool_dir))


def _empty_bucket():
    return {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
            "total_tokens": 0, "cost_cny": 0.0, "unknown_cost_calls": 0}


def summarize_usage(tool_dir, now=None):
    """返回 {'today': {...}, 'month': {...}, 'all': {...}} 的调用次数/token/估算费用。"""
    now = float(now if now is not None else time.time())
    now_dt = datetime.datetime.fromtimestamp(now, BEIJING)
    out = {"today": _empty_bucket(), "month": _empty_bucket(), "all": _empty_bucket()}
    for entry in load_usage(tool_dir):
        try:
            ts = float(entry.get("ts") or 0)
            dt = datetime.datetime.fromtimestamp(ts, BEIJING)
        except Exception:
            continue
        buckets = [out["all"]]
        if dt.strftime("%Y-%m") == now_dt.strftime("%Y-%m"):
            buckets.append(out["month"])
        if dt.date() == now_dt.date():
            buckets.append(out["today"])
        u = entry.get("usage") if isinstance(entry.get("usage"), dict) else {}
        prompt = _to_int(u.get("prompt_tokens"))
        completion = _to_int(u.get("completion_tokens"))
        total = _to_int(u.get("total_tokens")) or (prompt + completion)
        cost = entry.get("cost_cny")
        for b in buckets:
            b["calls"] += 1
            b["prompt_tokens"] += prompt
            b["completion_tokens"] += completion
            b["total_tokens"] += total
            if isinstance(cost, (int, float)):
                b["cost_cny"] += float(cost)
            else:
                b["unknown_cost_calls"] += 1
    for b in out.values():
        b["cost_cny"] = round(b["cost_cny"], 6)
    return out


def format_cny(cost):
    if cost is None:
        return "未知"
    try:
        c = float(cost)
    except (TypeError, ValueError):
        return "未知"
    if abs(c) < 1.0:
        return "¥%.4f" % c
    return "¥%.2f" % c


def get_budget(cfg):
    try:
        v = float((cfg or {}).get("online_budget_cny", DEFAULT_BUDGET))
    except (TypeError, ValueError):
        v = DEFAULT_BUDGET
    return v if v > 0 else 0.0


def budget_notice(summary, budget):
    """返回本月费用提醒文字；未到提醒线返回空串。"""
    try:
        budget = float(budget)
    except (TypeError, ValueError):
        return ""
    if budget <= 0:
        return ""
    month = (summary or {}).get("month") or {}
    cost = float(month.get("cost_cny") or 0.0)
    if month.get("unknown_cost_calls"):
        # 有未知模型：不贸然判断，只给用量提示
        return ""
    if cost >= budget:
        return "⚠ 本月已用 %s，达到提醒线 %s" % (format_cny(cost), format_cny(budget))
    if cost >= budget * 0.8:
        return "本月已用 %s，接近提醒线 %s" % (format_cny(cost), format_cny(budget))
    return ""


def fmt_time(ts, fmt="%m-%d %H:%M:%S"):
    try:
        return datetime.datetime.fromtimestamp(float(ts), BEIJING).strftime(fmt)
    except Exception:
        return ""


def mode_label(mode):
    return {
        "online_vision": "联网·看图",
        "online": "联网",
        "offline": "本地离线",
        "online_cancelled": "联网·已取消",
    }.get(str(mode or ""), str(mode or "问答"))
