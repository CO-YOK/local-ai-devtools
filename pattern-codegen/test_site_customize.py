# -*- coding: utf-8 -*-
"""替换LOGO / 更换轮播图 / 代码修改参数 回归测试。"""
import os
import re
import sys
import shutil
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_customize as sc
import site_template as st

nfail = 0


def ck(name, cond, detail=""):
    global nfail
    if not cond:
        nfail += 1
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)[:160]) if detail and not cond else ""))


fallback, _ = st.build_site_page("明宏集团企业门户", [])
icon = '<svg class="search"></svg>'
changed, hits = sc.replace_logo_sources(fallback + icon, "images/logo.png")
ck("内置标志可替换，保留无关图标", sc.has_logo_image(fallback) and hits > 0
   and sc.get_logo_src(changed) == "images/logo.png" and icon in changed
   and '<span class="c-brand">' not in changed)
ck("再次替换图片", sc.replace_logo_sources(changed, "images/logo2.png")[1] == hits)

CLASSIC_ASSETS = [
    {"path": "images/logo.png", "w": 240, "h": 80, "bytes": 3000},
    {"path": "images/banner.jpg", "w": 1600, "h": 500, "bytes": 20000},
    {"path": "images/banner2.jpg", "w": 1600, "h": 500, "bytes": 20000},
    {"path": "images/banner3.jpg", "w": 1600, "h": 500, "bytes": 20000},
]
CLASSIC, _ = st.build_site_page(
    "请制作一个“明宏集团”企业门户网站首页，页面居中，参照效果图，使用本地图片和 LOGO。"
    "导航栏包含：首页、产品展示、园区招商、新闻中心、关于我们、人才招聘、联系我们。"
    "页面包含轮播图、关于公司、新闻动态、联系方式。", CLASSIC_ASSETS, {"model.html": ""})
MODERN, _ = st.build_site_page("请制作一个“安康医院”医院官网，包含预约挂号、科室导航与健康资讯。", [], {})

ck("经典页识别 LOGO", sc.has_logo_image(CLASSIC) and "logo" in sc.get_logo_src(CLASSIC))
out, n = sc.replace_logo_sources(CLASSIC, "images/logo-replaced-abc.png")
ck("替换页头 LOGO", n == 1 and 'src="images/logo-replaced-abc.png"' in out
   and 'src="images/logo.png"' not in out, (n, sc.get_logo_src(out)))

ck("经典页初始轮播 3 张", sc.count_carousel_slots(CLASSIC) == ("classic", 3)
   and len(sc.get_carousel_srcs(CLASSIC)) == 3)
four = ["images/b%d.jpg" % i for i in range(1, 5)]
out2, used = sc.replace_carousel_images(CLASSIC, four)
ck("经典轮播可换成 4 张且圆点同步", used == 4
   and len(re.findall(r'class="c-slide(?:\s|")', out2)) == 4
   and len(re.findall(r'class="c-dot(?:\s|")', out2)) == 4
   and sc.get_carousel_srcs(out2) == four, sc.get_carousel_srcs(out2))
ck("替换轮播不破坏下方栏目", 'class="c-columns"' in out2
   and all(x in out2 for x in ["关于公司", "新闻动态", "联系方式"]))

ck("新版企业模板初始 5.5 秒", sc.get_carousel_interval_ms(CLASSIC) == 5500)
p = {"carousel_seconds": 3, "carousel_height": 400, "container_width": 1100,
     "theme_color": "#225588", "hover_color": "#ff3300", "bg_color": "#fafafa",
     "text_color": "#222222", "scroll_seconds": 12, "nav_font_size": 16,
     "page_title": "明宏集团 · 测试站", "nav_bg_color": "#112233",
     "body_font_size": 16, "footer_bg_color": "#222222",
     "copyright_text": "版权信息：261010441 刘嘉琪"}
out3 = sc.apply_site_params(CLASSIC, p)
ck("轮播时间 3s 参数生效", sc.get_carousel_interval_ms(out3) == 3000
   and "5500" not in out3)
ck("颜色/高度/宽度/字号覆盖写入独立样式", "--c-blue:#225588" in out3
   and "--c-red:#ff3300" in out3 and ".c-slides{height:400px !important}" in out3
   and ".c-container{width:min(1100px,calc(100% - 32px)) !important}" in out3
   and ".c-nav a{font-size:16.0px !important}" in out3
   and ".c-nav{background:#112233 !important}" in out3
   and ".c-footer{background:#222222 !important}" in out3
   and "body{font-size:16.0px !important}" in out3)
ck("版权信息可固定为 版权信息：261010441 刘嘉琪，结构不变",
   "<p>版权信息：261010441 刘嘉琪</p>" in out3
   and out3.count("<footer") == CLASSIC.count("<footer")
   and "明宏集团 版权所有" not in out3)
ck("页面标题只改现有节点文字", "<title>明宏集团 · 测试站</title>" in out3)
ck("参数覆盖不删原样式且只有一个覆盖块", out3.count("data-ai-floater-params=") == 1
   and "--c-blue:#1b6ca8" in out3)
e = sc.extract_site_params(out3)
ck("参数能从页面读回", e.get("carousel_seconds") == 3.0 and e.get("carousel_height") == 400
   and e.get("theme_color") == "#225588" and e.get("container_width") == 1100
   and e.get("copyright_text") == "版权信息：261010441 刘嘉琪"
   and e.get("page_title") == "明宏集团 · 测试站"
   and e.get("nav_bg_color") == "#112233" and e.get("body_font_size") == 16.0, e)
out4 = sc.apply_site_params(out3, dict(p, carousel_seconds=4.5, carousel_height=350))
ck("再次参数修改是覆盖不是叠加", out4.count("data-ai-floater-params=") == 1
   and sc.get_carousel_interval_ms(out4) == 4500 and e.get("carousel_seconds") == 3.0
   and ".c-slides{height:350px !important}" in out4)
try:
    sc.apply_site_params(CLASSIC, {"carousel_seconds": 0.2})
    ck("轮播时间下限校验", False)
except ValueError:
    ck("轮播时间下限校验", True)
try:
    sc.apply_site_params(CLASSIC, {"theme_color": "red;}</style><script>alert(1)</script>"})
    ck("颜色注入被拒绝", False)
except ValueError:
    ck("颜色注入被拒绝", True)

ck("现代页初始 5.5 秒（DURATION）", sc.get_carousel_interval_ms(MODERN) == 5500)
m3 = sc.apply_site_params(MODERN, {"carousel_seconds": 3, "carousel_height": 380,
                                    "theme_color": "#0055aa", "hover_color": "#aa2200"})
ck("现代页轮播时间与参数生效", sc.get_carousel_interval_ms(m3) == 3000
   and "DURATION = 3000;" in m3 and ".hero{height:380px !important" in m3
   and "--green:#0055aa !important" in m3 and "--purple:#aa2200 !important" in m3)
ck("现代页轮播替换", sc.replace_carousel_images(MODERN, four)[1] == 3
   and sc.get_carousel_srcs(sc.replace_carousel_images(MODERN, four)[0]) == four[:3])

entry = {"params": p, "logo": "images/logo-replaced-abc.png", "carousel": four}
applied, notes = sc.apply_site_custom(CLASSIC, entry)
ck("生成后重新套用保存的换图/参数", sc.get_carousel_interval_ms(applied) == 3000
   and sc.get_logo_src(applied) == "images/logo-replaced-abc.png"
   and sc.get_carousel_srcs(applied) == four and "代码修改参数" in notes)

_tmp_root = tempfile.mkdtemp(prefix="dot_site_tools_")
td = os.path.join(_tmp_root, "custom_tools_test")
shutil.rmtree(td, ignore_errors=True)
os.makedirs(os.path.join(td, "images"))
with open(os.path.join(td, "index.html"), "w", encoding="utf-8") as f:
    f.write('<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width">'
            '<title>离线站</title></head><body><img src="images/a.png"><img src="images/miss.png">'
            '<script src="https://example.com/x.js"></script></body></html>')
with open(os.path.join(td, "images", "a.png"), "wb") as f:
    f.write(b"\x89PNG\r\n\x1a\nx")
with open(os.path.join(td, "答题卡.doc"), "wb") as f:
    f.write(b"doc")
with open(os.path.join(td, "images", "x.psd"), "wb") as f:
    f.write(b"psd")
passed, lines = sc.audit_offline_page(os.path.join(td, "index.html"))
ck("离线自检能发现外链和缺失资源",
   any("离线外链" in x for x in lines) and any("本地资源缺失" in x for x in lines), lines)
zp = os.path.join(td, "out", "bundle.zip")
count, size = sc.export_site_bundle(os.path.join(td, "index.html"), zp)
names = zipfile.ZipFile(zp).namelist()
ck("导出成品包含网页和图片、不含作业文档/PSD",
   "index.html" in names and "images/a.png" in names and "答题卡.doc" not in names
   and "images/x.psd" not in names and count == 2 and size > 0, names)
generic = ('<html><head><title>页面</title></head><body><img alt="品牌Logo" src="old.png">'
           '<div class="hero"><img src="a.jpg"><img src="b.jpg"></div><img src="a.jpg">'
           '<script>setInterval(()=>{if(playing)show((current+1)%slides.length)},4000)</script></body></html>')
changed, n = sc.replace_logo_sources(generic, "logo.png")
ck("从 alt 找到标识",n==1 and 'src="logo.png"' in changed)
changed, n = sc.replace_carousel_images(changed, ["new.jpg"])
ck("只换横幅内指定图片",n==1 and changed.count('src="a.jpg"')==1 and sc.get_carousel_srcs(changed)==["new.jpg","b.jpg"])
changed = sc.apply_site_params(changed,dict(carousel_seconds=3,hover_color="red"))
ck("普通网页参数",sc.get_carousel_interval_ms(changed)==3000 and "nav a:hover" in changed)
with open(os.path.join(td,"model.html"),"w",encoding="utf8") as f:
    f.write('<img class="ph" src="">')
with open(os.path.join(td,"logo.psd"),"wb") as f:
    f.write(b"psd")
with open(os.path.join(td,"boxes.json"),"w") as f:
    f.write("{}")
ck("自检发现内页空图",any("空路径" in x for x in sc.audit_site_pages(os.path.join(td,"index.html"))[1]))
sc.export_site_bundle(os.path.join(td,"index.html"),zp,submission=True)
with zipfile.ZipFile(zp) as z:
    ck("作业包收录答题卡和 PSD，排除编辑器数据",{"答题卡.doc","logo.psd"}<=set(z.namelist()) and "boxes.json" not in z.namelist())
shutil.rmtree(_tmp_root, ignore_errors=True)

print("=== %s ===" % ("全部通过" if not nfail else "%d 条失败" % nfail))
sys.exit(1 if nfail else 0)
