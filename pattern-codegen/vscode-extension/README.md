# VS Code 扩展

本目录放 pattern-codegen 配套的 VS Code 扩展，**一个扩展一个子目录**，源码与打好的 `.vsix` 都在各自子目录里。

| 子目录 | 扩展 | 命令 ID | 干什么 |
| --- | --- | --- | --- |
| `box-editor/` | `co-yok.box-editor` 0.2.0 | `boxEditor.open` 等 4 个 | 盒模型编辑器：在面板里摆盒模型、存 `boxes.json`、下 AI 指令、导出 HTML / Vue 网页 |
| `ai-floater/` | `co-yok.ai-floater` 0.6.1 | 右键菜单 + `Ctrl+Alt+X`；改错 `Ctrl+Alt+C` / 改正 `Ctrl+Alt+R` | AI 浮窗：监听当前 `.c` / `.cpp` / `.html` 文件，按开头注释里的题面生成参考代码；C 文件还能做语法改错与整段改正 |

子目录里的 `package.json` 版本号、`.vsix` 文件名、上表三处必须一致——`.vsix` 名由
`build_vsix.py` 按 `package.json` 的 `name`+`version` 生成，别手工改成另一个号。

## 打包与安装

两个扩展都用各自子目录里的 `build_vsix.py` 手工打 OPC zip，**不依赖 npm、不用联网**：

```
cd G:\Tools\pattern-codegen-merged\vscode-extension\box-editor
python build_vsix.py
code --install-extension box-editor-0.2.0.vsix --force
```

```
cd G:\Tools\pattern-codegen-merged\vscode-extension\ai-floater
python build_vsix.py
code --install-extension ai-floater-0.6.1.vsix --force
```

装完在 VS Code 里执行一次命令面板 →【Developer: Reload Window】才生效。卸载：`code --uninstall-extension co-yok.box-editor`（或 `co-yok.ai-floater`）。

改完源码必须重打 + 重装——VS Code 加载的是 `C:\Users\lenovo\.vscode\extensions\<扩展名-版本>\` 里那份拷贝，不是这里的源码。

## 共同约定

- 两个扩展都指向同一个工具目录 `G:\Tools\pattern-codegen`（AI 后端、渲染器、题库都在那里），路径写在各自 `package.json` 的默认配置里，可在设置里改。
- AI 后端（默认 `http://127.0.0.1:9431`）没开时扩展会自己拉起，**只拉起、不杀不重启**已在跑的进程。
- 各子目录里都带测试，用 `node test/...` 直接跑，不需要 VS Code 在运行。具体见各子目录的 `README.md`。
