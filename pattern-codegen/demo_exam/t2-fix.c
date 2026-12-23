// 二、改错题
// 
// 要求：第3行全部元素不输出；第2行第4个元素不输出，输出空格占位保持对齐，其余全部打印。
// 找出下面代码全部错误并改正，注释不用修改。
#include <stdio.h>
int main()
{
	int row, col;
	for(row = 1; row <= 4; row++)   //外循环控制行
	{
		for(col = 1; col <= 5; col++) //内循环控制列
		{
			//第3行全部不输出
			if(row = 3)
			{
				break;
			}
			//第2行第4个元素不输出，打印空格占位
			if(row==2 && col==4)
			{
				printf("\t");
				break;
			}
			printf("%d\t", row*col + (col-1));
		}
		printf("\n");
	}
	return 0;
}
