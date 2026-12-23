# 给另一台主机的 AGENT：pattern-codegen 合并操作说明

本包是**主机 A**（版本 **2026-12-21.4**）打包的全套工程文件（不含 `ai\model` 模型权重、`ai\py312` / `ai\py312-cuda` Python 运行时，也不含两台机器各自的配置 `ai\runtime_config.json`、`ai浮窗_config.json`）。

本机（主机 B）自己也有进度更新，**两边都从 2026-12-20.6 分叉**。所以**不要直接解压覆盖**本机目录，用包里的 `merge_tool.py` 做三方合并：

```
基线 2026-12-20.6（base\files\）  <-->  主机 A 新进度 2026-12-21.4（ours\files\）  <-->  本机现值（TOOL\）
```

---

## 一、怎么跑（三步）

前提：本机 `TOOL` 目录（例如 `D:\Tools\pattern-codegen`）里有 `server.py` 和 `ai\py312\python.exe`（有 `ai\py312-cuda` 也行）。**合并前先关掉正在跑的浮窗和后端**（黑窗口 / 任务栏里的 pythonw），不然文件可能被占用；改完再启动。

把本 zip 解压到 **TOOL 之外**，例如 `D:\pc-merge\`，下面用 `PKG=D:\pc-merge\pc-merge`、`OUT=D:\pc-merge\out`、`PY=<TOOL>\ai\py312\python.exe` 指代（没装 Python 也可用任何 Python 3.8+）。

### 第 1 步：只出合并计划（不写 TOOL）

```
"%PY%" "%PKG%\merge_tool.py" --their "<TOOL>" --out "<OUT>"
```

看 `"%OUT%\合并报告.md"`，重点看 **「1. 冲突·需要人工合并」** 有几条：

| 分类 | 含义 | 自动吗 |
|---|---|---|
| 冲突·需人工合并 | 两边改了同一处 / 二进制双方都改 / 一方删一方改 | **要你人工处理**，`--apply` 不碰 |
| 双方都改·自动合并 | 两边改的不是同一处，已生成合并结果 | `--apply` 自动采用 |
| 仅主机A更新/新增 | 本机没动过 | `--apply` 自动覆盖（旧文件先备份） |
| 仅主机A删除 | 本机没动过 | `--apply` 自动删除（先备份） |
| 仅本机改动/新增 | 主机A没动过 | 原样保留，不动 |
| 本机已删除 | 主机A没动过 | 保持删除，不动 |
| 无需改动(本机已含双方改动) | 两边都改过，但本机现值已经是合并后的结果（重跑/已手工合好） | 不用动 |
| 一致/无差异 | 含双方都没动过 | 不用管 |

### 第 2 步：应用无冲突项

```
"%PY%" "%PKG%\merge_tool.py" --their "<TOOL>" --out "<OUT>" --apply
```

- 改之前会把被覆盖/被删的旧文件逐个备份到 `"<TOOL>\_merge_backup\<时间戳>\"`（保留原相对路径），并写 `_merge_backup\<时间戳>_合并日志.txt`。
- 如果第 1 步显示 0 冲突，到这一步就结束了，直接去第 4 步校验。
- 命令返回码 2 = 还有冲突没处理（正常现象，见下一步）。

### 第 3 步：处理冲突（只有第 1 步有冲突时才需要）

每个冲突文件在 `"%OUT%\conflicts\files\"` 下有：

- `<相对路径>.conflicted` —— 文本冲突：自动合并草稿，里面有冲突标记
  `<<<<<<< 主机A新进度 2026-12-21.4` / `||||||| 基线 2026-12-20.6` / `=======` / `>>>>>>> 另一台主机(本机)现值`
- `<相对路径>.ours` —— 主机 A 的整份文件
- `<相对路径>.theirs` —— 本机的整份文件
- `<相对路径>.base` —— 基线整份文件（两边都新增的文件没有 .base）

处理办法：逐个读三段（或读 `.conflicted`），把两边意图都保住，**合成一份最终文件**，去掉所有 `<<<<<<<`/`|||||||`/`=======`/`>>>>>>>` 行；写回 `"<TOOL>\<相对路径>"`（写前先把它拷一份到 `_merge_backup\`）。二进制的冲突（如 `.zip`/`.vsix`/`.png`）没有 `.conflicted`，在 `.ours` 和 `.theirs` 里二选一或另作处理。

注意：
- `--apply` 不会覆盖冲突文件；你手工写回的最终文件也不会被再次运行的 `--apply` 碰掉（前提是别再乱删 `conflicts\` 和 `to_apply\`）。
- 合并完、想复查时，重跑第 1 步那条命令即可：与主机 A 相同、或已经是合并后结果的文件会显示「一致」/「无需改动」；你手工合成的文件若和主机 A 版本不同，可能仍显示为「冲突」或「仅本机改动」——属正常，`--apply` 只写「仅主机A更新」和「自动合并」两类，不会覆盖你手工合好的文件。

### 第 4 步：校验

1. 语法编译（全部应无输出、返回 0）：
   ```
   "%PY%" -m py_compile "<TOOL>\server.py" "<TOOL>\retrieval.py" "<TOOL>\assembler.py" "<TOOL>\mockup_layout.py" "<TOOL>\box_render.py" "<TOOL>\ai浮窗.pyw" "<TOOL>\offline_app.py" "<TOOL>\offline_check.py" "<TOOL>\offline_engine.py" "<TOOL>\test_prompt.py"
   ```
2. 规则回归（主机 A 上是 **284 条断言全绿**）：
   ```
   cd /d "<TOOL>" && "%PY%" test_prompt.py
   ```
   其中 6 条会真调 VS2019 的 `cl.exe` 编译，本机没装 VS 的话这几条失败属预期，其它都应全绿。
3. `"<TOOL>\VERSION.txt"` 首行应为 `2026-12-21.4`（如果 VERSION.txt 本身落在冲突里被保留了旧值，手工改成 `2026-12-21.4`，然后在下面"回执"里注明）。
4. 起后端冒烟：`"%PY%" "<TOOL>\server.py"` 后 `curl http://127.0.0.1:9431/api/health` 应返回 `"state":"ready"`（或按本机 `启动.bat`）。
5. 本机的每机配置（`ai浮窗_config.json` 的绑定文件/窗口位置、`ai\runtime_config.json` 的 CPU/CUDA 选择）全程未被改动，不用重设。

### 完成后回执给主机 A

请回报：① 冲突文件清单及你怎么合的；② `test_prompt.py` 的结果（通过条数/失败条数）；③ 合并后 `VERSION.txt` 首行。

---

## 二、基线不对怎么办

本包内置基线 = **2026-12-20.6**（即 `pattern-codegen-portable-20261220.zip` / `pattern-codegen-patch-2026-12-20.6.zip` 的内容）。
第 1 步输出里若提示「本机版本号与基线不一致」，说明本机不是从 12-20.6 起的分叉：把本机对应的旧版文件树（补丁包里的 `pc-patch\files\` 或从旧便携包解出的非模型文件）作为基线重跑：

```
"%PY%" "%PKG%\merge_tool.py" --their "<TOOL>" --base "<旧版文件树目录>" --out "<OUT>"
```

基线选错只会让「冲突」变多（不会误覆盖），报告第 1 节会逐条列出来。

---

## 三、主机 A 本次带来的更新（相对 2026-12-20.6，详见包内 VERSION.txt / ours\files\VERSION.txt）

- `server.py` / `ai浮窗.pyw` / `test_prompt.py` / `retrieval.py` / `VERSION.txt` 有改动：
  2026-12-21.1 题库注入门槛 0.15→0.30 + 骨架分档（REF_STRONG=0.40）；12-21.2 题库块挪到提示词最后 + 编译报错原文回灌补跑提示；12-21.3 浮窗「题库参考: 开/关」开关；12-21.4 新增 `/api/check`、`/api/rewrite` 路由 + 浮窗「检查代码 / 重写选中」按钮（`check_only` 抽公共验收）。
- 开发件（基线 12-20.6 的发布包里本来就没有，主机 A 侧新增/带入的）：`test_prompt.py`、`tests\`、`tools\`、`reports\`、`demo_exam\`、`设计文档.md`、`make_patch.py`、`make_portable_zip.py`、`一键删除.zip`、`vscode-extension\` 源码等。

## 四、包里有什么

```
pc-merge\
  VERSION.txt                 主机 A 的完整版本说明（首行 2026-12-21.4）
  META.json                   版本、基线来源、文件统计
  合并说明.md                 本文件
  merge_tool.py               三方合并工具（纯标准库，无第三方依赖）
  ours\files\...              主机 A 当前全部工程文件（不含模型/运行时/每机配置/日志/缓存/备份）
  base\files\...              基线 2026-12-20.6 文件树（从 pattern-codegen-portable-20261220.zip 取，已剔除模型/运行时/每机配置）
  manifest.json               每个文件的 sha256（ours 与 base）以及主机 A 相对基线的改动清单
  merge_out\                  合并计划输出（运行 merge_tool.py 时生成）
  merge_tool.py 判定规则：字节相同或仅 CRLF/LF 差异 => 一致；只有一边相对基线变了 => 用变了的那边；
  两边都变且不是同一处 => 逐行三方自动合并（文本）；同一处冲突/二进制双方都改/删改冲突 => 冲突稿交人工。
```

## 五、常见问题

- **`--their` 路径写错**：工具会检查里面有没有 `server.py`，没有会直接停（确实要硬跑加 `--force`）。
- **模型/运行时会不会被动**：`ai\model\`、`ai\py312\`、`ai\py312-cuda\`、`ai\tmp\`、`__pycache__\`、`ai浮窗_backup\`、`_patch_backup\`、`_merge_backup\` 全部跳过，不读不写。
- **想回滚 `--apply` 的结果**：把 `"<TOOL>\_merge_backup\<时间戳>\"` 里的文件按原相对路径拷回 `TOOL` 即可；本次新增的文件在 `to_apply\files\` 里有清单可对照删除。
- **`--out` 目录**：不放 TOOL 里也行（默认在包内 `merge_out\`）；重跑会清掉上一次的 `to_apply\` 和 `conflicts\` 后重新生成。
