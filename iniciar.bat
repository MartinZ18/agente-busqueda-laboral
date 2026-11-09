@echo off
rem Double-click launcher for Windows: creates the environment the first time, then opens the app.
cd /d "%~dp0"
if not exist .venv (
    echo Instalando por primera vez, puede tardar unos minutos...
    python -m venv .venv || (echo Necesitas Python 3.10 o superior: https://www.python.org/downloads/ & pause & exit /b 1)
    .venv\Scripts\python -m pip install -q -r requirements.txt
)
.venv\Scripts\python -m streamlit run app.py
