# C语言·文件读取 C23
标签: C语言,文件读取,C23
while(!feof(fp)) 为什么可能重复处理最后一条记录？
读取失败后才可能设置结束标志。改用 while(fgets(buf,sizeof buf,fp)!=NULL)，循环后用 ferror 检查错误。
