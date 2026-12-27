@echo off
cd /d "%~dp0"
title Obby Tracker
if exist ".venv\ready" goto run
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY goto nopython
echo Setting up, this only happens once and takes a minute or two...
%PY% -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
echo ok> ".venv\ready"
:run
".venv\Scripts\python.exe" run.py
pause
exit /b
:nopython
echo Python isn't installed. Get it from https://www.python.org/downloads/
echo Tick "Add python.exe to PATH" in the installer, then open this file again.
pause
exit /b
:failed
echo Setup didn't finish. Check your internet and open this file again.
pause
