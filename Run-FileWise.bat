@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo FileWise needs its local Python environment. Follow the setup in README.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m filewise %*
if errorlevel 1 pause
