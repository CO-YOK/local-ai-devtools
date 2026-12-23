// 一、填空题
// 编写程序：输入n个同学的考试分数，计算总分，统计高于80分的学生人数。阅读下面不完整代码，补全空缺，在VS上编译运行。
#include <stdio.h>
int main()
{
	int n;            //学生人数
	double score = 0; //成绩
	double sum = 0;   //总分
	int high_cnt = 0; //80分以上计数
	printf("请输入学生人数n：");
	scanf_s("%d", &n);
	if(__________)  //判断人数不能小于等于0
	{
		printf("人数输入错误！\n");
		return 0;
	}
	for(int i = 1; i <= n; __________)
	{
		printf("请输入第%d位同学成绩：",i);
		scanf_s("%lf",__________);  //读取成绩
		sum += score;
		if(score > 80)
		{
			__________; //高分人数自增
		}
	}
	printf("总分为：%.2f\n",sum);
	printf("80分以上人数：%d\n",__________);
	return 0;
}
