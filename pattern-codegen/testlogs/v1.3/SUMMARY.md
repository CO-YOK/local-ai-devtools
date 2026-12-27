# 测试汇总 v1.3

跑法：`"<TOOL>\ai\py312\python.exe" run_tests.py`（解释器：G:\GITHUB\local-ai-devtools\pattern-codegen\ai\py312\python.exe）

| 套件 | 说明 | 结果 | 退出码 | 耗时 | 脚本自报的末行 |
| --- | --- | --- | --- | --- | --- |
| `core` | 配置、文件、注册表和替代模型 | 通过 | 0 | 0.5s | OK |
| `prompt` | 后端规则回归（提示词/验收/题型，含真调 cl 的几条） | 通过 | 0 | 11.4s | === 全部通过 === |
| `exam_site` | 企业站题面与素材回归 | 通过 | 0 | 0.1s | OK |
| `c_fixed` | C 固定输出与直角三角形（无 MSVC 时跳过真编译用例） | 通过 | 0 | 4.3s | [ai] 找到 VS 编译器, C 代码会真编译验收: Community |
| `assist` | 浮窗离线辅助逻辑单测（assist.py / retrieval.py） | 通过 | 0 | 0.2s | OK |
| `dot_position` | 轮播圆点位置识别与调整回归 | 通过 | 0 | 0.1s | === 全部通过 === |
| `site_customize` | 网页换 LOGO/轮播图/改参数回归 | 通过 | 0 | 0.2s | === 全部通过 === |
| `qa_memory` | 问答历史、截图副本与用量统计回归 | 通过 | 0 | 0.1s | === 全部通过 === |
| `online_enhance` | 联网增强（假接口）流式/视觉/错误处理回归 | 通过 | 0 | 0.7s | === 全部通过 === |
| `floater_startup` | 浮窗启动、文件绑定及题库参考开关 | 通过 | 0 | 2.8s | offline PASS |
| `floater--testtopic` | ai浮窗.pyw --testtopic | 通过 | 0 | 0.3s | --- 题面识别 PASS --- |
| `floater--testwrite` | ai浮窗.pyw --testwrite | 通过 | 0 | 0.3s | --- 回写 PASS --- |
| `floater--testrefs` | ai浮窗.pyw --testrefs | 通过 | 0 | 0.3s | --- 引用面板格式 PASS --- |
| `floater--testdev` | ai浮窗.pyw --testdev | 通过 | 0 | 0.3s | --- 设备切换 PASS --- |
| `floater--testscaffold` | ai浮窗.pyw --testscaffold | 通过 | 0 | 0.3s | --- 建骨架 PASS --- |
| `ext-ai-floater` | VS Code ai-floater 扩展测试 | 通过 | 0 | 0.1s | ALL 8 PASS |
| `ext-box-host` | VS Code box-editor host.test.js | 通过 | 0 | 0.6s | 合计 37 项，失败 0 项 |
| `ext-box-bridge` | VS Code box-editor bridge.test.js | 通过 | 0 | 3.8s | 合计 14 项，失败 0 项 |
| `ext-box-extension` | VS Code box-editor extension.test.js | 通过 | 0 | 0.4s | 合计 17 项，失败 0 项 |

**通过 19 / 失败 0 / 跳过 0**

环境快照见 `env.txt`，各套件原始输出见同名 `.txt`。

本轮没有失败套件。
