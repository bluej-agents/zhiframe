@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please install first: py -3.12 scripts\install_local.py
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\run_dev.py %*
if errorlevel 1 pause
