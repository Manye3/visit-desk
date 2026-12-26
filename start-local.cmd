@echo off
setlocal
cd /d "%~dp0"
set DESK_MODE=offline
set PYTHONUTF8=1
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import fastapi,uvicorn,dotenv,sqlalchemy,pydantic; assert pydantic.VERSION.startswith('2.')"
if errorlevel 1 (
  echo Install the offline dependencies using the README first.
  pause
  exit /b 1
)
echo Visit Desk is available at http://127.0.0.1:8080
"%PY%" -m app
if errorlevel 1 pause
