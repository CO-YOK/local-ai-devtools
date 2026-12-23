# malloc 申请堆内存，用完要 free
标签: c, malloc, free, 堆内存
malloc 声明在 <stdlib.h>，申请大小写成 n * sizeof(int)，别只写 n。返回值要先检查是不是 NULL，NULL 直接用会崩。用完必须 free，free 之后把指针置成 NULL 避免悬空指针。
