@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python is not installed. Get it from python.org and tick "Add Python to PATH". & pause & exit /b)
python -c "import pandas, numpy" 2>nul || python -m pip install -r requirements.txt
python live.py
pause
