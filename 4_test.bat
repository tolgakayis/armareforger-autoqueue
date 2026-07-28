@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" armareforger_autoqueue.py test
echo.
pause
