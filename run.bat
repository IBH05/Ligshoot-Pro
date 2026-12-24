@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo Preparando QuickSnap por primera vez...
    python -m venv .venv || goto :error
    "%PYTHON%" -m pip install --upgrade pip || goto :error
    "%PYTHON%" -m pip install -r requirements.txt || goto :error
)

start "" ".venv\Scripts\pythonw.exe" main.py %*
exit /b 0

:error
echo.
echo No se pudo preparar el entorno. Revisa que Python 3.10+ este instalado.
pause
exit /b 1
