# C语言EOF与文件读取
标签: C语言,EOF,文件,输入
读取字符时用 int 接收 fgetc 的结果，因为 EOF 需要与所有 unsigned char 值区分。常见循环是 while ((ch = fgetc(fp)) != EOF)，结束后检查是否为读取错误。
