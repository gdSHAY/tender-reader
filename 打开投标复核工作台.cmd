@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run install.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -B run.py --workbench --port 8767
if errorlevel 1 pause
