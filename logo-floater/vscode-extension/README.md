# Logo 浮窗（logo-floater）

离线 SVG logo 生成器（[@lacspace/logo](https://www.npmjs.com/package/@lacspace/logo) v1.3.0）打包成 VS Code 扩展 + 半透明置顶浮窗。参照 `G:\Tools\pattern-codegen` 的「ai-floater 薄启动器 + Python 浮窗」架构：tkinter 换成 pywebview（Edge WebView2），因为 logo 工作台是交互式 HTML。

## 用法

0. Ctrl+Alt+Shift+L 打开分层设计。SVG 可独立导出，PSD、PNG、SVG 均由内置引擎离线生成，打开 PSD 后按 F7 查看图层。
1. 安装 `logo-floater-0.3.0.vsix`（VS Code 扩展面板 → 从 VSIX 安装）。
2. `Ctrl+Alt+L` 或右键菜单「Logo 浮窗：打开」拉起浮窗（扩展只负责启动，浮窗独立于 VS Code 存在）。
3. 浮窗内：
   - `Alt+L` 全局显隐（任何时候都生效，不只 VS Code 里）
   - 拖标题栏移动窗口，✕ 关闭，— 最小化；位置/大小记忆在 `logo浮窗_config.json`
   - 品牌名 + 关键词 → 6 个方案；点卡片看大图、配色、导出 SVG / 复制代码
   - 下拉框全部中文显示（引擎/形状/图标 104 项/配色 42 项/风格 16 项），内部传英文 id

## 目录结构

```
G:\Tools\logo-floater\
├─ logo浮窗.pyw          pywebview 浮窗主程序（无边框+透明+置顶，Alt+L 热键）
├─ logo-studio.html      单文件 UI（内联 @lacspace/logo 82KB 库 + 中文映射）
├─ logo浮窗_config.json  位置/大小/透明度（自动生成）
├─ logo浮窗_log.txt      错误日志（自动生成）
├─ venv\                 Python 3.12 venv（pywebview 6.2.1 + pythonnet）
└─ vscode-extension\     VS Code 扩展源码 + build_vsix.py + 产物 .vsix
```

## 重新打包扩展

```
npm ci --ignore-scripts --prefix vscode-extension
python vscode-extension\build_vsix.py
```
