@echo off
chcp 65001 >nul
title 睡眠监测调研 - 网页服务

cd /d "%~dp0"

echo.
echo ╔══════════════════════════════════════════╗
echo ║  成人睡眠监测 · 多Agent调研体系          ║
echo ║  网页服务启动中 ...                      ║
echo ╚══════════════════════════════════════════╝
echo.

:: 检查 .venv
if not exist ".venv\Scripts\python.exe" (
    echo [错误] 找不到 .venv，请先在项目根目录创建虚拟环境
    pause
    exit /b 1
)

:: 杀掉旧进程（避免端口冲突）
echo [1/2] 清理旧进程 ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING" 2^>nul') do (
    echo   关闭 PID %%a
    taskkill /f /pid %%a >nul 2>&1
)

:: 启动
echo [2/2] 启动网页服务 ...
start "" http://127.0.0.1:8000
.venv\Scripts\python.exe tools\web_ui.py --port 8000

echo.
echo 服务已停止。
pause