@echo off
chcp 65001 >nul
rem Windows 本机启动后端（先确保已复制 .env.example 为 .env）
set PYTHONUTF8=1
cd /d "%~dp0..\backend"
if not exist "..\.venv\Scripts\python.exe" (
  echo [!] 未找到虚拟环境 .venv，请先执行：python -m venv .venv ^&^& .venv\Scripts\pip install -r backend\requirements.txt
  pause
  exit /b 1
)
"..\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
