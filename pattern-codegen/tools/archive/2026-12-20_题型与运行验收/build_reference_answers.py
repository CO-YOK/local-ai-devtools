# -*- coding: utf-8 -*-
"""复习题五道大题的人工参考答案：用工具自己的编译+运行链路（VS2019 cl 14.29）实测，
产出 reference_run.json，供与 AI 生成结果逐题比对。
跑法：ai\\py312-cuda\\Scripts\\python.exe tools\\build_reference_answers.py"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server as S  # noqa: E402

OUT = os.path.join(ROOT, "reports", "2026-12-20_题型与运行验收", "reference_run.json")

T1 = r'''#include <stdio.h>
int main()
{
	int n;				//学生人数
	double score = 0;	//成绩
	double sum = 0;		//总分
	int high_cnt = 0;	//80分以上计数

	printf("请输入学生人数n：");
	scanf_s("%d", &n);

	if (n <= 0)			//判断人数不能小于等于0
	{
		printf("人数输入错误！\n");
		return 0;
	}

	for (int i = 1; i <= n; i++)	//每轮让 i 加 1
	{
		printf("请输入第%d位同学成绩：", i);
		scanf_s("%lf", &score);		//读取成绩

		sum += score;
		if (score > 80)
		{
			high_cnt++;				//高分人数自增
		}
	}
	printf("总分为：%.2f\n", sum);
	printf("80分以上人数：%d\n", high_cnt);	//输出高分人数
	return 0;
}'''

T2 = r'''#include <stdio.h>
int main()
{
	int row, col;
	for(row = 1; row <= 4; row++)   //外循环控制行
	{
		for(col = 1; col <= 5; col++) //内循环控制列
		{
			//第3行全部不输出
			if(row == 3)      // 改：= 写成 ==，否则恒真且把 row 打回 3 造成死循环
			{
				break;
			}
			//第2行第4个元素不输出，打印空格占位
			if(row==2 && col==4)
			{
				printf("\t");
				continue;     // 改：break 会丢掉该行后面的列，应该 continue
			}
			printf("%d\t", row*col + (col-1));
		}
		printf("\n");
	}
	return 0;
}'''

T3 = r'''#include <stdio.h>
#define MAX 20
int main(void)
{
	int a[MAX], n, i, j, t;

	// 读入个数并夹住范围
	printf("请输入元素个数n（不超过20）：");
	scanf_s("%d", &n);
	if (n <= 0 || n > MAX)
	{
		printf("个数输入错误！\n");
		return 0;
	}

	// 读入数组
	printf("请输入%d个整数：", n);
	for (i = 0; i < n; i++)
	{
		scanf_s("%d", &a[i]);
	}

	// 冒泡排序：外层控制趟数，内层比较相邻两项并交换
	printf("排序前：");
	for (i = 0; i < n; i++) printf("%d ", a[i]);
	printf("\n");
	for (i = 0; i < n - 1; i++)
	{
		for (j = 0; j < n - 1 - i; j++)
		{
			if (a[j] > a[j + 1])
			{
				t = a[j];
				a[j] = a[j + 1];
				a[j + 1] = t;
			}
		}
	}
	printf("排序后：");
	for (i = 0; i < n; i++) printf("%d ", a[i]);
	printf("\n");
	return 0;
}'''

T4 = r'''#include <stdio.h>
#include <math.h>

// 自定义计价函数：不足1千克按1千克，2kg 以内 8 元/kg，超出部分 5 元/kg，会员总价 8.5 折
double calc_price(double kg, int member)
{
	double w = ceil(kg);
	double total;
	if (w <= 2.0)
	{
		total = w * 8.0;
	}
	else
	{
		total = 2.0 * 8.0 + (w - 2.0) * 5.0;
	}
	if (member == 1)
	{
		total = total * 0.85;
	}
	return total;
}

int main(void)
{
	double kg = 0.0;
	int member = 0;

	printf("请输入购买重量(kg)：");
	scanf_s("%lf", &kg);
	printf("请输入会员标记(1会员 0非会员)：");
	scanf_s("%d", &member);

	if (kg <= 0)
	{
		printf("重量输入错误！\n");
		return 0;
	}

	printf("应付金额：%.2f\n", calc_price(kg, member));
	return 0;
}'''

T5 = r'''#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>

#define N 6

struct Book
{
	int id;
	char name[30];
	double price;
	int stock;
	char cat[20];
};

// 打印图书：only_two=1 时只输出书名和价格
void show_books(struct Book b[], int count, int only_two)
{
	int i;
	for (i = 0; i < count; i++)
	{
		if (only_two)
		{
			printf("%s %.2f\n", b[i].name, b[i].price);
		}
		else
		{
			printf("%d %s %.2f %d %s\n", b[i].id, b[i].name, b[i].price, b[i].stock, b[i].cat);
		}
	}
}

int main(void)
{
	struct Book b[N];
	char line[128];
	int i, j, count = N, pos = 0, tid = 0;
	double tp;
	struct Book tmp;

	// 输入 6 本图书信息
	printf("请依次输入%d本图书（编号/书名/价格/库存/分类，各占一行）：\n", N);
	for (i = 0; i < N; i++)
	{
		printf("第%d本 编号：", i + 1);
		fgets(line, sizeof(line), stdin);
		sscanf_s(line, "%d", &b[i].id);
		printf("第%d本 书名：", i + 1);
		fgets(b[i].name, (unsigned)sizeof(b[i].name), stdin);
		b[i].name[strcspn(b[i].name, "\n")] = 0;
		printf("第%d本 价格：", i + 1);
		fgets(line, sizeof(line), stdin);
		sscanf_s(line, "%lf", &b[i].price);
		printf("第%d本 库存：", i + 1);
		fgets(line, sizeof(line), stdin);
		sscanf_s(line, "%d", &b[i].stock);
		printf("第%d本 分类：", i + 1);
		fgets(b[i].cat, (unsigned)sizeof(b[i].cat), stdin);
		b[i].cat[strcspn(b[i].cat, "\n")] = 0;
	}

	// ① 按价格从低到高排序，只输出书名和价格
	for (i = 0; i < count - 1; i++)
	{
		for (j = 0; j < count - 1 - i; j++)
		{
			if (b[j].price > b[j + 1].price)
			{
				tmp = b[j];
				b[j] = b[j + 1];
				b[j + 1] = tmp;
			}
		}
	}
	printf("按价格升序（书名 价格）：\n");
	show_books(b, count, 1);

	// ② 随机删除一本，输出剩下图书的书名和价格
	srand((unsigned)time(NULL));
	pos = rand() % count;
	printf("随机删除第%d本：%s\n", pos + 1, b[pos].name);
	for (i = pos; i < count - 1; i++)
	{
		b[i] = b[i + 1];
	}
	count--;
	printf("删除后剩余图书：\n");
	show_books(b, count, 1);

	// ③ 修改某一本的价格，输出全部信息
	printf("请输入要改价的图书编号：");
	if (fgets(line, sizeof(line), stdin) != NULL && sscanf_s(line, "%d", &tid) == 1)
	{
		for (i = 0; i < count; i++)
		{
			if (b[i].id == tid)
			{
				printf("请输入新价格：");
				if (fgets(line, sizeof(line), stdin) != NULL)
				{
					sscanf_s(line, "%lf", &tp);
					b[i].price = tp;
					printf("已修改 %s 的价格为 %.2f\n", b[i].name, tp);
				}
				break;
			}
		}
		if (i >= count)
		{
			printf("没有找到编号%d的图书\n", tid);
		}
	}
	printf("全部图书信息：\n");
	show_books(b, count, 0);
	return 0;
}'''

CASES = [
    ("t1-fill", "填空：成绩统计", T1, "3\n90\n70\n85\n"),
    ("t2-fix", "改错：矩阵输出", T2, ""),
    ("t3-sort", "算法：冒泡排序", T3, "5\n3 1 4 1 5\n"),
    ("t4-app", "应用：水果计价", T4, "3.2\n1\n"),
    ("t5-struct", "综合：图书结构体", T5,
     "1\n潮汐之间\n35\n20\n湿地\n2\n算法导论\n89\n12\n计算机\n3\nC语言\n28\n30\n编程\n"
     "4\n计算机网络\n45\n8\n网络\n5\n操作系统\n32\n15\n系统\n6\n编译原理\n66\n9\n语言\n2\n28\n"),
]

rows = []
for cid, title, code, stdin_text in CASES:
    st, errs, diag, rstate, out = S.build_c(code, ".c", stdin=stdin_text)
    rows.append({"id": cid, "title": title, "compile": st, "errors": errs[:3], "diag": diag,
                 "run": rstate, "stdin": stdin_text, "stdout": out, "code": code})
    print("=== %s %s ===" % (cid, title))
    print("   编译:", st, "| 运行:", rstate, "| 告警:", diag or "无")
    if errs:
        print("   错误:", errs[0][:120])
    for l in [x for x in out.splitlines() if x.strip()][:6]:
        print("   输出:", l[:100])

io.open(OUT, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
print("\n已写", OUT)
