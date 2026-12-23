# 递归要有终止条件和返回值
标签: c, 递归
阶乘：int f(int n){ if (n <= 1) return 1; return n * f(n - 1); }
斐波那契：if (n <= 2) return 1; return f(n-1) + f(n-2);
漏了 return 或终止条件写错会栈溢出；递归函数一定要声明返回类型。
