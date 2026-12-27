REVIEW_EXERCISES = {
    "成绩统计填空": """复习题：成绩统计填空。
用C语言补全并写出完整可编译程序。输入学生人数n，n必须大于0。循环输入n个double成绩，累计总分，并统计严格高于80分的成绩人数。最后输出总分（保留两位小数）和高于80分人数。正确使用scanf_s、%lf、地址符、循环更新和计数自增。给出简短解题说明。""",
    "二维循环改错": """复习题：二维循环改错。
用C语言写出修正后的完整程序。循环row=1..4、col=1..5，矩阵元素按row*col+(col-1)计算。第3行不输出任何元素；第2行第4列不打印数字，但打印制表符占位，继续输出该行后续列。其他元素按原公式输出并保持列对齐。修正条件判断中的赋值错误和会误跳过后续列的循环控制错误。原文档中的矩阵图片无法读取，因此以题目文字和给出的代码公式为准。说明每处修改原因。""",
    "冒泡排序": """复习题：冒泡排序。
用C语言写出可运行的升序冒泡排序程序。输入数组长度n和n个整数，检查n在合理范围内，输出排序前后数组。相邻元素逆序时交换，每一趟缩小内层比较范围，可使用swapped标记提前结束。说明外层趟数、内层范围和交换逻辑。""",
    "水果店计价": """复习题：水果店计价。
用C语言写出完整程序并定义自定义价格计算函数。输入购买重量kg（浮点数）和会员标记（1会员、0非会员）。计费重量不足整千克时按整千克向上取整，使用ceil并包含math.h。计费重量2kg以内（含2kg）按8元/kg；超过2kg的部分按5元/kg。会员在总价基础上打8.5折，非会员不打折。验证重量和会员标记，输出应付金额并保留两位小数。""",
    "图书结构体综合题": """复习题：图书结构体综合题。
用C语言定义Book结构体，含编号int、书名字符串、价格double、库存int、分类字符串。输入6本图书的信息。功能一按价格从低到高排序并只显示书名和价格。功能二随机删除一本，正确移动数组元素并输出剩余图书。功能三允许用户通过编号选择一本书并修改价格，然后输出所有图书完整信息。字符串输入要安全处理，随机数初始化一次，并检查输入和数组范围。给出完整可编译程序和分步说明。""",
    "C语言·数组最值和平均数": """复习题：数组统计。
输入10个整数，输出最大值、最小值和平均数，再按原顺序打印数组。平均数保留两位小数，避免整数除法截断。检查每个输入是否成功，并说明遍历数组时的下标范围。""",
    "C语言·素数判断函数": """复习题：素数判断。
编写 isPrime 函数判断输入整数是否为素数，输出 1 到 n 中所有素数及其个数。小于2的数不是素数，试除范围可到平方根。说明函数返回值和循环边界。""",
    "C语言·二维矩阵对角线": """复习题：矩阵对角线求和。
输入一个 3×3 整数矩阵，分别计算主对角线和副对角线元素之和。使用二维数组和嵌套循环，中心元素按题意分别计入两次。说明下标关系并检查输入。""",
    "C语言·字符串字符统计": """复习题：字符串分类计数。
使用 fgets 读入一行文本，统计英文字母、数字、空格和其他字符数量。处理末尾换行，遍历到 '\\0' 停止，不能越过字符数组边界。说明各类字符判断条件。""",
    "C语言·递归计算阶乘": """复习题：递归阶乘。
编写递归函数计算非负整数 n 的阶乘，检查输入范围并处理 0!=1。说明递归出口和递归调用如何逐步接近出口，避免超出整数类型范围。""",
    "C语言·学生结构体排序": """复习题：学生成绩排序。
定义学生结构体，包含学号、姓名和成绩，输入5名学生信息，按成绩从高到低排序并输出。成绩相同时按学号升序。说明结构体成员访问和交换方式。""",
    "C语言·菜单计算器": """复习题：switch菜单计算器。
输入两个数和运算符，使用 switch 完成加、减、乘、除。处理除数为0、无效运算符和输入失败，输出小数结果并说明每个 case 的 break 作用。""",
    "C语言·二分查找": """复习题：有序数组查找。
在升序整数数组中用二分查找目标值，找到时输出下标，未找到输出提示。明确数组长度、左右边界和中点更新，说明二分查找要求数据预先有序。""",
    "C语言·文件统计字符": """复习题：文件字符统计。
使用 VS2019 安全函数打开文本文件并逐字符读取，统计字符总数和换行数，处理文件不存在及读取结束，最后关闭文件。说明 EOF 的用途和错误处理。""",
    "C语言·指针交换变量": """复习题：指针交换。
编写函数 swap(int *a, int *b) 交换两个整数，并在 main 中验证交换前后的结果。说明取地址符、解引用和普通值传递的区别。""",
    "C语言·冒泡排序与提前结束": """复习题：冒泡排序优化。
输入不超过20个整数，使用冒泡排序升序排列。每趟记录是否发生交换，如果没有交换就提前结束。输出排序前后数据并检查 j+1 不越界。""",
    "网页·HTML个人介绍页": """网页练习：个人介绍页。
使用 HTML5 语义结构制作个人介绍页面，包含页眉、导航、头像占位、简介、兴趣列表和页脚。为导航链接设置页面内锚点，为图片提供合适的替代文本。""",
    "网页·CSS响应式卡片": """网页练习：响应式信息卡片。
使用 CSS 制作三张信息卡片，宽屏并排、窄屏自动换行。卡片包含标题、说明和按钮，使用 Flex 或 Grid 布局，保证内容不会溢出屏幕。""",
    "网页·表格隔行与悬停": """网页练习：数据表格样式。
制作包含表头和至少五行数据的 HTML 表格，使用 CSS 设置边框、内边距、隔行底色和鼠标悬停效果。使用 thead、tbody 和 nth-child 选择器。""",
    "网页·按钮计数器": """网页练习：点击计数器。
页面显示数字和增加、减少、重置三个按钮。使用 JavaScript 事件监听器更新数字，限制数字不能低于0，不使用内联 onclick。""",
    "网页·表单校验": """网页练习：注册表单。
制作包含姓名、邮箱、密码和确认密码的表单。提交时检查必填项、邮箱格式和两次密码是否一致，在页面内显示中文错误或成功提示，不刷新页面。""",
    "网页·Vue2待办清单": """网页练习：Vue 2待办清单。
使用本地 Vue 2 文件构建待办清单，可添加任务、标记完成和删除任务。用 v-model、v-for、v-on 和 v-bind 实现交互，为循环项设置稳定 key，不使用网络资源。""",
    "网页·Vue2条件显示": """网页练习：Vue 2条件显示。
制作按钮控制一段说明文字显示或隐藏的页面，分别演示 v-if 和 v-show 的区别。使用 Vue 2 data 与 methods，页面通过本地脚本运行。""",
    "网页·Vue2商品总价": """网页练习：Vue 2购物清单。
列出三种商品及单价，使用数量输入框计算总价。用 v-model 绑定数量、computed 计算金额，防止数量为负数，并为商品列表设置 key。""",
    "网页·FAQ折叠面板": """网页练习：常见问题折叠面板。
制作三个问题条目，点击标题展开或收起答案。使用语义按钮和 JavaScript 事件监听，支持重复点击恢复状态，并让键盘焦点清楚可见。""",
    "网页·深浅主题切换": """网页练习：深浅主题切换。
制作主题切换按钮，通过 JavaScript 的 classList.toggle 切换 CSS 类。页面应有明显的深浅色对比，按钮再次点击可恢复，使用本地资源。""",
    "网页·图片画廊占位": """网页练习：离线图片画廊。
用 HTML 和 CSS 制作响应式图片画廊，使用项目本地图片或带文字的占位块，不加载远程图片。为图片写 alt，并控制图片在卡片中等比例显示。""",
    "网页·Vue2筛选列表": """网页练习：Vue 2列表筛选。
使用 Vue 2 展示一组本地商品，输入关键词后筛选名称。使用 v-model、computed 和 v-for，并说明 computed 如何随输入变化更新结果。"""
}


from pathlib import Path
import re

EXTRA_DRILLS = [
    ('C语言·指针与数组 C49', 'int a[]={4,7}; int *p=a; *(p+1) 是多少？', '7。数组名在此处转换为首元素指针，p+1 指向第二个元素。'),
    ('C语言·字符串长度 C50', "char s[]='cat'; sizeof(s) 与 strlen(s) 各是多少？", '4 和 3。数组含末尾空字符，strlen 不计终止符。此处初始化应使用双引号。'),
    ('C语言·函数返回值 C51', 'int f(void){return 5;} 调用 f() 得到什么？', '5。return 将结果交给调用方。'),
    ('C语言·逻辑短路 C52', 'int x=0; if(x && ++x){} 后 x 是多少？', '0。逻辑与左侧为假时右侧不执行。'),
    ('C语言·数组越界 C53', 'int a[3]; a[3] 合法吗？', '不合法。下标范围为 0 到 2，a[3] 越界。'),
    ('C语言·指针解引用 C54', 'int n=8; int *p=&n; *p=2; n 是多少？', '2。通过解引用修改了 n。'),
    ('C语言·除法结果 C55', '9/4 与 9.0/4 的结果各是什么？', '整数除法为 2，浮点除法为 2.25。'),
    ('C语言·循环次数 C56', 'for(int i=0;i<4;i++) 执行几次？', '4 次，i 依次为 0、1、2、3。'),
    ('C语言·字符串比较 C57', '判断两个字符串内容相等使用什么？', 'strcmp(a,b)==0，并包含 string.h。'),
    ('C语言·文件读取 C58', 'fgets 成功读取时返回什么？', '返回传入的目标缓冲区指针，失败或到达文件尾且未读到字符时返回 NULL。'),
    ('C语言·变量初始化 C59', '局部 int 未初始化便参与运算安全吗？', '不安全，先赋初值再读取。'),
    ('C语言·switch贯穿 C60', 'case 后忘记 break 可能怎样？', '会继续执行后续 case 语句，直到遇到 break 或 switch 结束。'),
    ('C语言·函数参数 C61', 'C 函数传普通 int 参数默认如何传递？', '传值，函数修改形参不会直接修改调用处变量。需传指针才能间接修改。'),
    ('C语言·动态内存 C62', 'malloc 成功后怎样释放？', '调用 free(ptr)，并确保只释放有效且尚未释放的分配结果。'),
    ('C语言·字符输入 C63', 'scanf_s 读取字符为何常在格式串前加空格？', "格式串 ' %c' 跳过前导空白，包括之前输入留下的换行。"),
    ('C语言·递归基例 C64', '递归函数的基例作用是什么？', '停止继续递归，并给出最简单情况的结果。'),
    ('C语言·取地址 C65', '表达式 &x 表示什么？', '取得变量 x 的地址，可赋给类型匹配的指针。'),
    ('C语言·结构体成员 C66', '结构体变量 s 访问成员 age 用什么符号？', 's.age 使用点号。结构体指针则使用箭头。'),
    ('C语言·二维数组下标 C67', 'int a[2][3]; a[1][2] 是第几行第几列？', '第二行第三列。C 数组下标从 0 开始。'),
    ('C语言·break作用 C68', '循环中的 break 会做什么？', '立即结束当前最内层循环，执行循环之后的语句。'),
    ('网页·HTML标题 W69', '页面一级主标题通常使用什么元素？', '使用 h1，一个页面的主要标题层级应清楚。'),
    ('网页·HTML链接 W70', '链接到 help.html 的基本写法是什么？', "<a href='help.html'>帮助</a>。"),
    ('网页·HTML图片 W71', 'img 的 alt 属性有什么用途？', '提供图片替代文本，供辅助技术或图片无法显示时使用。'),
    ('网页·CSS文字颜色 W72', '设置文字为蓝色使用什么属性？', 'color，例如 color:blue。'),
    ('网页·CSS背景色 W73', '设置元素背景颜色用什么属性？', 'background-color。'),
    ('网页·CSS类选择器 W74', "选择 class='card' 元素的选择器是什么？", '.card。'),
    ('网页·CSS盒模型 W75', 'margin 与 padding 的主要区别是什么？', 'padding 是边框内的内边距，margin 是边框外的外边距。'),
    ('网页·CSS居中 W76', '块元素水平居中常见的左右外边距写法是什么？', 'margin-left:auto; margin-right:auto，元素需有受限宽度。'),
    ('网页·JS变量 W77', '声明可重新赋值的块级变量用 let 还是 const？', '用 let。const 绑定不能重新赋值。'),
    ('网页·JS点击事件 W78', '给按钮添加点击处理器常用哪个 API？', "button.addEventListener('click', handler)。"),
    ('网页·JS条件 W79', 'JavaScript 条件分支关键字是什么？', 'if，条件为真执行对应代码块。'),
    ('网页·JS输出 W80', '在网页元素中安全显示普通文字用哪个属性？', 'textContent。'),
    ('网页·JS数组长度 W81', '读取数组元素个数使用什么属性？', 'array.length。'),
    ('网页·HTML表单 W82', '输入邮箱常用的 input type 是什么？', "type='email'，浏览器可提供基础格式校验。"),
    ('网页·响应式布局 W83', '页面应添加什么 meta 让移动端视口按设备宽度布局？', 'viewport meta，通常含 width=device-width, initial-scale=1。'),
    ('网页·CSS媒体查询 W84', '针对屏幕宽度小于 600px 添加规则使用什么？', '@media (max-width:600px) { ... }。'),
    ('网页·Flex布局 W85', '启用 Flex 布局写什么？', '父容器设置 display:flex。'),
    ('网页·HTML列表 W86', '无序列表及列表项分别用什么元素？', 'ul 和 li。'),
    ('网页·HTML注释 W87', 'HTML 注释的基本标记是什么？', '<!-- 注释内容 -->。'),
    ('网页·JS严格相等 W88', '判断值和类型都相等用哪个运算符？', '===。'),
    ('网页·CSS圆角 W89', '圆角属性叫什么？', 'border-radius。'),
    ('网页·HTML脚本 W90', '引入本地 app.js 使用什么元素？', "<script src='app.js' defer></script>，defer 让脚本在文档解析后执行。"),
    ('网页·Vue绑定 W91', 'Vue 2 中点击事件简写是什么？', '@click，等价于 v-on:click。'),
    ('网页·Vue循环 W92', 'Vue 2 中循环列表使用什么指令？', 'v-for，并为每项提供稳定唯一的 key。'),
    ('网页·CSS隐藏 W93', 'display:none 对元素布局有何影响？', '元素不显示且不占据布局空间。'),
    ('网页·HTML语义 W94', '页面导航区域适合使用什么元素？', 'nav。'),
    ('网页·JS长度 W95', '字符串 s 的字符长度常用什么属性？', 's.length。'),
    ('网页·HTML按钮 W96', '不提交表单的按钮应设置什么 type？', "type='button'。"),
    ('网页·CSS优先级 W97', '同等条件下 ID 选择器与类选择器谁优先？', 'ID 选择器通常优先级更高。'),
]

SHORT_ANSWERS = {}
for path in sorted(Path(__file__).with_name("kb").glob("drill-*.md")):
    title,tags,q,ans=path.read_text(encoding="utf8").splitlines()
    name=title[2:]; num=name.split()[-1]
    REVIEW_EXERCISES[name]=q
    SHORT_ANSWERS[num]=(name,q,ans)
for name,q,ans in EXTRA_DRILLS:
    num=name.split()[-1]
    REVIEW_EXERCISES[name]=q
    SHORT_ANSWERS[num]=(name,q,ans)


def lookup_drill(text):
    text = re.sub(r"^【问答领域：(综合|C语言|网页)】", "", text).strip().strip("?？").strip()
    text = re.sub(r"^(C语言|网页)[：:]\s*", "", text)
    if text in ("题库","题目列表"):
        return "输入 ？C01？ 或 ？W01？ 查看题目和解析。\n" + "\n".join(v[0] for v in SHORT_ANSWERS.values())
    for num,(name,q,a) in SHORT_ANSWERS.items():
        if text.upper()==num or text==name:
            return name+"\n"+q+"\n参考答案和解析\n"+a
        if text in (q.rstrip("？?"),q):
            return a
        if text==q+"只答数字" and re.match(r"^-?[0-9]+。", a):
            return a.split("。")[0]
    return None


# 仅匹配短的独立网页问题，带条件的追问和调试题交给模型。
WEB_RECIPES = (
    (r"(?:图片)?轮播(?:图)?(?:效果)?", """用一个数组保存图片，用下标记录当前项。定时器切换图片，下标对图片数量取余就能循环。把下面代码放入 HTML 的 body，并将两张图放入 images 文件夹。
<img id="slide" src="images/banner2.jpg" alt="广告 1" style="width:100%;height:320px;object-fit:cover">
<button id="prev" type="button">上一张</button>
<button id="pause" type="button">暂停</button>
<button id="next" type="button">下一张</button>
<script>
const paths = ['images/banner2.jpg','images/banner3.jpg'];
const slide = document.getElementById('slide');
let index = 0;
function change(step) {
  index = (index + step + paths.length) % paths.length;
  slide.src = paths[index];
  slide.alt = '广告 ' + (index + 1);
}
document.getElementById('prev').onclick = () => change(-1);
document.getElementById('next').onclick = () => change(1);
const play = () => setInterval(() => change(1), 4000);
let timer = play();
document.getElementById('pause').onclick = function () {
  if (timer) { clearInterval(timer); timer = null; }
  else { timer = play(); }
  this.textContent = timer ? '暂停' : '播放';
};
</script>
等待 4 秒看是否切图，暂停后应仍能手动翻页。"""),
    (r"(?:导航栏?|菜单)(?:水平)?(?:居中)?(?:等宽|均分)(?:效果)?", """让导航使用 Flex 布局，每项分配相同的剩余空间。
<nav><a href="#">首页</a><a href="model.html">简介</a></nav>
<style>nav{display:flex}nav a{flex:1;text-align:center}nav a:hover{color:blue}</style>"""),
    (r"(?:div|元素|盒子|内容)?(?:水平垂直|垂直水平|上下左右)?居中", """父容器使用 Flex。justify-content 控制主轴，align-items 控制交叉轴。垂直居中需要父容器有可用高度。
<div style="display:flex;justify-content:center;align-items:center;height:240px"><span>居中内容</span></div>"""),
    (r"(?:插入|添加|显示)?图片(?:标签)?", """img 用 src 指定图片相对路径，alt 提供替代文字。
<img src="images/1.jpg" alt="蓝色汽车" style="max-width:100%;height:auto">"""),
    (r"(?:在)?新窗口打开(?:超)?链接|(?:超)?链接(?:在)?新窗口打开", """用 target 指定新浏览上下文，浏览器可能以新标签页展示。
<a href="model.html" target="_blank" rel="noopener">公司简介</a>"""),
    (r"(?:制作)?表单(?:元素)?", """form 的 action 指定提交地址，name 是提交字段名，required 表示必填。
<form action="model.html" method="get"><label>业务<input name="q" required></label><button type="submit">搜索</button></form>"""),
    (r"(?:css)?盒模型", "标准盒模型由内容、内边距 padding、边框 border、外边距 margin 组成。设 box-sizing:border-box 后，指定宽度包含内边距和边框，仍不包含外边距。"),
    (r"div(?:和|与)span(?:区别|有什么区别)", "div 默认是块级容器，通常独占一行。span 默认是行内容器，适合标记一句话中的部分文字。CSS 的 display 可以改变两者布局。"),
    (r"(?:id(?:与|和)class|class(?:与|和)id)(?:区别|有什么区别)", "id 在文档中应唯一，CSS 用 #title 选择。class 可复用，一个元素可拥有多个类，CSS 用 .item 选择。"),
    (r"html(?:5)?", "HTML 是超文本标记语言，用标签表达网页结构。head 放元信息，body 放可见内容。CSS 控制外观，JavaScript 处理交互。"),
)


def web_recipe(question):
    import re
    q = re.sub(r"\s+", "", question).strip("？?。！!")
    if q.startswith("【问答领域：C语言】"):
        return ""
    q = re.sub(r"^【问答领域：(网页|综合)】", "", q)
    if re.fullmatch(r"(?:什么是)?html5?(?:是什么)?",q,re.I):
        return WEB_RECIPES[-1][1]
    q = re.sub(r"^(?:请问|请)?(?:如何|怎么|怎样|什么是)?(?:使用|用)?(?:html(?:5)?(?:css)?(?:js)?)?(?:如何|怎么|怎样)?(?:实现|制作|写出|做)?", "", q, flags=re.I) or q
    q = re.sub(r"是什么$|怎么写$|如何实现$|怎么实现$","", q.replace("的",""))
    for pattern, answer in WEB_RECIPES:
        if re.fullmatch(pattern,q,re.I):
            return answer
    return ""
