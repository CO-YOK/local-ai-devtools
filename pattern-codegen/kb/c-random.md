# C语言随机数初始化
标签: C语言,随机数,rand,srand
rand 产生伪随机整数。通常程序启动时用 srand((unsigned)time(NULL)) 初始化一次，并包含 stdlib.h 和 time.h；不要在每次循环里重复播种。
