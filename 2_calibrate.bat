@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" armareforger_autoqueue.py calibrate
echo.
pause
