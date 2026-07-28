@echo off
cd /d "%~dp0"
title armareforger-autoqueue - SETUP (run this once)

set PY=python
where py >nul 2>nul
if %errorlevel%==0 set PY=py

echo Creating the virtual environment in .venv ...
%PY% -m venv .venv
if errorlevel 1 goto fail

echo Installing dependencies ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail

echo.
echo ================================================================
echo   Done. Next: run 1_capture.bat to grab your screens.
echo ================================================================
echo.
pause
exit /b 0

:fail
echo.
echo ================================================================
echo   SETUP FAILED.
echo   Install Python 3.9+ from python.org and tick "Add to PATH",
echo   then run this again.
echo ================================================================
echo.
pause
exit /b 1
