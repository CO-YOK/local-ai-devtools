# Local AI Devtools

面向 Windows 的本地编程练习工具。AI 浮窗负责生成、预览和检查代码，盒模型编辑器用于安排网页布局，Logo 浮窗用于制作品牌图形。

## 第一次使用

仓库只提供源代码、配置示例和必要的静态资源。**模型、Python 环境和个人设置保存在本机**。首次准备依赖需要安装包，准备好后可以离线使用。

1. 打开 [pattern-codegen](pattern-codegen/)，按 [项目说明](pattern-codegen/README.txt) 准备 Windows Python 3.12。默认启动脚本使用 `ai\py312\python.exe`。请使用包含 tkinter 的安装，普通 venv 的解释器路径不同。
2. 将 Qwen2.5-Coder-0.5B-Instruct 的 7 个文件放在 [ai/model](pattern-codegen/ai/model/)。保留 README.md，模型和分词文件直接放在同一层。
3. 首次启动后端会按 [配置模板](pattern-codegen/ai/runtime_config.example.json) 创建 `ai/runtime_config.json`。默认 CPU。已有本机配置不会覆盖。若从旧提交升级，拉取前请先备份自己修改过的旧配置。
4. 进入项目目录，启动后端和浮窗。双击浮窗标题中的文件名，绑定练习副本。网页先预览，再手动回写。

~~~powershell
Set-Location pattern-codegen
.\ai\py312\python.exe -m pip install -r requirements-cpu.txt
.\启动.bat
~~~

后端运行时另开窗口启动 `启动浮窗.bat`。GPU 安装请查看 [迁移部署文档](pattern-codegen/docs/迁移部署文档.md)。

## 仓库地图

| 位置 | 作用 |
|---|---|
| [pattern-codegen](pattern-codegen/) | 后端、浮窗、网页模板和 C 语言练习 |
| [vscode-extension](pattern-codegen/vscode-extension/) | AI 浮窗和盒模型编辑器源码 |
| [logo-floater](logo-floater/) | 独立 Logo 浮窗、VS Code 分层设计与 Photoshop 导出 |
| [assets](pattern-codegen/assets/) | 本地 Vue 运行库和许可 |
| [bank](pattern-codegen/bank/) 与 [kb](pattern-codegen/kb/) | 题库与知识库 |
| [tests](pattern-codegen/tests/) 与 [testlogs](pattern-codegen/testlogs/) | 测试数据及版本记录 |
| [docs](pattern-codegen/docs/) 与 [tools](pattern-codegen/tools/) | 手册与开发辅助脚本 |

本机现行版并入的**轮播圆点、网页换素材/参数、问答历史、可选联网增强**见 [联网增强与网页定制](pattern-codegen/docs/联网增强与网页定制.md)。联网增强默认关闭，代码生成仍走本地离线模型；截图、问答历史、API Key 加密文件均只保存在本机并被 Git 忽略，禁止提交。

## 构建与测试

在 pattern-codegen 目录执行。构建 VSIX 只需 Python。安装后请把 VS Code 的 aiFloater.toolDir、boxEditor.toolDir 指向实际的 pattern-codegen 目录。Logo 独立安装，见 [Logo 说明](logo-floater/README.md)。

~~~powershell
python vscode-extension/ai-floater/build_vsix.py
python vscode-extension/box-editor/build_vsix.py
python run_tests.py --out testlogs/local
~~~

完整回归需要 Node.js、Edge 和 Visual Studio C++ 编译工具。若 Edge 的 dump-dom 不返回结果，可安装 playwright-core 后重新测试。查看 [最近一次专项回归](pattern-codegen/testlogs/v1.0/mn3-accept/SUMMARY.md)。

| 打包命令 | 内容 |
|---|---|
| `python make_patch.py` | 更新现有安装，保留本机设置 |
| `python make_test_zip.py` | Git 跟踪清单对应的工作区文件及重建的扩展，需在 Git 仓库运行 |
| `python make_portable_zip.py` | 程序和运行资源，接收方需自行准备模型、Python |
| `python make_portable_zip.py --include-local-runtime` | 仅供本机迁移，含权重和 CPU 环境，请勿上传 |

产物写入 pattern-codegen/dist/，VSIX 同时保存在各扩展目录。它们都不会默认提交。

## 日常提交

在仓库根目录执行。只添加准备提交的文件，先检查变更，再提交。

~~~powershell
git status --short
git add README.md
git diff --cached --stat
python check_staged.py
git commit -m "docs: 更新使用说明"
git push origin main
~~~

`check_staged.py` 只检查暂存区，需主动运行。它会拦下模型、运行环境、个人配置、构建包和超过 10 MiB 的新增或修改文件。不要使用 git add -f 强行加入模型。GitHub 不会备份被忽略的内容，请自行备份个人配置。

静态检查不能替代浏览器操作和人工审核。题目中未给出的企业名、配图、联系方式请先核对。示例表单只在本地展示。
