@echo off
REM compilar.bat - Compila telemetria.c como DLL de 64 bits para Python.
REM Requiere gcc (MinGW-w64). Uso: c\compilar.bat (desde la raiz) o compilar.bat (desde c\)
cd /d "%~dp0"
gcc -shared -O2 -o telemetria.dll telemetria.c
if errorlevel 1 (
    echo Error al compilar. Revisa que gcc este instalado: gcc --version
    exit /b 1
)
echo Listo: telemetria.dll creada en %cd%
