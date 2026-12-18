@echo off
rem One-time setup: create the Python environment and install packages.
cd /d "%~dp0.."
py -3.12 -m venv .venv || python -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Setup complete. Start the app with scripts\start.cmd
