# 文件读写用 fopen_s
标签: c, 文件
VS2019 下写 fopen_s(&fp, "data.txt", "w")，不要直接 fopen。
读完要 fclose(fp)；fscanf_s 读字符串同样要传宽度；文件打开后一定要判 fp == NULL 再用。
