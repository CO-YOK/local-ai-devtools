# testlogs/ — 按版本存放的测试与验收记录

一版一目录，目录名 = 那一版的版本戳，跑完就往里丢，不在根目录堆散文件。

```
testlogs/
  v1.0/                             当前版本（run_tests.py 全量结果）
    SUMMARY.md                      跑了哪些、各多少条、过/败、环境快照
    test_prompt.txt                 后端规则回归原始输出
    test_assist.txt                 离线辅助逻辑单测原始输出
    floater-*.txt                   ai浮窗.pyw 的 --test* 各项输出
    vscode-*.txt                    两个扩展的 node 测试输出
    env.txt                         Python / torch / transformers / VS / cl / 模型 版本快照
  2026-12-20_题型与运行验收/         旧日期戳体系下的历史归档（v1.0 之前的编号规则见 VERSION.txt）
```

## 约定

1. **目录名跟着 VERSION.txt 首行走**。v1.0 起用 `v<X.Y>`；v1.0 之前的历史目录保留原来的
   日期名（`2026-12-20_…`），不追溯改名，映射表在 VERSION.txt 开头。
2. 每轮测试都放**原始输出**，不许只留结论。结论写在 `SUMMARY.md`，原始 stdout/stderr 单独存文件，
   这样日后判「当时到底过没过」不用重跑。
3. `SUMMARY.md` 必须写清：版本戳、跑的命令行、机器（哪台/是否带 VS2019）、后端用的 CPU 还是 CUDA、
   通过数/失败数。**没跑的都标 BLOCKED 或 NOT RUN，不得记成通过。**
4. 生成方式是 `python run_tests.py --out testlogs/<版本戳>`；手工验收（截图、断网对照之类）
   也存进同一目录，文件名带用例编号。
5. 本目录里的 `.log` / `.txt` 是刻意入库的测试证据，与运行期日志（`ai浮窗_log.txt`、`ai/*.log`，
   那些不入库）是两回事——`.gitignore` 为此专门开了 `!testlogs/**.log` 例外。

## 不放什么

运行期产物（浮窗配置、回写备份、临时截图）、模型权重、以及一次性的调试探针脚本
（那些进 `tools/archive/<版本>/`）。
