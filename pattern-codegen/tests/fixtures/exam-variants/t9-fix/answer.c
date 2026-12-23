#include <stdio.h>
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
	printf("平均值为：%.2f\n", avg);
	printf("高于平均值的人数：%d\n", cnt);
	return 0;
}
