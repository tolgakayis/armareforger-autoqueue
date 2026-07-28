@echo off
cd /d "%~dp0"
title armareforger-autoqueue - CAPTURE (tap F8 on each screen, F10 to finish)
".venv\Scripts\python.exe" armareforger_autoqueue.py capture
echo.
pause
