# 字符串读入与统计
标签: c, 字符串, 数组
读一整行用 fgets(buf, sizeof(buf), stdin)，别用 gets。
遍历字符串以 '\0' 为结束条件；统计字母/数字/空格用 (ch >= 'a' && ch <= 'z') 这类显式区间，不要靠 isalpha 之类未包含头文件的函数（只允许 stdio.h 时编不过）。
