# Logo 浮窗

在当前目录执行以下命令。需要 Windows、Python 3.12 和 WebView2。

~~~powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci --ignore-scripts --prefix vscode-extension
py -3.12 vscode-extension\build_vsix.py
node vscode-extension\test_studio.js
~~~

在 VS Code 中从 VSIX 安装生成的扩展，将 logoFloater.toolDir 设为本目录的绝对路径。
Ctrl+Alt+L 启动浮窗，Alt+L 显隐。Ctrl+Alt+Shift+L 可直接使用扩展中的分层设计器，不依赖 Python。0.3.0 起由插件内置 ag-psd 直接生成 PSD、PNG、SVG，无需启动 Photoshop，图形为独立像素层，文字可编辑。

logo-studio.html 内联 @lacspace/logo 1.3.0，见 [Lacspace Free Licence](LICENSE.lacspace.txt)。发布该 HTML 时请随附许可文件。
