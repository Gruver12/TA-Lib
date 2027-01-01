@echo off
rem Startet den Bot samt Oberflaeche. Beim ersten Mal wird im Ordner .venv eine eigene
rem Python-Umgebung angelegt; am installierten Python wird nichts veraendert.
cd /d "%~dp0"
set "VPY=.venv\Scripts\python.exe"
if not exist "%VPY%" goto setup
"%VPY%" -m pip --version >nul 2>nul
if not errorlevel 1 goto run

:setup
echo Erster Start: Python-Umgebung wird eingerichtet, das dauert etwas ...
rem "py" gibt es auch dann, wenn Python ohne "Add python.exe to PATH" installiert wurde
py -3 -m venv .venv >nul 2>nul
if not exist "%VPY%" python -m venv .venv
if not exist "%VPY%" goto nopython

:run
"%VPY%" -m pip install -q -r requirements.txt
if errorlevel 1 goto failed
"%VPY%" -m ixbot.dashboard %*
goto end

:nopython
echo.
echo Python wurde nicht gefunden. Bitte Python ab 3.10 von python.org installieren
echo und start.bat danach noch einmal oeffnen.
goto end

:failed
echo.
echo Die Pakete konnten nicht installiert werden. Besteht eine Internetverbindung?

:end
pause
