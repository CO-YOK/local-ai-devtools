# -*- coding: utf-8 -*-
"""轮播圆点位置调整 / “更换位置”按钮识别逻辑的离线回归测试。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dot_position as dp
import site_template as st


nfail = 0


def check(name, cond, detail=""):
    global nfail
    if not cond:
        nfail += 1
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)[:160]) if detail and not cond else ""))


CLASSIC_HTML, _notes = st.build_site_page(
    "请制作一个“明宏集团”企业门户网站首页，页面居中，参照效果图，使用本地图片和 LOGO，"
    "顶部服务热线：0756-7231672。导航栏包含：首页、产品展示、园区招商、新闻中心、关于我们、人才招聘、"
    "联系我们；首页为空链接；关于我们在新窗口打开 model.html。页面包含轮播图、关于公司、新闻动态、"
    "联系方式、友情链接、搜索和版权信息。",
    [], {})

check("经典企业页识别 .c-dots", dp.find_dots_selector(CLASSIC_HTML) == ".c-dots",
      dp.find_dots_selector(CLASSIC_HTML))
check("经典企业页默认在右侧", dp.get_dot_position(CLASSIC_HTML) == "right",
      dp.get_dot_position(CLASSIC_HTML))

centered, sel = dp.set_dot_position(CLASSIC_HTML, "center")
check("设置居中返回 .c-dots", sel == ".c-dots", sel)
check("居中覆盖样式写入 head", centered.count("</head>") == 1
      and centered.find('data-ai-floater-dots="1"') < centered.find("</head>"))
check("居中样式：left 50% + translateX(-50%)",
      "left:50% !important" in centered and "transform:translateX(-50%) !important" in centered)
check("居中样式：清掉 right 并保留 bottom 14px",
      "right:auto !important" in centered and "bottom:14px !important" in centered
      and "top:auto !important" in centered)
check("原 .c-dots 规则没被改动",
      ".c-dots{position:absolute;right:16px;bottom:14px;display:flex;gap:7px;z-index:2}"
      in centered)
check("写回后能读回 center", dp.get_dot_position(centered) == "center",
      dp.get_dot_position(centered))
check("点按钮后一轮：right -> center", dp.next_dot_position("right") == "center")
check("点按钮后二轮：center -> left", dp.next_dot_position("center") == "left")
check("点按钮后三轮：left -> right", dp.next_dot_position("left") == "right")

cyc1, old1, new1, _ = dp.cycle_dot_position(CLASSIC_HTML)
check("cycle 从默认右到中间", (old1, new1) == ("right", "center"), (old1, new1))
cyc2, old2, new2, _ = dp.cycle_dot_position(cyc1)
check("cycle 中间到左边", (old2, new2) == ("center", "left"), (old2, new2))
check("左边样式为 left:16px、right:auto、bottom:14px",
      "left:16px !important" in cyc2 and "right:auto !important" in cyc2
      and "bottom:14px !important" in cyc2 and "transform:none !important" in cyc2)
cyc3, old3, new3, _ = dp.cycle_dot_position(cyc2)
check("cycle 左边回右边", (old3, new3) == ("left", "right"), (old3, new3))
check("右边样式为 right:16px、left:auto、bottom:14px",
      "right:16px !important" in cyc3 and "left:auto !important" in cyc3
      and "bottom:14px !important" in cyc3)
check("cover 样式始终只有一份", cyc3.count("data-ai-floater-dots=") == 1,
      cyc3.count("data-ai-floater-dots="))
check("重复设置 center 结果幂等", dp.set_dot_position(centered, "center")[0] == centered)

MODERN_HTML, _ = st.build_site_page(
    "请制作一个“安康医院”医院官网，包含预约挂号、科室导航与健康资讯。", [], {})
check("现代行业页识别 .hero-dots", dp.find_dots_selector(MODERN_HTML) == ".hero-dots",
      dp.find_dots_selector(MODERN_HTML))
modern_center, _ = dp.set_dot_position(MODERN_HTML, "center")
check("现代版居中保留顶部 top:22px",
      "top:22px !important" in modern_center and "bottom:auto !important" in modern_center
      and "left:50% !important" in modern_center)
check("现代版能读回 center", dp.get_dot_position(modern_center) == "center")

CRLF_HTML = ("<!DOCTYPE html>\r\n<html><head><style>\r\n"
             ".carousel-indicators{position:absolute;left:24px;bottom:10px;display:flex}\r\n"
             "</style></head><body><div class=\"carousel-indicators\">"
             "<button></button><button></button></div></body></html>\r\n")
crlf_center, crlf_sel = dp.set_dot_position(CRLF_HTML, "center")
check("通用 carousel-indicators 可居中", crlf_sel == ".carousel-indicators"
      and "bottom:10px !important" in crlf_center and dp.get_dot_position(crlf_center) == "center")
check("CRLF 页面插入样式仍全是 CRLF",
      "\n" not in crlf_center.replace("\r\n", "") and "\r\n" in crlf_center)
crlf_left, crlf_old, crlf_new, _ = dp.cycle_dot_position(crlf_center)
check("通用容器从 center 换到 left", (crlf_old, crlf_new) == ("center", "left"))
check("通用容器左右边距沿用原 24px", "left:24px !important" in crlf_left)

ID_HTML = ('<html><head><style>#heroDots{position:absolute;right:12px;top:8px}</style></head>'
           '<body><div id="heroDots"><button></button></div></body></html>')
check("仅 id 的圆点容器也支持", dp.find_dots_selector(ID_HTML) == "#heroDots")
id_center, _ = dp.set_dot_position(ID_HTML, "center")
check("仅 id 容器居中保留 top:8px", "top:8px !important" in id_center
      and "left:50% !important" in id_center and dp.get_dot_position(id_center) == "center")

try:
    dp.set_dot_position("<html><body><p>没有轮播</p></body></html>", "center")
    check("没有圆点时拒绝改动", False)
except ValueError as exc:
    check("没有圆点时拒绝改动", "没有找到轮播圆点" in str(exc))

POSITIVE = [
    "把轮播图片下面那个.给我放到中间去",
    "把轮播图片下面那个点给我放到中间去",
    "轮播图的小圆点放中间",
    "把轮播图的点调到中间",
    "轮播指示器居中",
    "把轮播图片下面那个点放到左边",
    "轮播图的小圆点靠左",
    "把轮播图下面的点放到右边",
    "左右两边有箭头，轮播图的小圆点放左边",
    "轮播小圆点移到右边",
    "把 banner 的圆点居中",
]
EXPECTED = ["center", "center", "center", "center", "center", "left", "left", "right",
            "left", "right", "center"]
for text, want in zip(POSITIVE, EXPECTED):
    got = dp.requested_dot_position(text)
    check("要求识别：" + text, got == want, got)

NEGATIVE = [
    "",
    "把标题居中",
    "轮播图下面的内容居中",
    "轮播图的左右箭头往下一点，标题居中",
    "轮播图下面那个按钮放到中间",
    "把页面上的小圆点放到中间",
    "把导航栏居中，轮播图保留左右箭头",
]
for text in NEGATIVE:
    got = dp.requested_dot_position(text)
    check("不应误判：" + (text or "(空)"), got == "", got)

print("=== %s ===" % ("全部通过" if not nfail else "%d 条失败" % nfail))
sys.exit(1 if nfail else 0)
