# -*- coding: utf-8 -*-
"""Vue 3 核心特性演示模板（离线、结构化、确定性生成）。

对外函数：
    build_vue3_demo_page(topic, assets, files=None) -> (html, notes)

它不调用大模型，也不需要联网：用本地 ./assets/vue3.js，直接生成一个包含
数据绑定（{{ }}）、常用指令（v-bind / v-on / v-if / v-show / v-for / v-model）、
计算属性、监听器和表单元素的单页演示。文案与示例数据可在生成后修改。
"""
import html
import json
import re

_IMG_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif")
_DEFAULT_NAV = ["数据绑定", "Vue 指令", "计算属性", "监听器", "表单"]


def _esc(value):
    return html.escape(str(value), quote=True)


def _json_for_script(obj):
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _clean_assets(assets):
    rows, seen = [], set()
    for item in assets or []:
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip().replace("\\", "/")
        while path.startswith("./"):
            path = path[2:]
        if not path or path.startswith("/") or re.match(r"^[A-Za-z]:", path):
            continue
        parts = [p for p in path.split("/") if p not in ("", ".")]
        if not parts or any(p == ".." for p in parts):
            continue
        path = "/".join(parts)
        key = path.lower()
        if key in seen or not key.endswith(_IMG_EXTS):
            continue
        seen.add(key)
        try:
            w = max(0, int(item.get("w") or 0))
            h = max(0, int(item.get("h") or 0))
            size = max(0, int(item.get("bytes") or 0))
        except (TypeError, ValueError):
            w = h = size = 0
        rows.append({"path": path, "w": w, "h": h, "bytes": size})
    return rows


def _has_file(files, name):
    if not files:
        return False
    target = name.lower()
    try:
        keys = list(files.keys())
    except AttributeError:
        return False
    return any(str(k).replace("\\", "/").split("/")[-1].lower() == target for k in keys)


def _extract(text, patterns, default, maxlen=200):
    for pat in patterns:
        m = re.search(pat, text, re.S)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" ；;，,。")
            if val and len(val) <= maxlen:
                return val
    return default


def _pick_brand(topic):
    text = topic or ""
    from site_template import exam_brand
    if exam_brand(text):
        return exam_brand(text)
    banned = {"网站首页", "公司简介", "联系我们", "首页", "关于", "企业文化", "出行咨询", "服务网络", "旅客中心", "会员中心",
              "导航栏", "轮播图", "效果图", "企业门户", "门户网站", "测试二", "新闻栏",
              "内容栏", "版权声明", "页面", "网页", "表单", "数据绑定", "Vue 3"}

    def clean(cand):
        cand = str(cand or "").strip(" ：:，,。；;")
        cand = re.split(r"\s+[-—–|｜]\s+|[-—–|｜]\s*Vue|Vue\s*3?\s*核心|核心特性", cand, maxsplit=1, flags=re.I)[0]
        cand = re.sub(r"[：:].*$", "", cand).strip(" ：:，,。；;")
        return re.sub(r"^(?:请)?(?:制作|创建|设计|生成|开发)(?:一个)?", "", cand)

    for m in re.finditer(
            r"(?:把|将)\s*[^，,。；;\n]{1,24}?(?:改成|改为|换成|替换成|替换为|更换成|更换为)\s*"
            r"[「『“\"'《]?\s*([^」』”\"'》\s，,。；;\n]{2,20})", text):
        cand = clean(m.group(1))
        if 2 <= len(cand) <= 16 and cand not in banned:
            return cand

    for m in re.finditer(
            r"(?:网站名称|公司名称|企业名称|品牌名称|网站名|品牌名|品牌)\s*[：:]\s*[“\"']?([^\s，。；、“”\"'：:（）()]{2,20})",
            text):
        cand = clean(m.group(1))
        if 2 <= len(cand) <= 16 and cand not in banned:
            return cand
    for m in re.finditer(r"[“\"‘]([^”\"’\n]{2,16})[”\"’]", text):
        cand = clean(m.group(1))
        if 2 <= len(cand) <= 16 and cand not in banned and not re.search(
                r"按钮|文字|标题|图片|链接|表单|页面|网页|作业|测试", cand):
            return cand
    for m in re.finditer(
            r"([\u4e00-\u9fffA-Za-z0-9·]{2,12}(?:快客|集团|公司|股份|商城|平台|科技|物流|酒店|银行|学院|大学|医院|航空|旅游|客运))",
            text):
        cand = clean(m.group(1))
        if cand not in banned:
            return cand
    return "示例企业"


def _pick_images(assets):
    logo_rows = [a for a in assets if "logo" in a["path"].lower().split("/")[-1]]
    logo = sorted(logo_rows, key=lambda a: (0 if "mark" in a["path"].lower() else 1,
                                            abs((a["w"] or 1) - (a["h"] or 1))))[0] if logo_rows else None
    used = {logo["path"].lower()} if logo else set()
    named = [a for a in assets if a["path"].lower() not in used
             and re.search(r"banner|hero|slide|carousel", a["path"], re.I)]
    wide = [a for a in assets if a["path"].lower() not in used and a not in named
            and (a["w"] or 0) >= 800 and (a["h"] or 0) and a["w"] / a["h"] >= 1.5]
    banners = sorted(named, key=lambda a: a["path"].lower())[:3]
    if not banners:
        banners = sorted(wide, key=lambda a: (-(a["w"] * a["h"]), a["path"]))[:3]
    return logo, banners


_CSS = r"""
*{margin:0;padding:0;box-sizing:border-box}
[v-cloak]{display:none!important}
body{font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",Arial,sans-serif;background:#eef4f9;
  color:#26343d;font-size:14px;line-height:1.75;-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}
button,input,select{font-family:inherit}
button{cursor:pointer}
:focus-visible{outline:3px solid rgba(36,123,169,.35);outline-offset:2px}
.screen{width:1120px;max-width:calc(100vw - 28px);margin:24px auto 38px;padding:26px 40px 38px;background:#fff;
  border:1px solid #d8e4ed;border-radius:6px;box-shadow:0 14px 44px rgba(28,79,111,.12)}
.top-links{display:flex;justify-content:flex-end;gap:12px;align-items:center;font-size:12px;color:#7b8f9b}
.top-links a:hover{color:#146aa2;text-decoration:underline}
.top-links .sep{color:#c5d2da}
.demo-head{text-align:center;padding:4px 0 22px;border-bottom:2px solid #e4eef5}
.title-line{display:flex;align-items:center;justify-content:center;gap:14px;flex-wrap:wrap}
.title-logo{width:58px;height:58px;object-fit:contain;border-radius:12px;flex:none}
.title-svg{width:58px;height:58px;flex:none}
.demo-head h1{font-size:31px;line-height:1.4;letter-spacing:1px;color:#0b4677;font-weight:700}
.demo-head h1 span{font-weight:400;color:#25343e}
.sub{margin-top:5px;font-size:12px;letter-spacing:2px;color:#94a6b1}
.sub b{color:#6d2b8e;font-weight:400}
.block{margin-top:30px}
.block h2{display:flex;align-items:baseline;gap:8px;padding-left:12px;border-left:6px solid #6d2b8e;
  font-size:21px;line-height:1.4;color:#6d2b8e;font-weight:700;letter-spacing:.5px}
.block h2 small{font-size:13px;font-weight:400;color:#5e6e78;letter-spacing:0}
.block h2 .idx{font-size:17px;color:#8c5ba8}
.info-panel{margin-top:14px;padding:4px 22px;border:1px solid #d6e4ee;border-radius:5px;background:#f8fbfd}
.info-row{display:flex;align-items:center;gap:12px;padding:11px 0;border-bottom:1px dashed #dce8f0}
.info-row:last-child{border-bottom:0}
.info-row .label{flex:none;width:112px;color:#1b66a3;font-weight:700}
.info-row .label.orange{color:#a96200}
.info-row .value{flex:1;color:#26343d;font-size:15px;line-height:1.9}
.info-row .value.long{line-height:1.95}
.expr{flex:none;align-self:center;padding:1px 8px;border-radius:2px;background:#eaf6fd;color:#247ba9;
  font:11px/1.8 Consolas,"Courier New",monospace;white-space:nowrap}
.edit-strip{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:12px;padding:11px 14px;background:#fff;
  border:1px dashed #c8dce8;border-radius:4px;font-size:13px;color:#5c6f7b}
.field{height:36px;padding:0 11px;border:1px solid #c9dbe7;border-radius:4px;background:#fff;color:#26343d;
  outline:0;font-size:14px;transition:border-color .2s,box-shadow .2s}
.field:focus{border-color:#7ab5d5;box-shadow:0 0 0 3px rgba(36,123,169,.10)}
.edit-strip .field{flex:1;min-width:180px;max-width:360px}
.hint{font-size:12px;color:#8fa2ae}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:14px}
.card{padding:16px 16px 15px;border:1px solid #dbe7ef;border-top:3px solid #6d2b8e;border-radius:5px;background:#fff;min-width:0}
.card:nth-child(2){border-top-color:#2e8b57}
.card:nth-child(3){border-top-color:#d9822b}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;background:#f2e9f8;color:#6d2b8e;
  font:11px Consolas,monospace;letter-spacing:.3px}
.card:nth-child(2) .tag{background:#e8f4ed;color:#25724a}
.card:nth-child(3) .tag{background:#fbeee0;color:#a85c11}
.card h3{margin:8px 0 10px;font-size:17px;color:#1b2b35}
.promo-box{height:140px;border:1px solid #dce8f0;border-radius:4px;overflow:hidden;background:#f1f7fb;margin-bottom:10px}
.promo-box img{width:100%;height:100%;object-fit:cover}
.promo-empty{display:grid;place-items:center;height:100%;padding:10px;text-align:center;color:#8aa0ad;font-size:12px}
.card-text{margin:0 0 8px;color:#4b5f6c;font-size:13px;line-height:1.7}
.code-hint{margin:10px 0 0;padding:5px 8px;border-radius:3px;background:#eef6fb;color:#3b7ca1;
  font:11px/1.6 Consolas,monospace;word-break:break-all}
.counter{margin:2px 0 12px;font-size:38px;line-height:1.2;font-weight:700;color:#2e8b57}
.btn{height:35px;padding:0 15px;border:0;border-radius:4px;font-size:13px;font-weight:700;transition:background .2s,transform .2s}
.btn+.btn{margin-left:6px}
.btn:hover{transform:translateY(-1px)}
.btn.green{background:#2e8b57;color:#fff}
.btn.green:hover{background:#25724a}
.btn.orange{background:#e08a2a;color:#fff}
.btn.orange:hover{background:#c7771d}
.btn.ghost{background:#edf4f9;color:#245b7a;border:1px solid #c9dce8}
.btn.ghost:hover{background:#e2eef7}
.status-row{display:flex;align-items:center;gap:10px;padding:8px 0}
.status-off{width:55px;flex:none;color:#4b7fa0;font:12px Consolas,monospace}
.pill{display:inline-block;padding:2px 12px;border-radius:999px;background:#e7f5ed;color:#25724a;font-size:12px}
.pill.off{background:#fdecec;color:#b4463e}
.computed-layout{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(220px,.8fr);gap:16px;margin-top:14px;align-items:start}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:9px;margin-bottom:12px}
.stat{padding:12px 8px;text-align:center;border:1px solid #dce8f1;border-radius:5px;background:#f8fbfd}
.stat b{display:block;font-size:23px;line-height:1.35;color:#1a6780;font-weight:700}
.stat span{display:block;margin-top:2px;font-size:11px;color:#7f929e}
.data-table{width:100%;border-collapse:collapse;font-size:13px}
.data-table th{padding:8px 9px;text-align:left;background:#eef6fa;color:#42758f;font-size:12px;font-weight:700;border-bottom:1px solid #d6e4ee}
.data-table td{padding:8px 9px;border-bottom:1px solid #e4edf4;color:#334955}
.data-table tr:last-child td{border-bottom:0}
.mini{height:27px;padding:0 10px;border:1px solid #b7d4e4;border-radius:3px;background:#f3f9fd;color:#236b8f;font-size:12px}
.mini:hover{background:#e5f2fb}
.computed-side{padding:15px 17px;border:1px solid #d9e5ee;border-radius:5px;background:#f8fbfd}
.computed-side h3{font-size:16px;color:#1f4f6d;margin-bottom:7px}
.computed-side p{margin:0 0 9px;font-size:12px;line-height:1.85;color:#657b88}
.cache-note{color:#4d6573}
.cache-note b{color:#d07a21}
.watch-layout{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:14px}
.watch-panel{padding:15px 17px;border:1px solid #d9e5ee;border-radius:5px;background:#fbfdfe;min-width:0}
.field-label{display:block;margin:0 0 6px;color:#4f6878;font-size:12px}
.watch-panel .field{width:100%;margin-bottom:13px}
.stock-now{font-size:15px;color:#2b4250;margin-bottom:10px}
.stock-now b{font-size:24px;color:#2e8b57}
.watch-note{margin:10px 0 0;font-size:11px;color:#8a9ba7}
.log-panel{padding-bottom:10px}
.log-head{display:flex;align-items:center;justify-content:space-between;padding-bottom:7px;border-bottom:1px solid #e0ebf2;color:#4f6878;font-size:13px}
.link-btn{border:0;background:transparent;color:#3279a8;font-size:12px;text-decoration:underline}
.log-list{list-style:none;max-height:175px;overflow:auto;padding-top:6px}
.log-list li{padding:4px 0;font-size:12px;line-height:1.7;color:#5a7180;border-bottom:1px dashed #e3edf4}
.log-list li:last-child{border-bottom:0}
.log-list li.warn{color:#b35c1d}
.log-empty{color:#9aabb6!important;border-bottom:0!important}
.demo-form{margin-top:14px;padding:16px 18px;border:1px solid #d9e5ee;border-radius:5px;background:#fbfdfe}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px 18px;align-items:end}
.form-grid label{display:flex;flex-direction:column;gap:5px;font-size:12px;color:#4f6878}
.form-grid .field{width:100%}
.form-grid .check{flex-direction:row;align-items:center;gap:7px;grid-column:1/-1;color:#5c7380}
.form-grid .check input{width:15px;height:15px;accent-color:#2e8b57}
.form-grid .btn{justify-self:start;grid-column:1/-1;min-width:130px}
.form-result{margin:10px 0 0;font-size:12px;color:#2e8b57}
.demo-footer{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:30px;padding-top:14px;
  border-top:1px solid #e1eaf1;color:#98a8b3;font-size:11px}
@media (max-width:900px){
  .screen{padding:20px 22px 28px}
  .cards{grid-template-columns:1fr}
  .computed-layout,.watch-layout{grid-template-columns:1fr}
  .stats{grid-template-columns:repeat(2,1fr)}
  .form-grid{grid-template-columns:1fr}
  .demo-head h1{font-size:26px}
}
@media (max-width:560px){
  .screen{max-width:calc(100vw - 16px);padding:16px 14px 24px;margin-top:10px}
  .demo-head h1{font-size:22px}
  .info-row{flex-wrap:wrap;gap:4px 10px}
  .info-row .label{width:92px}
  .expr{display:none}
  .block h2{font-size:18px}
  .block h2 small{font-size:12px}
  .demo-footer{display:block}
  .demo-footer span+span{display:block;margin-top:3px}
}
"""

_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>@@BRAND@@ - Vue 3 核心特性演示</title>
<meta name="description" content="@@BRAND@@的 Vue 3 核心特性演示：数据绑定、Vue 指令、计算属性、监听器与表单。">
@@FAVICON@@
<style>
@@CSS@@
</style>
</head>
<body>
<div class="screen" id="app" v-cloak>
  <div class="top-links">
    <a href="@@INDEX_HREF@@">返回首页</a><span class="sep">|</span>
    <a href="#binding">数据绑定</a><span class="sep">|</span>
    <a href="#directives">Vue 指令</a><span class="sep">|</span>
    <a href="#computed">计算属性</a><span class="sep">|</span>
    <a href="#watchers">监听器</a>
  </div>

  <header class="demo-head">
    <div class="title-line">
      @@TITLE_LOGO@@
      <h1>@@BRAND@@ <span>- Vue 3 核心特性演示</span></h1>
    </div>
    <p class="sub">VUE 3 · <b>数据绑定</b> / <b>指令</b> / <b>计算属性</b> / <b>监听器</b> / <b>表单</b></p>
  </header>

  <!-- ==================== 一、数据绑定 ==================== -->
  <section class="block" id="binding">
    <h2><span class="idx">一、</span>数据绑定 <small>（双大括号语法）</small></h2>
    <div class="info-panel">
      <div class="info-row"><span class="label">公司名称：</span><span class="value">{{ companyName }}</span><span class="expr" v-pre>{{ companyName }}</span></div>
      <div class="info-row"><span class="label">成立时间：</span><span class="value">{{ foundedAt }}</span><span class="expr" v-pre>{{ foundedAt }}</span></div>
      <div class="info-row"><span class="label orange">公司简介：</span><span class="value long">{{ companyIntro }}</span><span class="expr" v-pre>{{ companyIntro }}</span></div>
      <div class="info-row"><span class="label">联系电话：</span><span class="value">{{ phone }}</span><span class="expr" v-pre>{{ phone }}</span></div>
      <div class="info-row"><span class="label">@@FLEET_LABEL@@：</span><span class="value">{{ fleetSize }}</span><span class="expr" v-pre>{{ fleetSize }}</span></div>
    </div>
    <div class="edit-strip">
      <label for="companyInput">试试修改公司名称：</label>
      <input id="companyInput" class="field" v-model="companyName" maxlength="30" placeholder="输入新的公司名称">
      <span class="hint">输入后，上方数据会实时变化；监听器日志也会记录这次修改。</span>
    </div>
  </section>

  <!-- ==================== 二、Vue 指令 ==================== -->
  <section class="block" id="directives">
    <h2><span class="idx">二、</span>Vue 指令 <small>（DOM 动态控制）</small></h2>
    <div class="cards">
      <div class="card">
        <span class="tag">v-bind</span>
        <h3>属性绑定</h3>
        <div class="promo-box">
          <img v-if="currentPromo.img" :src="currentPromo.img" :alt="currentPromo.title">
          <div v-else class="promo-empty">暂无推荐图片，可在 images 目录放入图片素材</div>
        </div>
        <p class="card-text">{{ currentPromo.title }} · {{ currentPromo.note }}</p>
        <p class="code-hint">:src="currentPromo.img"</p>
        <button class="btn green" type="button" @click="nextPromo">换一张图</button>
      </div>
      <div class="card">
        <span class="tag">v-on</span>
        <h3>事件绑定</h3>
        <div class="counter">{{ count }}</div>
        <button class="btn green" type="button" @click="count++">点击 +1</button>
        <button class="btn ghost" type="button" @click="count = 0">重置</button>
        <p class="code-hint">@click="count++"</p>
      </div>
      <div class="card">
        <span class="tag">v-if / v-show</span>
        <h3>显示控制</h3>
        <div class="status-row"><span class="status-off">v-if</span><span class="pill" v-if="showPanel">显示中</span><span class="pill off" v-else>已隐藏</span></div>
        <div class="status-row"><span class="status-off">v-show</span><span class="pill" v-show="showPanel">显示中</span></div>
        <button class="btn green" type="button" @click="showPanel = !showPanel">{{ showPanel ? '切换为隐藏' : '切换为显示' }}</button>
        <p class="code-hint">v-if="showPanel" / v-show="showPanel"</p>
      </div>
    </div>
  </section>

  <!-- ==================== 三、计算属性 ==================== -->
  <section class="block" id="computed">
    <h2><span class="idx">三、</span>计算属性 <small>（基于依赖缓存的派生数据）</small></h2>
    <div class="computed-layout">
      <div class="computed-main">
        <div class="stats">
          <div class="stat"><b>{{ totalStock }}</b><span>@@STOCK_WORD@@（@@UNIT@@）</span></div>
          <div class="stat"><b>{{ activeRoutes }}</b><span>在售@@ITEM_WORD@@（@@COUNTER@@）</span></div>
          <div class="stat"><b>{{ totalValue }}</b><span>@@VALUE_LABEL@@</span></div>
          <div class="stat"><b>{{ stockStatus }}</b><span>@@STOCK_WORD@@状态</span></div>
        </div>
        <table class="data-table">
          <thead>
            <tr><th>@@ITEM_WORD@@</th><th>@@PRICE_LABEL@@</th><th>@@STOCK_LABEL@@</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="(item, index) in routes" :key="item.name">
              <td>{{ item.name }}</td>
              <td>¥{{ item.price }}</td>
              <td>{{ item.stock }} @@UNIT@@</td>
              <td><button class="mini" type="button" @click="addStock(item)">+1 @@UNIT@@</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <aside class="computed-side">
        <h3>为什么用 computed？</h3>
        <p>@@STOCK_WORD@@总数、在售@@ITEM_WORD@@数、@@STOCK_WORD@@总价值都由 routes 自动计算；只要 routes 不变，多次读取就会使用缓存。</p>
        <p class="cache-note">无关数据已修改 <b>{{ unrelatedCount }}</b> 次</p>
        <button class="btn ghost" type="button" @click="unrelatedCount++">修改无关数据</button>
      </aside>
    </div>
  </section>

  <!-- ==================== 四、监听器 ==================== -->
  <section class="block" id="watchers">
    <h2><span class="idx">四、</span>监听器 <small>（响应数据变化）</small></h2>
    <div class="watch-layout">
      <div class="watch-panel">
        <label class="field-label" for="watchCompany">修改公司名称（watch 监听 companyName）</label>
        <input id="watchCompany" class="field" v-model="companyName" maxlength="30" placeholder="输入新的公司名称">
        <label class="field-label">修改@@STOCK_WORD@@数量（watch 监听 totalStock）</label>
        <div class="stock-now">当前总@@STOCK_WORD@@：<b>{{ totalStock }}</b> @@UNIT@@</div>
        <button class="btn green" type="button" @click="adjustTotal(1)">@@STOCK_WORD@@ +1</button>
        <button class="btn orange" type="button" @click="adjustTotal(-1)">@@STOCK_WORD@@ -1</button>
        <p class="watch-note">右侧日志会记录数据变化前后的值。</p>
      </div>
      <div class="watch-panel log-panel">
        <div class="log-head"><span>监听日志</span><button class="link-btn" type="button" @click="logs = []">清空</button></div>
        <ul class="log-list">
          <li v-if="logs.length === 0" class="log-empty">监听器已启动，等待数据变化…</li>
          <li v-for="(entry, index) in logs" :key="index" :class="entry.kind">{{ entry.text }}</li>
        </ul>
      </div>
    </div>
  </section>

  <!-- ==================== 五、表单元素 ==================== -->
  <section class="block" id="form">
    <h2><span class="idx">五、</span>表单元素 <small>（v-model 双向绑定）</small></h2>
    <form class="demo-form" @submit.prevent="submitForm">
      <div class="form-grid">
        <label>姓名
          <input class="field" v-model.trim="form.name" placeholder="请输入姓名" required>
        </label>
        <label>联系电话
          <input class="field" v-model.trim="form.phone" placeholder="请输入联系电话" required>
        </label>
        <label>意向@@ITEM_WORD@@
          <select class="field" v-model="form.item">
            <option v-for="item in routes" :key="item.name" :value="item.name">{{ item.name }}</option>
          </select>
        </label>
        <label>使用日期
          <input class="field" type="date" v-model="form.date">
        </label>
        <label class="check"><input type="checkbox" v-model="form.agree"> 我已阅读并同意相关服务说明</label>
        <button class="btn green" type="submit">提交预约</button>
      </div>
      <p class="form-result" v-if="formMessage">{{ formMessage }}</p>
      <p class="form-result" v-else>填写后点击提交，体验 v-model 与表单事件。</p>
    </form>
  </section>

  <footer class="demo-footer">
    <span>@@BRAND@@ · Vue 3 核心特性演示</span>
    <span>数据绑定 / 指令 / 计算属性 / 监听器 / 表单</span>
  </footer>
</div>

<script src="./assets/vue3.js"></script>
<script>
Vue.createApp({
  data() {
    return @@DATA@@;
  },
  computed: {
    totalStock() { return this.routes.reduce((sum, item) => sum + Number(item.stock || 0), 0); },
    activeRoutes() { return this.routes.filter((item) => Number(item.stock) > 0).length; },
    totalValue() { return this.routes.reduce((sum, item) => sum + Number(item.price || 0) * Number(item.stock || 0), 0); },
    stockStatus() {
      const n = this.totalStock;
      return n > 30 ? '充足' : (n > 0 ? '紧张' : '售罄');
    },
    currentPromo() {
      return this.promos[this.promoIndex] || { img: '', title: '暂无推荐', note: '可在素材目录放入图片' };
    }
  },
  watch: {
    companyName(newVal, oldVal) {
      this.pushLog('公司名称', oldVal, newVal);
    },
    totalStock(newVal, oldVal) {
      this.pushLog('总@@STOCK_WORD@@', oldVal + ' @@UNIT@@', newVal + ' @@UNIT@@');
    }
  },
  methods: {
    nextPromo() {
      this.promoIndex = (this.promoIndex + 1) % this.promos.length;
    },
    addStock(item) {
      item.stock = Number(item.stock) + 1;
    },
    adjustTotal(delta) {
      const target = this.routes.find((item) => Number(item.stock) + delta >= 0);
      if (target) {
        target.stock = Number(target.stock) + delta;
      } else {
        this.logs.unshift({ kind: 'warn', text: '@@STOCK_WORD@@已为 0，未做调整。' });
        if (this.logs.length > 12) this.logs.splice(12);
      }
    },
    pushLog(name, oldVal, newVal) {
      this.logs.unshift({ kind: 'log', text: '[' + new Date().toLocaleTimeString() + '] ' + name + ' 从 ' + oldVal + ' 变为 ' + newVal });
      if (this.logs.length > 12) this.logs.splice(12);
    },
    submitForm() {
      this.formMessage = '已提交：' + this.form.name + '，' + this.form.item + '，联系电话 ' + this.form.phone + '。';
    }
  }
}).mount('#app');
</script>
<script>
(function () {
  var app = document.getElementById('app');
  if (!app) return;
  if (window.Vue && !app.hasAttribute('v-cloak')) return;
  app.removeAttribute('v-cloak');
  var tip = document.createElement('div');
  tip.style.cssText = 'margin:0 0 18px;padding:14px 18px;border:1px solid #f0c58a;border-radius:6px;'
    + 'background:#fff8ec;color:#8a4b00;line-height:1.8;font-size:13px;';
  tip.textContent = 'Vue 3 运行库未加载：请确认本页面同目录下有 assets/vue3.js（运行库文件），然后刷新页面。';
  app.insertBefore(tip, app.firstChild);
})();
</script>
</body>
</html>
"""

_LOGO_SVG = (
    '<svg class="title-svg" viewBox="0 0 64 64" role="img" aria-label="Vue 3 示例标志">'
    '<rect width="64" height="64" rx="14" fill="#0B7A52"/>'
    '<path d="M14 42c9-2 14-8 16-19 7 2 13 8 18 17" fill="none" stroke="#fff" '
    'stroke-width="4" stroke-linecap="round"/>'
    '<circle cx="44" cy="20" r="5" fill="#F4A126"/>'
    '</svg>'
)


def _portal_consultation(topic, home, assets, files):
    """只提取静态文本、主题色和已扫描的本站图片，不执行或复制首页脚本。"""
    from site_template import usable_assets
    from site_customize import get_logo_src

    def text(pattern, source=home):
        m = re.search(pattern, source, re.I | re.S)
        return html.unescape(re.sub(r"<[^>]+>", "", m[1])).strip() if m else ""

    title = text(r"<title[^>]*>(.*?)</title>")
    brand = text(r'aria-label="([^"]{2,48})首页"') or re.split(r"[·|｜—]|\s+-\s+", title)[0].strip()
    if not brand or brand in ("首页", "网站首页", "企业门户"):
        brand = _pick_brand(topic)
    assets = usable_assets(assets, brand, topic)
    available = {a["path"] for a in assets}
    logo, banners = _pick_images(assets)
    def local(src, fallback):
        path = html.unescape(src).split("?")[0].removeprefix("./")
        return path if path in available else fallback

    mark = local(get_logo_src(home), logo["path"] if logo else "")
    image = local(text(r'<img[^>]+src="([^"]+)"[^>]+class="c-about-img"'),
                  banners[0]["path"] if banners else "")
    about = text(r'class="c-about-text"[^>]*>\s*<p>(.*?)</p>')
    if not about:
        about = text(r'<meta name="description" content="([^"]+)"')
    copyright_line = text(r'<footer\b[^>]*>.*?<p[^>]*>([^<]*©.*?)</p>')
    colors = re.findall(r'--(?:c-blue|primary|brand)\s*:\s*(#[0-9a-fA-F]{6})\b', home)
    color = colors[-1] if colors else "#1b6ca8"
    # 题目点名的业务优先，否则沿用首页简介中的主营业务。
    items = text(r'(?:列表|业务|选项|服务项目)(?:包含|包括|为|有|[：:])\s*([^。；\n]+)', topic)
    items = re.split(r'[，,](?:输入|支持|点击|用|通过|并)', items)[0]
    items = re.sub(r'(?:共)?[一二三四五六七八九十0-9]+[个项种条]+$', '', items.strip())
    if not items:
        items = text(r'(?:业务覆盖|业务涵盖|主营业务[为：:]?|提供)([^。，]+?)(?:等方向|等业务|和最新资讯|与最新资讯|，|。|$)', about)
    services = list(dict.fromkeys(x.strip(' “”「」') for x in re.split('[、,，]', items)
                                  if 0 < len(x.strip()) <= 18))
    if not services:
        services = ["业务咨询", "合作洽谈", "意见反馈"]
    logo_html = '<img class="brand-logo" src="%s" alt="%s">' % (_esc(mark), _esc(brand)) if mark else _esc(brand)
    image_html = '<img class="photo" src="%s" alt="">' % _esc(image) if image else ""
    values = dict(brand=_esc(brand), logo=logo_html, image=image_html, color=color,
                  home="index.html" if _has_file(files, "index.html") else "#about",
                  about=_esc(about or "请选择您关注的业务，填写咨询内容。"),
                  copyright=_esc(copyright_line or "© " + brand + " 版权所有"),
                  services=_json_for_script(services[:16]))
    code = re.sub(r"@@(\w+)@@", lambda m: values[m[1]], _CONSULTATION)
    return code, ["企业配套页", "品牌：" + brand, "咨询方向：" + "、".join(services[:16])]


_CONSULTATION = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>关于我们与业务咨询 · @@brand@@</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f5f7;color:#1f2937;font:15px/1.65 "Microsoft YaHei",sans-serif;--theme:@@color@@}
.wrap{width:min(1180px,94%);margin:auto}header,section,form{background:white}
header{border-bottom:1px solid #dfe5ea}header .wrap,nav,.line,.actions{display:flex;align-items:center;justify-content:space-between;gap:18px}
header .wrap{min-height:92px}a{color:inherit;text-decoration:none}a:hover{color:red}
.brand-logo{display:block;max-height:64px;max-width:min(280px,46vw)}nav a:last-child,small,strong,.number{color:var(--theme)}
main{padding:22px 0}.intro{display:flex;align-items:stretch;overflow:hidden;border-left:4px solid var(--theme)}
.intro div{flex:1;padding:22px 30px}.photo{width:32%;height:164px;object-fit:cover;align-self:center}
h1,h2,p{margin:0}h1{font-size:25px;margin:2px 0 6px}h2{font-size:19px}.intro p,footer,.help{color:#586879}
.columns{display:grid;grid-template-columns:2fr 3fr;gap:20px;margin-top:20px}
.columns section,form{padding:22px 28px}.number{margin-right:10px;font-size:14px}
input,textarea,button{font:inherit;border:1px solid #cad5df;border-radius:4px;background:white;padding:8px 12px;color:inherit}
input,textarea{width:100%;display:block;margin:5px 0 10px}textarea{resize:vertical}
button{cursor:pointer}button:hover:not(:disabled),input:focus,textarea:focus{border-color:var(--theme)}
label{display:block;margin-top:12px}.help,small,footer{font-size:13px}
ul{padding:0;list-style:none;margin:12px 0}li button{display:flex;justify-content:space-between;width:100%;margin-top:7px}
li button[aria-pressed=true]{color:var(--theme);border-color:currentColor;background:#f5f9fc;font-weight:bold}
.actions{margin-top:14px}.submit{background:var(--theme);border-color:transparent;color:white;padding:9px 23px}
.submit:disabled{background:#dae1e8;color:#536477;cursor:not-allowed}
.preview{background:#f3f6f9;padding:9px 14px;overflow-wrap:anywhere}.success{color:#166440;margin-top:8px}
footer{text-align:center;padding:0 12px 20px}[v-cloak]{display:none}
@media(max-width:760px){.columns{grid-template-columns:1fr}.photo{display:none}nav{gap:10px;font-size:13px}nav a:nth-child(2){display:none}.actions,.line{flex-wrap:wrap;gap:6px}.columns section,form,.intro div{padding:16px}}
</style>
</head>
<body>
<header><div class="wrap"><a href="@@home@@">@@logo@@</a>
<nav><a href="@@home@@">首页</a><a href="#about">关于我们</a><a href="#app">业务咨询</a></nav></div></header>
<main class="wrap">
<section class="intro" id="about"><div><small>关于我们</small><h1>@@brand@@</h1><p>@@about@@</p></div>@@image@@</section>
<div class="columns" id="app" v-cloak>
<section>
<div class="line"><h2><span class="number">01</span>选择业务</h2><strong id="count">共 {{ filtered.length }} 项</strong></div>
<label>搜索业务<input type="search" v-model.trim="keyword" placeholder="输入业务关键词"></label>
<p class="help" v-show="changes">已调整筛选 {{ changes }} 次</p>
<ul><li v-for="item in filtered" :key="item"><button type="button" :aria-pressed="selected===item" @click="select(item)">{{ item }}<span>{{ selected===item ? '已选' : '选择' }}</span></button></li></ul>
<p v-if="!filtered.length">没有匹配的业务。<button type="button" @click="keyword=''">清空筛选</button></p>
</section>
<form @submit.prevent="submitForm" @input="sent=false">
<h2><span class="number">02</span>填写咨询信息</h2>
<label>姓名<input id="name" v-model.trim="form.name" maxlength="40" required placeholder="请输入姓名"></label>
<label>咨询内容<textarea rows="2" v-model.trim="form.message" maxlength="500" placeholder="请简要说明您的需求（选填）"></textarea></label>
<div class="preview" aria-live="polite"><span v-if="form.name">{{ form.name }}，</span>您选择了<strong>{{ selected || '暂无匹配业务' }}</strong><p v-if="form.message">{{ form.message }}</p></div>
<div class="actions"><span class="help">仅在本页预览，信息不会上传。</span><button class="submit" :disabled="!canSubmit">提交咨询</button></div>
<p class="success" v-if="sent" role="status">提交成功，已在本页确认您的{{ selected }}咨询。</p>
</form>
</div></main>
<footer>@@copyright@@</footer>
<script src="./assets/vue3.js"></script>
<script>
Vue.createApp({
  data(){
    const services=@@services@@;
    return {services,keyword:'',changes:0,selected:services[0],form:{name:'',message:''},sent:false};
  },
  created(){this.keyword=(new URLSearchParams(location.search).get('q') || '').trim()},
  computed:{
    filtered(){return this.services.filter(item=>item.toLowerCase().includes(this.keyword.toLowerCase()))},
    canSubmit(){return Boolean(this.form.name.trim() && this.selected)}
  },
  watch:{
    keyword(){
      this.changes++;
      this.sent=false;
      if(!this.filtered.includes(this.selected)) this.selected=this.filtered[0] || '';
    }
  },
  methods:{
    select(item){this.selected=item;this.sent=false},
    submitForm(){if(this.canSubmit) this.sent=true}
  }
}).mount('#app')
</script>
</body>
</html>"""


def build_vue3_demo_page(topic, assets, files=None):
    """生成离线的 Vue 3 核心特性演示页面，返回 (html, notes)。"""
    topic = str(topic or "")
    assets = _clean_assets(assets)
    files = files or {}
    home = next((v for k, v in files.items() if k.lower() == "index.html" and isinstance(v, str)), "")
    if (_has_file(files, "model.html") or re.search(r"<(?:header|title|nav)\b", home, re.I)
            or re.search(r"业务咨询|咨询表单|配套页", topic)):
        return _portal_consultation(topic, home, assets, files)
    from site_template import usable_assets
    brand = _pick_brand(topic)
    assets = usable_assets(assets,brand,topic)
    logo, banners = _pick_images(assets)
    index_href = "index.html" if _has_file(files, "index.html") else "#"
    has_huyue = "虎跃快客" in (topic + " " + brand)
    transport = has_huyue or bool(re.search(r"快客|客运|班线|线路|票价|余票|出行|巴士|汽车|航空|旅游|运输", topic + " " + brand))

    company_name = _extract(
        topic,
        [r"(?:公司名称|企业名称|单位名称)\s*[：:]\s*([^\n；;，,。]{2,40})"],
        "虎跃快客集团有限公司" if has_huyue else (brand if re.search(r"公司|集团|学院|大学|中心$", brand) else brand + "有限公司"))
    founded_at = _extract(
        topic, [r"(?:成立时间|成立日期|创建时间)\s*[：:]\s*([^\n；;，,。]{2,24})"],
        "1999年2月1日" if has_huyue else "2000年1月1日")
    company_intro = _extract(
        topic, [r"(?:公司简介|企业简介|简介)\s*[：:]\s*([^\n。]{4,140})"],
        ("虎跃快客深耕城际客运多年，以诚信为根本、以质量为效益，为旅客提供安全、准点、舒适的出行服务。"
         if has_huyue else (brand + "专注服务领域，以专业与用心赢得信赖，为客户提供稳定、便捷、贴心的服务体验。")))
    phone = _extract(topic, [r"(?:联系电话|电话|服务热线|热线)\s*[：:]\s*([0-9+()\-转 ]{5,24})"],
                     "96669" if has_huyue else "400-000-0000")
    fleet_label = "营运车辆" if transport else "团队规模"
    fleet_size = _extract(
        topic, [r"(?:营运车辆|车辆|团队规模|员工人数)\s*(?:数量)?\s*[：:]\s*(\d+\s*(?:辆|台|人|名)?)"],
        ("156 辆" if has_huyue else ("120 辆" if transport else "120 人")))

    item_word = "线路" if transport else "服务项目"
    unit = "张" if transport else "份"
    stock_word = "余票" if transport else "余量"
    counter_word = "条" if transport else "个"
    price_label = "票价（元）" if transport else "价格（元）"
    stock_label = "余票（张）" if transport else "余量（份）"
    value_label = "余票总价值（元）" if transport else "余量总价值（元）"

    if transport:
        if has_huyue:
            routes = [
                {"name": "沈阳—大连", "price": 92, "stock": 18},
                {"name": "沈阳—鞍山", "price": 38, "stock": 25},
                {"name": "沈阳—抚顺", "price": 25, "stock": 32},
                {"name": "沈阳—本溪", "price": 32, "stock": 12},
                {"name": "沈阳—丹东", "price": 68, "stock": 8},
            ]
        else:
            cities = ["沈阳", "大连", "鞍山", "抚顺", "本溪", "丹东"]
            mentioned = [c for c in cities if c in topic]
            if len(mentioned) >= 2:
                pick = mentioned[:6]
            else:
                pick = cities
            routes, prices, stocks = [], [92, 38, 25, 32, 68], [18, 25, 32, 12, 8]
            for i in range(min(5, max(2, len(pick) - 1))):
                a, b = pick[i % len(pick)], pick[(i + 1) % len(pick)]
                routes.append({"name": a + "—" + b, "price": prices[i], "stock": stocks[i]})
    else:
        names = ["基础服务", "进阶服务", "尊享服务", "定制服务", "增值服务"]
        prices, stocks = [68, 128, 198, 268, 398], [30, 18, 12, 8, 5]
        routes = [{"name": n, "price": prices[i], "stock": stocks[i]} for i, n in enumerate(names)]

    promo_titles = (["诚信为根本，质量是效益", "虎跃快客，品质出行", "虎跃专车，点对点接送"] if has_huyue
                    else ["品牌主视觉", "服务展示", "精选推荐"])
    promos = []
    for i in range(max(1, len(banners))):
        if i < len(banners):
            promos.append({"img": banners[i]["path"], "title": promo_titles[i % len(promo_titles)],
                           "note": "本地图片 · :src 绑定"})
        else:
            promos.append({"img": "", "title": "服务展示", "note": "可替换为本地图片"})

    data = {
        "companyName": company_name,
        "foundedAt": founded_at,
        "companyIntro": company_intro,
        "phone": phone,
        "fleetSize": fleet_size,
        "routes": routes,
        "showPanel": True,
        "count": 0,
        "promoIndex": 0,
        "promos": promos,
        "unrelatedCount": 0,
        "logs": [],
        "form": {"name": "", "phone": "", "item": routes[0]["name"], "date": "", "agree": False},
        "formMessage": "",
    }

    favicon = ('<link rel="icon" href="%s">' % _esc(logo["path"])) if logo else ""
    if logo:
        title_logo = '<img class="title-logo" src="%s" alt="%s 标志">' % (_esc(logo["path"]), _esc(brand))
    else:
        title_logo = _LOGO_SVG
    substitutions = {
        "@@BRAND@@": _esc(brand),
        "@@FAVICON@@": favicon,
        "@@TITLE_LOGO@@": title_logo,
        "@@INDEX_HREF@@": _esc(index_href),
        "@@FLEET_LABEL@@": _esc(fleet_label),
        "@@STOCK_WORD@@": _esc(stock_word),
        "@@UNIT@@": _esc(unit),
        "@@ITEM_WORD@@": _esc(item_word),
        "@@COUNTER@@": _esc(counter_word),
        "@@VALUE_LABEL@@": _esc(value_label),
        "@@PRICE_LABEL@@": _esc(price_label),
        "@@STOCK_LABEL@@": _esc(stock_label),
        "@@DATA@@": _json_for_script(data),
        "@@CSS@@": _CSS,
    }
    html_text = _HTML
    for key in ("@@CSS@@", "@@DATA@@"):
        html_text = html_text.replace(key, substitutions.pop(key))
    for key, value in substitutions.items():
        html_text = html_text.replace(key, value)

    notes = ["Vue 3 核心特性演示模板", "品牌：" + brand, "本地图片 %d 张" % len(assets),
             "数据绑定 / 指令 / 计算属性 / 监听器 / 表单"]
    return html_text, notes
