# -*- coding: utf-8 -*-
"""问答历史、费用估算与用量提醒回归测试。"""
import datetime
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qa_memory as qm

nfail = 0


def ck(name, cond, detail=""):
    global nfail
    if not cond:
        nfail += 1
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)[:200]) if detail and not cond else ""))


td = tempfile.mkdtemp(prefix="qa_memory_test_")
try:
    t_peak = datetime.datetime(2026, 12, 24, 10, 0, tzinfo=qm.BEIJING).timestamp()
    t_off = datetime.datetime(2026, 12, 24, 20, 0, tzinfo=qm.BEIJING).timestamp()
    u = {"prompt_tokens": 2000000, "prompt_cache_hit_tokens": 1000000,
         "prompt_cache_miss_tokens": 1000000, "completion_tokens": 1000000, "total_tokens": 3000000}
    peak_cost, dinfo = qm.estimate_cost("deepseek-flash", u, t_peak)
    off_cost, _ = qm.estimate_cost("deepseek-flash", u, t_off)
    ck("高峰/空闲费用按官方单价估算", abs(peak_cost - 10.04) < 1e-6 and abs(off_cost - 5.02) < 1e-6
       and dinfo["peak"] is True, (peak_cost, off_cost, dinfo))
    ck("周末按空闲价", qm.is_peak(datetime.datetime(2026, 12, 26, 10, 0, tzinfo=qm.BEIJING).timestamp()) is False)
    ck("未知模型不瞎算费用", qm.estimate_cost("some-other-model", u, t_peak)[0] is None)

    small = {"prompt_tokens": 74, "prompt_cache_hit_tokens": 0,
             "prompt_cache_miss_tokens": 74, "completion_tokens": 55, "total_tokens": 129}
    cost, _ = qm.estimate_cost("deepseek-flash", small, t_off)
    ck("小请求费用估算", cost is not None and cost > 0 and cost < 0.001, cost)
    ck("cny 格式", qm.format_cny(0.0004) == "¥0.0004" and qm.format_cny(2.5) == "¥2.50")

    qm.record_usage(td, {"ts": t_off, "model": "deepseek-flash", "usage": small,
                         "kind": "text", "cost_cny": cost})
    qm.record_usage(td, {"ts": t_off + 1, "model": "deepseek-flash", "usage": small,
                         "kind": "vision", "cost_cny": cost})
    s = qm.summarize_usage(td, now=t_off + 2)
    ck("今日/本月/累计汇总", s["today"]["calls"] == 2 and s["month"]["calls"] == 2
       and s["all"]["total_tokens"] == 258 and abs(s["all"]["cost_cny"] - 2 * cost) < 1e-6, s)
    old = datetime.datetime(2026, 11, 3, 22, 0, tzinfo=qm.BEIJING).timestamp()
    qm.record_usage(td, {"ts": old, "model": "deepseek-flash", "usage": small, "cost_cny": cost})
    s2 = qm.summarize_usage(td, now=t_off + 2)
    ck("跨月记录只计入累计", s2["month"]["calls"] == 2 and s2["all"]["calls"] == 3, s2)
    ck("费用提醒线：80% 接近、达到上限提醒",
       "接近" in qm.budget_notice({"month": {"cost_cny": 4.0}}, 5.0)
       and qm.budget_notice({"month": {"cost_cny": 5.1}}, 5.0).startswith("⚠")
       and qm.budget_notice({"month": {"cost_cny": 1.0}}, 5.0) == "")

    e1 = qm.append_history(td, {"ts": t_off, "question": "第一问", "answer": "第一答",
                                "mode": "online_vision", "model": "deepseek-flash",
                                "usage": small, "cost_cny": cost, "latency": 1.2})
    qm.append_history(td, {"ts": t_off + 3, "question": "第二问", "answer": "第二答", "mode": "offline"})
    hs = qm.load_history(td)
    ck("问答历史写入并从新到旧读取", len(hs) == 2 and hs[0]["question"] == "第二问"
       and hs[1]["question"] == "第一问" and hs[1]["cost_cny"] == cost, hs)

    shot = os.path.join(td, "last_shot.png")
    with open(shot, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\nshot")
    c1 = qm.save_shot_copy(td, shot)
    c2 = qm.save_shot_copy(td, shot)
    ck("追问截图保存独立副本，不会被下一次覆盖", c1 and c2 and c1 != c2
       and os.path.isfile(c1) and os.path.isfile(c2), (c1, c2))
    qm.clear_history(td)
    ck("清空历史同时清空用量与截图副本", qm.load_history(td) == [] and qm.load_usage(td) == []
       and not os.path.exists(c1), os.listdir(td))
finally:
    shutil.rmtree(td, ignore_errors=True)

print("=== %s ===" % ("全部通过" if not nfail else "%d 条失败" % nfail))
sys.exit(1 if nfail else 0)
