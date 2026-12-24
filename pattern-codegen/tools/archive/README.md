# tools/archive/ — 一次性取证与实验脚本

这里的脚本都是**某一轮排查的一次性探针**：它们当初为某份测试报告产出证据，跑完就该退休，
不属于日常工具，也不进 `run_tests.py`。留着是因为报告里按名字引用了它们（复现步骤会指到这儿）。

| 目录 | 对应记录 | 内容 |
| --- | --- | --- |
| `2026-12-20_题型与运行验收/` | `testlogs/2026-12-20_题型与运行验收/` | A/B 与三臂对比（`ab_*`）、归因分析（`why_*`）、误报核查（`verify_catches.py`）、样例补录与改浮窗/改报告的历史补丁脚本（`patch_*`）、以及当时的端到端取证（`http_exam_test.py`、`validate_variant_answers.py`、`try_*`） |

## 判断标准

- 脚本头部 docstring 写的是「验证某一个当时的假设」「A/B 第 N 步」→ 归档。
- 能被复用于日常（单题快速回归 `ask_one.py`、报告生成 `build_exam_report.py`、
  重生成演示件 `make_demo_files.py`、补丁实测 `try_patch_update.py`、
  编译器探针 `probe_msvc_gotchas.py`）→ 留在 `tools/` 上一层。

## 注意

归档不等于安全：这些脚本会写 `bank/bank.jsonl`、改 `ai浮窗.pyw`（`patch_bank_samples.py`、
`patch_floater_src.py`、`patch_floater_toolbar.py` 是**改文件的**，不是只读探针），
在现行版本上直接跑会覆盖现在的代码。要参考就抄思路，别执行。
