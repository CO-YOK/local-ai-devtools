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
