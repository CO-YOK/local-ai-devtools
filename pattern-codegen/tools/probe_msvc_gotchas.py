# -*- coding: utf-8 -*-
"""MSVC(VS2019 v142) 与 C99/gcc 的差异实测：一段段小程序丢给 cl，看哪些写法真编不过。
目的是找出「变长数组」那一类的其它约束，别凭记忆写规则。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\probe_msvc_gotchas.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

CASES = [
    ("变长数组 VLA", "int main(void){int n=5;int a[n];a[0]=1;printf(\"%d\",a[0]);return 0;}"),
    ("指定初始化器 [i]=", "int main(void){int n=3;int a[3]={[0]=1,[2]=3};printf(\"%d\",a[2]);return 0;}"),
    ("复合字面量 (int[]){}", "int main(void){int *p=(int[]){1,2,3};printf(\"%d\",p[2]);return 0;}"),
    ("bool/true 未带头文件", "int main(void){bool b=true;if(b)printf(\"1\");return 0;}"),
    ("M_PI（math.h）", "#include <math.h>\nint main(void){printf(\"%.2f\",M_PI);return 0;}"),
    ("bits/stdc++.h", "#include <bits/stdc++.h>\nint main(void){printf(\"1\");return 0;}"),
    ("未声明就调用后面的函数", "int main(void){printf(\"%d\",f(2));return 0;}\nint f(int x){return x*2;}"),
    ("全角分号／括号", "int main(void){int a=1；printf(\"%d\",a);return 0;}"),
    ("中文变量名", "int main(void){int 数量=3;printf(\"%d\",数量);return 0;}"),
    ("声明夹在语句之后", "int main(void){int a=1;printf(\"%d\",a);int b=2;printf(\"%d\",b);return 0;}"),
    ("for 内声明", "int main(void){for(int i=0;i<3;i++)printf(\"%d\",i);return 0;}"),
    ("// 行注释", "int main(void){printf(\"1\"); // ok\nreturn 0;}"),
    ("strdup", "#include <string.h>\nint main(void){char *p=strdup(\"ab\");printf(\"%s\",p);return 0;}"),
    ("hypot", "#include <math.h>\nint main(void){printf(\"%.1f\",hypot(3.0,4.0));return 0;}"),
    ("%lld 打印 long long", "int main(void){long long x=1234567890123LL;printf(\"%lld\",x);return 0;}"),
    ("零长数组", "int main(void){int a[0];(void)a;return 0;}"),
    ("main 无 return", "int main(void){printf(\"1\");}"),
    ("scanf 裸用（C4996）", "int main(void){int n;scanf(\"%d\",&n);printf(\"%d\",n);return 0;}"),
    ("scanf_s %s 漏缓冲区大小", "int main(void){char s[8];scanf_s(\"%s\",s);printf(\"%s\",s);return 0;}"),
    ("柔性数组成员", "struct T{int n;int a[];};\nint main(void){printf(\"1\");return 0;}"),
    ("typedef 匿名结构体", "typedef struct{int x;} P;\nint main(void){P p;p.x=1;printf(\"%d\",p.x);return 0;}"),
    ("三目 + 逗号表达式", "int main(void){int a=(1,2);printf(\"%d\",a);return 0;}"),
]

print("cl:", S._VC["cl"] or "没找到")
print("%-26s %-8s %s" % ("写法", "结果", "编译器首条信息"))
print("-" * 96)
for name, code in CASES:
    st, errs, diag, rstate, out = S.build_c(code, ".c", stdin=None)
    note = ""
    if errs:
        note = errs[0][:56]
    elif diag:
        note = "警告: " + diag[0][:44]
    print("%-26s %-8s %s" % (name, st, note))
