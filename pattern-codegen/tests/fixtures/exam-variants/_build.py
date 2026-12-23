# -*- coding: utf-8 -*-
# Build & verify script for exam-variants fixtures.
# Writes each answer.c as GBK+CRLF, compiles with cl.exe (vcvars64), runs it
# feeding the sample INPUT, prints compile log (for warning check) and real stdout.
import subprocess, os, io

ROOT = os.path.dirname(os.path.abspath(__file__))
VCVARS = r"C:\Program Files (x86)\Microsoft Visual Studio\2019\Community\VC\Auxiliary\Build\vcvars64.bat"

T6 = '''#include <stdio.h>
int main(void)
{
	int n;            //正整数个数
	int num;          //每次输入的整数
	int sum = 0;      //偶数之和
	int cnt = 0;      //偶数个数
	printf("请输入正整数个数n：");
	scanf_s("%d", &n);
	for (int i = 1; i <= n; i++)   //循环n次读入n个整数
	{
		printf("请输入第%d个整数：", i);
		scanf_s("%d", &num);
		if (num % 2 == 0)          //能被2整除即为偶数
		{
			sum += num;            //偶数累加
			cnt++;                 //偶数计数
		}
	}
	printf("偶数个数：%d\\n", cnt);
	printf("偶数之和为：%d\\n", sum);
	return 0;
}
'''

T7 = '''#include <stdio.h>
int main(void)
{
	int n;               //数的个数
	double num;          //每次输入的数
	double max = -1;     //最大值初值取-1，比任何正数都小
	printf("请输入数的个数n：");
	scanf_s("%d", &n);
	for (int i = 1; i <= n; i++)   //循环读入n个正实数
	{
		printf("请输入第%d个数：", i);
		scanf_s("%lf", &num);
		if (num > max)             //比当前最大值大就更新
		{
			max = num;             //更新最大值
		}
	}
	printf("最大值为：%.2f\\n", max);
	return 0;
}
'''

T8 = '''#include <stdio.h>
int main(void)
{
	int n;
	int i = 1;
	double fact = 1;      //用double保存阶乘结果
	printf("请输入正整数n：");
	scanf_s("%d", &n);            //改：scanf_s需要变量地址，补&
	while (i <= n)                //改：循环条件改为i<=n，从1乘到n
	{
		fact = fact * i;          //累乘
		i++;
	}
	printf("%d的阶乘为：%.0f\\n", n, fact);  //改：double配%f不是%d
	return 0;
}
'''

T9 = '''#include <stdio.h>
int main(void)
{
	int a[5];
	int sum = 0;
	double avg;
	int cnt = 0;
	printf("请输入5个整数：");
	for (int i = 0; i < 5; i++)   //改：循环上限i<5，读满5个数
	{
		scanf_s("%d", &a[i]);     //改：数组元素取地址要加&
		sum += a[i];              //累加求和
	}
	avg = sum / 5.0;              //求平均值
	for (int i = 0; i < 5; i++)
	{
		if (a[i] > avg)           //改：=写错，应为比较>
		{
			cnt++;                //统计高于平均值的人数
		}
	}
	printf("平均值为：%.2f\\n", avg);
	printf("高于平均值的人数：%d\\n", cnt);
	return 0;
}
'''

T10 = '''#include <stdio.h>
int main(void)
{
	int s, cnt = 0;                  //s:因子之和, cnt:完数个数
	printf("100以内的完数：\\n");
	for (int i = 2; i <= 100; i++)   //逐个判断2~100
	{
		s = 0;
		for (int d = 1; d < i; d++)  //累加全部真因子
		{
			if (i % d == 0) s += d;
		}
		if (s == i) { printf("%d\\n", i); cnt++; }   //完数
	}
	printf("完数个数：%d\\n", cnt);
	return 0;
}
'''

T11 = '''#include <stdio.h>
int main(void)
{
	int a, b, m, n, t;
	printf("请输入两个正整数：");
	scanf_s("%d %d", &a, &b);
	m = a; n = b;
	while (n != 0)                   //辗转相除求最大公约数
	{
		t = m % n;
		m = n;
		n = t;
	}
	printf("最大公约数为：%d\\n", m);
	printf("最小公倍数为：%d\\n", a / m * b);   //最小公倍数=a*b/公约数
	return 0;
}
'''

CASES = {
	"t6-fill":  (T6,  "4\n1 2 3 8\n"),
	"t7-fill":  (T7,  "4\n3.5 12.25 2 7.8\n"),
	"t8-fix":   (T8,  "5\n"),
	"t9-fix":   (T9,  "1 2 3 4 5\n"),
	"t10-plain": (T10, ""),
	"t11-plain": (T11, "12 18\n"),
}

log = []
for name, (src, stdin_data) in CASES.items():
    d = os.path.join(ROOT, name)
    cfile = os.path.join(d, "answer.c")
    with io.open(cfile, "w", encoding="gbk", newline="\r\n") as f:
        f.write(src)
    cmd = 'call "%s" >nul && cd /d "%s" && cl /nologo /W3 answer.c /Feanswer.exe' % (VCVARS, d)
    p = subprocess.run(cmd, capture_output=True, shell=True)
    out = p.stdout.decode("gbk", errors="replace")
    err = p.stderr.decode("gbk", errors="replace")
    log.append("===== %s compile rc=%d\n%s%s" % (name, p.returncode, out, err))
    if p.returncode == 0:
        r = subprocess.run([os.path.join(d, "answer.exe")], input=stdin_data.encode("gbk"),
                           capture_output=True)
        so = r.stdout.decode("gbk", errors="replace")
        log.append("----- %s run rc=%d stdin=%r\n%s" % (name, r.returncode, stdin_data, so))
    else:
        log.append("----- %s SKIPPED RUN (compile failed)" % name)

text = "\n".join(log)
with io.open(os.path.join(ROOT, "_out.txt"), "w", encoding="utf-8", newline="\n") as f:
    f.write(text)
print(text)
