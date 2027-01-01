@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo First run: setting up, this needs internet...
    python -m venv .venv || goto failed
)
.venv\Scripts\python -c "import flask, pymongo" 2>nul || .venv\Scripts\python -m pip install -r requirements.txt || goto failed
start "" /b cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:5000"
.venv\Scripts\python app.py
pause
exit /b
:failed
echo Setup failed. Check that Python and the internet connection are working.
pause
