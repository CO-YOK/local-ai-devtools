#include <stdio.h>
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
	printf("%d的阶乘为：%.0f\n", n, fact);  //改：double配%f不是%d
	return 0;
}
