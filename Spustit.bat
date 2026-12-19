@echo off
setlocal
chcp 65001 >nul
title Whisper Stahovac ^& Prepisovac
cd /d "%~dp0"
if errorlevel 1 exit /b 1

set "PY_CLI="
set "PY_GUI="

rem 1) Prednost ma pripadny lokalni prenosny embedded Python (python-win)
if exist "%~dp0python-win\python.exe" (
    "%~dp0python-win\python.exe" -c "import PyQt6, yt_dlp" >nul 2>&1
    if not errorlevel 1 (
        set "PY_CLI=%~dp0python-win\python.exe"
        if exist "%~dp0python-win\pythonw.exe" (
            set "PY_GUI=%~dp0python-win\pythonw.exe"
        ) else (
            set "PY_GUI=%~dp0python-win\python.exe"
        )
    )
)

rem 2) Jinak pouzij .venv-win (oddelene od Linux .venv-linux)
if not defined PY_CLI (
    if exist "%~dp0.venv-win\Scripts\python.exe" (
        "%~dp0.venv-win\Scripts\python.exe" -c "import PyQt6, yt_dlp" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CLI=%~dp0.venv-win\Scripts\python.exe"
            if exist "%~dp0.venv-win\Scripts\pythonw.exe" (
                set "PY_GUI=%~dp0.venv-win\Scripts\pythonw.exe"
            ) else (
                set "PY_GUI=%~dp0.venv-win\Scripts\python.exe"
            )
        )
    )
)

rem 3) Prvni spusteni na novem PC nebo po presunu slozky -> automaticka instalace
if not defined PY_CLI (
    echo Pripravuji Windows prostredi ^(.venv-win^)...
    set "WHISPER_NO_PAUSE=1"
    call "%~dp0Instalovat_Windows.bat"
    if errorlevel 1 (
        echo.
        echo Instalace se nezdarila.
        pause
        exit /b 1
    )
    set "PY_CLI=%~dp0.venv-win\Scripts\python.exe"
    if exist "%~dp0.venv-win\Scripts\pythonw.exe" (
        set "PY_GUI=%~dp0.venv-win\Scripts\pythonw.exe"
    ) else (
        set "PY_GUI=%~dp0.venv-win\Scripts\python.exe"
    )
)

rem CLI parametry (--check, --download, --transcribe, -h) spust v konzoli
set "FIRST_ARG=%~1"
if defined FIRST_ARG (
    "%PY_CLI%" "%~dp0whisper_app.py" %*
    exit /b %ERRORLEVEL%
)

rem GUI spust ciste bez cerneho okna prikazoveho radku
start "" "%PY_GUI%" "%~dp0whisper_app.py"
exit /b 0
