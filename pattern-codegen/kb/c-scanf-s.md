# C 语言读入必须用 scanf_s
标签: c, 输入, 编译错误
VS2019 默认把 scanf 判成 C4996 错误，所以读入一律写 scanf_s。
scanf_s 遇到 %c 和 %s 时要在地址后面多传一个缓冲区大小，例如 scanf_s("%c", &op, (unsigned)sizeof(op))；漏了这个参数会直接崩。
gets/strcpy/strcat/sprintf 同样是不安全函数，改用 fgets/strncpy_s/sprintf_s。
