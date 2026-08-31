@echo off
chcp 65001 >nul
rem Windows 本机启动前端开发服务器（自动代理 /api 到 127.0.0.1:8000）
cd /d "%~dp0..\frontend"
if not exist "node_modules" (
  echo [i] 首次运行，安装依赖...
  call npm install
)
call npm run dev
pause
