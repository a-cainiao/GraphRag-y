@echo off
rem Keep this file ASCII-only with CRLF line endings - cmd.exe misparses UTF-8/LF-only bat files
cd /d "%~dp0..\frontend"
if not exist "node_modules" (
  echo [i] First run: installing dependencies...
  call npm install
)
call npm run dev
pause
