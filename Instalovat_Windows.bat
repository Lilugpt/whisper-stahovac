@echo off
setlocal
chcp 65001 >nul
title Whisper Stahovac ^& Prepisovac - Instalace pro Windows
cd /d "%~dp0"
if errorlevel 1 exit /b 1

set "INSTALL_WHISPER=1"
for %%A in (%*) do (
    if /i "%%~A"=="--bez-whisper" set "INSTALL_WHISPER=0"
    if /i "%%~A"=="--no-whisper" set "INSTALL_WHISPER=0"
)

echo ===============================================================
echo   Whisper Stahovac ^& Prepisovac - Instalace pro Windows
echo ===============================================================
echo.

set "PY_CMD="
for %%V in (3.12 3.11 3.13 3.10) do call :check_py_launcher %%V
if not defined PY_CMD (
    python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo CHYBA: Nebyl nalezen Python 3.10 nebo novejsi.
    echo.
    echo Nainstaluj Python jednim prikazem v PowerShellu:
    echo   winget install Python.Python.3.12
    echo nebo z https://www.python.org/downloads/ ^(zaskrtni "Add Python to PATH"^).
    echo.
    if not defined WHISPER_NO_PAUSE pause
    exit /b 1
)

echo Pouzivam Python: %PY_CMD%
%PY_CMD% --version

set "VENV_DIR=%~dp0.venv-win"
if exist "%VENV_DIR%" (
    if not exist "%VENV_DIR%\Scripts\python.exe" (
        echo Stavajici .venv-win je neuplne - vytvarim nove...
        rmdir /s /q "%VENV_DIR%"
    ) else (
        "%VENV_DIR%\Scripts\python.exe" -c "import sys" >nul 2>&1
        if errorlevel 1 (
            echo Stavajici .venv-win je po presunu neplatne - vytvarim nove...
            rmdir /s /q "%VENV_DIR%"
        )
    )
)

if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo Vytvarim prenosne prostredi .venv-win...
    %PY_CMD% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo CHYBA: Nepodarilo se vytvorit .venv-win.
        if not defined WHISPER_NO_PAUSE pause
        exit /b 1
    )
)

set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
echo Aktualizuji pip...
"%VENV_PY%" -m pip install --upgrade pip wheel setuptools

echo Instaluji zakladni knihovny (PyQt6, yt-dlp, imageio-ffmpeg, curl_cffi, tqdm)...
"%VENV_PY%" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
    echo CHYBA: Instalace zakladnich knihoven selhala.
    if not defined WHISPER_NO_PAUSE pause
    exit /b 1
)

if "%INSTALL_WHISPER%"=="1" (
    echo.
    nvidia-smi >nul 2>&1
    if not errorlevel 1 (
        echo Detekovana NVIDIA GPU - instaluji PyTorch s CUDA podporou...
        "%VENV_PY%" -m pip install torch --index-url https://download.pytorch.org/whl/cu124
        if errorlevel 1 "%VENV_PY%" -m pip install torch
    ) else (
        echo NVIDIA GPU nebyla detekovana - instaluji PyTorch ^(CPU^)...
        "%VENV_PY%" -m pip install torch --index-url https://download.pytorch.org/whl/cpu
        if errorlevel 1 "%VENV_PY%" -m pip install torch
    )
    echo Instaluji openai-whisper...
    "%VENV_PY%" -m pip install -r "%~dp0requirements-whisper.txt"
) else (
    echo Preskakuji instalaci Whisper/PyTorch ^(--bez-whisper^).
)

echo.
echo Overuji instalaci:
"%VENV_PY%" "%~dp0whisper_app.py" --check
echo.
echo Hotovo! Aplikaci ted spustis dvojklikem na Spustit.bat
echo.
if not defined WHISPER_NO_PAUSE pause
exit /b 0

:check_py_launcher
if defined PY_CMD goto :eof
py -%1 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "PY_CMD=py -%1"
goto :eof
