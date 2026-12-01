@echo off
title Oreo brain - close this window to stop it
cd /d "%~dp0"
if not exist venv (echo Run setup_windows.bat first. & pause & exit /b 1)
call venv\Scripts\activate.bat
python brain.py %*
pause
