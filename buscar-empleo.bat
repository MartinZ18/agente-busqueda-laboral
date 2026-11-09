@echo off
rem Double-click launcher for Windows: opens Claude Code ready to run /buscar-empleo.
cd /d "%~dp0"
python buscar_empleo.py %*
if errorlevel 1 pause
