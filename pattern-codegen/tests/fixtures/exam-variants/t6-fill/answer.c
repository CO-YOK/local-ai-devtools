#include <stdio.h>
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
	printf("偶数个数：%d\n", cnt);
	printf("偶数之和为：%d\n", sum);
	return 0;
}
