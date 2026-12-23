#include <stdio.h>
int main(void)
{
	int s, cnt = 0;                  //s:因子之和, cnt:完数个数
	printf("100以内的完数：\n");
	for (int i = 2; i <= 100; i++)   //逐个判断2~100
	{
		s = 0;
		for (int d = 1; d < i; d++)  //累加全部真因子
		{
			if (i % d == 0) s += d;
		}
		if (s == i) { printf("%d\n", i); cnt++; }   //完数
	}
	printf("完数个数：%d\n", cnt);
	return 0;
}
