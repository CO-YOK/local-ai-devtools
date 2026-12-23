# 数学库函数要 include <math.h>
标签: c, math.h, 库函数
sqrt、pow、fabs 都声明在 <math.h> 里，忘了 include 会编译报错。它们的参数和返回值都是 double。pow(2, 10) 的结果是 double，按整数形式打印要写 %.0f。
