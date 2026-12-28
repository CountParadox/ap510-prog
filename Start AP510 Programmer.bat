@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Setting up for first use...
  py -3 -m venv .venv || goto fail
)
.venv\Scripts\python -c "import serial" 2>nul || .venv\Scripts\python -m pip install -q -r requirements.txt || goto fail
.venv\Scripts\python -m ap510
exit /b
:fail
echo Setup failed. Python 3.9 or newer is needed: https://www.python.org/downloads/
pause
