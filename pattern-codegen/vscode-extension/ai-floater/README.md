# AI 浮窗（题目→代码）for VS Code

在 VS Code 里一键调用本地「题目→代码」工具的 AI 浮窗：浮窗监听当前 `.c` / `.cpp` / `.html` 文件，按文件开头注释里的题面自动生成参考代码（半透明只读，Alt+Q 显隐）。

## 用法

- 在编辑器里右键 → **AI 浮窗：监听该文件**（仅 .c/.cpp/.html/.css/.js 文件会显示这一项）
- 在资源管理器里右键文件 → **AI 浮窗：监听该文件**
- 快捷键 `Ctrl+Alt+X`，或命令面板搜「AI 浮窗」

浮窗是单实例：重复调用只切换到新文件并唤出，不会开第二个窗。题面写在文件第一处注释里（C 用 `//`，HTML 用 `<!-- -->`），保存即自动生成；后端没开时浮窗会自己拉起，也可点浮窗上的「启动后端」。

## 设置

`aiFloater.toolDir`：工具目录，默认 `G:\Tools\pattern-codegen`（须含 `ai浮窗.pyw` 与 `ai\py312\pythonw.exe`）。工具放在别的位置时改这一项即可；路径不对时扩展会提示并打开设置页。

## 安装

```
code --install-extension ai-floater-0.1.0.vsix
```

然后重新加载窗口（命令面板 → Developer: Reload Window）。卸载：`code --uninstall-extension co-yok.ai-floater`。
