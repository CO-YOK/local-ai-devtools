@echo off
cd /d "%~dp0"
if exist "ai\py312\pythonw.exe" (
    start "" "ai\py312\pythonw.exe" "ai浮窗.pyw" %*
    exit /b
)
where pythonw.exe >nul 2>&1
if errorlevel 1 (
    echo 未找到 Python。请安装带 Tk 的 Python 或恢复 ai\py312。
    pause
    exit /b 1
)
start "" pythonw.exe "ai浮窗.pyw" %*
