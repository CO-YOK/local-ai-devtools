#include <stdio.h>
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
	printf("最大公约数为：%d\n", m);
	printf("最小公倍数为：%d\n", a / m * b);   //最小公倍数=a*b/公约数
	return 0;
}
