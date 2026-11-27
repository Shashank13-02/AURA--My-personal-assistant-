@echo off
cd /d "%~dp0"
if not exist ".venv-aura\Scripts\python.exe" (
    echo AURA needs its Python environment. Follow the setup steps in README.md.
    pause
    exit /b 1
)
".venv-aura\Scripts\python.exe" -m aura --ui
if errorlevel 1 pause
