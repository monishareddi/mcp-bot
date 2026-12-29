@echo off
cd /d "%~dp0"
py -3 -m venv .venv || goto :error
.venv\Scripts\python -m pip install -r requirements.txt || goto :error
.venv\Scripts\python -m assistant demo
pause
exit /b
:error
echo Setup failed. Check that Python 3.11 or newer is installed from python.org.
pause
exit /b 1
