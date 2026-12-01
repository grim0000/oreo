@echo off
rem Oreo offline brain - one-time setup on Windows. Run it from this folder (double-click).
cd /d "%~dp0"
where python >nul 2>nul || (echo Python is not installed. Get Python 3.11 from python.org and tick "Add python.exe to PATH". & pause & exit /b 1)
where ollama >nul 2>nul || (echo Ollama is not installed. Get it from ollama.com, then run this again. & pause & exit /b 1)
if not exist venv python -m venv venv
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || (echo pip install failed & pause & exit /b 1)
where nvidia-smi >nul 2>nul && pip install -r requirements-gpu.txt
python download_models.py || (pause & exit /b 1)
ollama pull qwen3:8b
echo.
echo Setup done. Start the brain with start_brain_windows.bat
pause
