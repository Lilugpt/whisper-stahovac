@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title Whisper Stahovac
cd /d "%~dp0"

if not exist "%~dp0Instalovat_Windows.bat" goto :neni_rozbaleno
if not exist "%~dp0instalace.py" goto :neni_rozbaleno
if not exist "%~dp0whisper_app.py" goto :neni_rozbaleno

set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PY=%~dp0python-win\python.exe"
set "PYW=%~dp0python-win\pythonw.exe"

call :kontrola
if "%STAV%"=="0" goto :spustit

rem Prvni spusteni, nebo minule neco chybelo: doinstaluje se to samo
set "WHISPER_NO_PAUSE=1"
call "%~dp0Instalovat_Windows.bat"
call :kontrola
if "%STAV%"=="0" goto :spustit
if "%STAV%"=="3" goto :bez_prepisu

echo.
echo Aplikaci se nepodarilo pripravit. Duvod je napsany vyse.
echo Kdyz si nevis rady, posli autorovi soubor instalace.log z teto slozky.
echo.
pause
exit /b 1

:bez_prepisu
echo.
echo Stahovani videi bude fungovat, prepis reci zatim ne.
echo Stiskni klavesu a aplikace se otevre.
pause

:spustit
set "PRVNI=%~1"
if defined PRVNI goto :prikazova_radka
if not exist "%PYW%" set "PYW=%PY%"
start "" "%PYW%" "%~dp0whisper_app.py"
exit /b 0

:prikazova_radka
"%PY%" "%~dp0whisper_app.py" %*
exit /b %ERRORLEVEL%

:kontrola
set "STAV=1"
if not exist "%PY%" exit /b 0
"%PY%" "%~dp0instalace.py" --zkontroluj >nul 2>&1
set "STAV=%ERRORLEVEL%"
if not "%STAV%"=="0" if not "%STAV%"=="3" set "STAV=1"
exit /b 0

:neni_rozbaleno
echo.
echo CHYBA: Vedle tohoto souboru chybi zbytek aplikace.
echo.
echo Nejspis jsi ho spustil primo ze ZIPu. Udelej to takhle:
echo   1. Zavri okno se ZIPem.
echo   2. Klikni na ZIP pravym tlacitkem a vyber "Extrahovat vse".
echo   3. Otevri rozbalenou slozku a dvakrat klikni na Spustit.bat.
echo.
pause
exit /b 1
