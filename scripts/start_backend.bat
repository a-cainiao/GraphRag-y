@echo off
rem Keep this file ASCII-only with CRLF line endings - cmd.exe misparses UTF-8/LF-only bat files
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0..\backend"
if not exist "..\.venv\Scripts\python.exe" (
  echo [!] .venv not found. Create it first from the repo root:
  echo     python -m venv .venv
  echo     .venv\Scripts\pip install -r backend\requirements.txt
  echo [i] Also copy .env.example to .env at the repo root and fill in LLM settings.
  pause
  exit /b 1
)
"..\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
