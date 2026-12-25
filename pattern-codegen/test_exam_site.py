import unittest
from site_template import build_site_page,audit_site
from vue3_template import build_vue3_demo_page
class Exam(unittest.TestCase):
    def setUp(self):
        self.topic='企业门户网站（青松快客）首页 index.html。导航：首页、出行咨询、旅客中心。「首页」为空链接；「出行咨询」为在新窗口打开；「旅客中心」为刷新当前页面打开；滚动图片。'
        self.assets=[dict(path=n,w=980,h=330,bytes=10000) for n in ['ref_青松快客.jpg','参考图/banner.jpg','images/banner.jpg','images/banner2.jpg','images/1.jpg','images/2.jpg']]
        self.page=build_site_page(self.topic,self.assets,{'model.html':'1'})[0]
    def test_brand(self):
        for html in (self.page,build_vue3_demo_page(self.topic,self.assets,{})[0]):
            self.assertIn('青松快客',html)
            self.assertNotIn('ref_',html)
            self.assertNotIn('参考图/banner',html)
    def test_portal_companion(self):
        topic = "明宏集团企业门户，关于我们新窗口打开，联系我们当前页刷新，页脚版权 000000000测试员。"
        assets = self.assets + [dict(path="images/logo.png", w=280, h=70, bytes=5000)]
        home = build_site_page(topic, assets, {"model.html": ""})[0]
        self.assertIn('href="model.html#about"', home)
        self.assertIn('href="">联系我们', home)
        files = {"index.html": home}
        page = build_vue3_demo_page(topic, assets, files)[0]
        for expected in ("明宏集团", "images/logo.png", "000000000测试员", "产业园区", "供应链服务",
                         'href="index.html"', 'src="./assets/vue3.js"', "Vue.createApp("):
            self.assertIn(expected, page)
        self.assertNotIn("核心特性演示", page)
        form = "用本地 Vue 制作明宏集团咨询表单。列表包含建筑、设计、服务三项；输入关键词筛选。"
        page = build_vue3_demo_page(form, assets, files)[0]
        for expected in ('["建筑", "设计", "服务"]', '{{ form.name }}', ':disabled="!canSubmit"',
                         'watch:', 'computed:', '@submit.prevent="submitForm"', 'v-for=', 'v-if=', 'v-show='):
            self.assertIn(expected, page)
        standalone = build_vue3_demo_page(form, [], {"model.html": ""})[0]
        self.assertIn("<h1>明宏集团</h1>", standalone)
        self.assertNotIn('href="index.html"', standalone)

    def test_links(self):
        self.assertIn('href="">旅客中心',self.page)
        paired=build_site_page(self.topic+'已给 model.html',self.assets)[0]
        self.assertIn('href="model.html" target="_self">旅客中心',paired)
    def test_audit(self):
        self.assertEqual(audit_site(self.topic,self.page),[])
        bad=self.page.replace('青松快客','企业门户').replace('href="">旅客中心','href="model.html">旅客中心').replace('images/1.jpg','ref_wrong.jpg').replace('galleryMove','broken')
        self.assertGreaterEqual(len(audit_site(self.topic,bad)),4)
    def test_picks(self):
        h=build_site_page(self.topic+'指定轮播：banner2.jpg。排除图片：banner.jpg。',self.assets)[0]
        self.assertNotIn('images/banner.jpg',h)
        self.assertIn('images/banner2.jpg',h)
        self.assertNotIn('本站为模板演示站点',h)
if __name__=='__main__':unittest.main()
