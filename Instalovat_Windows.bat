@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title Whisper Stahovac - instalace
cd /d "%~dp0"

rem Nic se neinstaluje do Windows. Aplikace si stahne vlastni Python do slozky python-win
rem a vsechno ostatni do ni prida instalace.py. Odinstalace = smazat slozku aplikace.

if not exist "%~dp0instalace.py" goto :neni_rozbaleno
if not exist "%~dp0whisper_stahovac\paths.py" goto :neni_rozbaleno
if /i "%PROCESSOR_ARCHITECTURE%"=="x86" if not defined PROCESSOR_ARCHITEW6432 goto :neni_64bit

rem Cizi Python v pocitaci nesmi instalaci ovlivnit
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"

echo ===============================================================
echo   Whisper Stahovac - priprava pri prvnim spusteni
echo ===============================================================
echo   Stahne se vsechno, co aplikace potrebuje: 1 GB, s kartou
echo   NVIDIA asi 3,5 GB. Podle internetu to trva 5 az 30 minut.
echo   Okno nezavirej, aplikace se pak otevre sama.
echo ===============================================================
echo.

set "SLOZKA_PY=%~dp0python-win"
set "PY=%SLOZKA_PY%\python.exe"
rem Schvalne kratka relativni cesta: curl a tar si neporadi s hacky v nazvu slozky (C:\Users\Jiri s hacky)
set "DOCASNA=python-win.tmp"

if not exist "%PY%" goto :stahnout_python
"%PY%" -c "import ssl, ctypes, ensurepip" >nul 2>&1
if not errorlevel 1 goto :mam_python
echo Vlastni Python aplikace je poskozeny, stahuji ho znovu...

:stahnout_python
echo Stahuji Python (15 MB)...
if exist "%SLOZKA_PY%" rmdir /s /q "%SLOZKA_PY%"

rem 1) balicek Python Software Foundation z nuget.org
call :pripravit_docasnou || goto :nejde_zapsat
call :stahnout "https://www.nuget.org/api/v2/package/python/3.13.17" "%DOCASNA%\python.zip" dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5
if errorlevel 1 goto :python_zaloha
call :rozbalit "%DOCASNA%\python.zip"
call :presunout "%DOCASNA%\tools"
if exist "%PY%" goto :python_hotovo

:python_zaloha
rem 2) zaloha: python-build-standalone z GitHubu
echo Prvni zdroj neodpovida, zkousim druhy...
call :pripravit_docasnou || goto :nejde_zapsat
call :stahnout "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18+20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz" "%DOCASNA%\python.tar.gz" 8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932
if errorlevel 1 goto :nejde_python
call :rozbalit "%DOCASNA%\python.tar.gz"
call :presunout "%DOCASNA%\python"
if not exist "%PY%" goto :nejde_python

:python_hotovo
if exist "%DOCASNA%" rmdir /s /q "%DOCASNA%"
"%PY%" -c "import ssl, ctypes, ensurepip"
if errorlevel 1 goto :nejde_python

:mam_python
"%PY%" "%~dp0instalace.py" %*
set "VYSLEDEK=%ERRORLEVEL%"
echo.
if "%VYSLEDEK%"=="0" echo Aplikaci spustis dvojklikem na Spustit.bat
if not defined WHISPER_NO_PAUSE pause
exit /b %VYSLEDEK%


:pripravit_docasnou
if exist "%DOCASNA%" rmdir /s /q "%DOCASNA%"
mkdir "%DOCASNA%" 2>nul
if exist "%DOCASNA%" exit /b 0
ping -n 4 127.0.0.1 >nul
mkdir "%DOCASNA%" 2>nul
if exist "%DOCASNA%" exit /b 0
exit /b 1

:presunout
rem Antivirus muze cerstve rozbalene soubory chvili drzet, proto vic pokusu a nakonec kopie
if not exist "%~1\python.exe" exit /b 1
for %%P in (1 2 3 4) do if not exist "%PY%" call :presunout_pokus "%~1"
if not exist "%PY%" xcopy "%~1" "%SLOZKA_PY%" /e /i /q /y >nul
exit /b 0

:presunout_pokus
move "%~1" "%SLOZKA_PY%" >nul 2>&1
if not exist "%PY%" ping -n 3 127.0.0.1 >nul
exit /b 0

:stahnout
rem %1 adresa, %2 soubor, %3 ocekavany otisk SHA-256
set "OTISK=%~3"
where curl.exe >nul 2>&1
if errorlevel 1 goto :stahnout_powershell
curl.exe -L --fail --retry 4 --retry-delay 2 --connect-timeout 20 -# -o "%~2" "%~1"
if errorlevel 1 goto :stahnout_powershell
call :overit "%~2"
if not errorlevel 1 exit /b 0
:stahnout_powershell
set "WS_ADRESA=%~1"
set "WS_SOUBOR=%~2"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing -Uri $env:WS_ADRESA -OutFile $env:WS_SOUBOR"
if errorlevel 1 exit /b 1
call :overit "%~2"
exit /b %ERRORLEVEL%

:overit
certutil -hashfile "%~1" SHA256 2>nul | findstr /i /c:"%OTISK%" >nul
if not errorlevel 1 exit /b 0
set "WS_SOUBOR=%~1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "if ((Get-FileHash -LiteralPath $env:WS_SOUBOR -Algorithm SHA256).Hash -ne $env:OTISK) { exit 1 }"
exit /b %ERRORLEVEL%

:rozbalit
where tar.exe >nul 2>&1
if errorlevel 1 goto :rozbalit_powershell
tar.exe -xf "%~1" -C "%DOCASNA%"
if not errorlevel 1 exit /b 0
:rozbalit_powershell
set "WS_SOUBOR=%~1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath $env:WS_SOUBOR -DestinationPath $env:DOCASNA -Force"
exit /b %ERRORLEVEL%


:neni_rozbaleno
echo.
echo CHYBA: Vedle tohoto souboru chybi zbytek aplikace.
echo.
echo Nejspis jsi ho spustil primo ze ZIPu. Udelej to takhle:
echo   1. Zavri okno se ZIPem.
echo   2. Klikni na ZIP pravym tlacitkem a vyber "Extrahovat vse".
echo   3. Otevri rozbalenou slozku a dvakrat klikni na Spustit.bat.
goto :konec_chyba

:neni_64bit
echo CHYBA: Aplikace potrebuje 64bitove Windows 10 nebo 11.
goto :konec_chyba

:nejde_zapsat
echo CHYBA: Do teto slozky nejde zapisovat. Presun ji treba na Plochu a zkus to znovu.
goto :konec_chyba

:nejde_python
if exist "%DOCASNA%" rmdir /s /q "%DOCASNA%"
echo.
echo CHYBA: Nepodarilo se stahnout nebo spustit Python.
echo Zkontroluj internet a antivirus a spust Spustit.bat znovu.
> "%~dp0instalace.log" echo %DATE% %TIME% Python se nepodarilo stahnout nebo spustit. Windows: %OS% %PROCESSOR_ARCHITECTURE%
goto :konec_chyba

:konec_chyba
echo.
if not defined WHISPER_NO_PAUSE pause
exit /b 1
