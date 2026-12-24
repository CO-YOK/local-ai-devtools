@echo off
rem 启动题目-代码工具的本地 AI 后端（只起后端，不开网页；网页工作台已废案）
cd /d "%~dp0"
"ai\py312\python.exe" 启动后端.py
pause
