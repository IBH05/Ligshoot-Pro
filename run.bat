@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONIOENCODING=utf-8"
set "PYTHON=.venv\Scripts\python.exe"

if not exist "%PYTHON%" (
    echo Creando entorno virtual...
    python -m venv .venv
    if errorlevel 1 goto :error
    "%PYTHON%" -m pip install --upgrade pip
    if errorlevel 1 goto :error
    echo Instalando dependencias base...
    "%PYTHON%" -m pip install -r requirements.txt
    if errorlevel 1 goto :error
)

"%PYTHON%" main.py %*
exit /b %errorlevel%

:error
echo.
echo No se pudo preparar el entorno. Revisa que Python 3.10+ este instalado.
pause
exit /b 1
