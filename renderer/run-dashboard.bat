@echo off
REM Windows launcher: installs pinned dependencies, then starts the renderer.
cd /d "%~dp0"
if not exist config.json (
  echo config.json not found. Copy config.example.json to config.json and edit it first.
  pause
  exit /b 1
)
python -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Installing dependencies failed. This needs Python 3.11 or newer on your PATH.
  pause
  exit /b 1
)
python dashboard.py
pause
