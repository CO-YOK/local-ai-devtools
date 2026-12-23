# C语言·字符串长度 C50
标签: C,字符串长度,C50
char s[]='cat'; sizeof(s) 与 strlen(s) 各是多少？
4 和 3。数组含末尾空字符，strlen 不计终止符。此处初始化应使用双引号。