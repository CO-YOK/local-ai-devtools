# switch 的 case 必须是整型常量
标签: c, switch, 分支
switch 后面跟整型表达式，case 后面必须是整型常量，写 case day == 1 会编译不过。每个 case 结尾写 break，否则会穿透执行下一个 case。多个 case 共用一段代码时把 case 连着写、中间不写 break。default 兜住其余情况。
