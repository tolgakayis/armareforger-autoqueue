@echo off
cd /d "%~dp0"
title armareforger-autoqueue - WATCHING
".venv\Scripts\python.exe" armareforger_autoqueue.py watch
echo.
pause
