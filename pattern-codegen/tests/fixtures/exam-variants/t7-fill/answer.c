#include <stdio.h>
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
	printf("最大值为：%.2f\n", max);
	return 0;
}
