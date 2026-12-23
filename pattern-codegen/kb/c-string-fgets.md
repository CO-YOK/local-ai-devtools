# 字符串读入用 fgets
标签: c, 字符串, fgets, 安全函数
gets 已经从标准里移除，读一行一律用 fgets(s, sizeof(s), stdin)。fgets 会把换行符一起读进来，用 strcspn(s, "\n") 找到它的位置再置成 '\0'。字符串以 '\0' 结尾，处理长度时不要把结尾符算进去。
