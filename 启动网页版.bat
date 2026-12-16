@echo off
chcp 65001 >nul
cd /d "%~dp0"
:: 先停掉可能已经在跑的旧实例，避免端口被两个服务同时占用
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_server.ps1"
set "PY=C:\Users\Xichc\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=python"
echo 正在启动 KARDS 卡组图片生成器...
echo 浏览器打开 http://127.0.0.1:8765
"%PY%" app.py
pause
