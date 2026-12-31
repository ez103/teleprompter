@echo off
rem Starts the teleprompter, setting it up on the first run.
cd /d "%~dp0"
if not exist .venv\ready (
    echo Setting up, this takes a few minutes the first time...
    py -3 -m venv .venv || goto failed
    .venv\Scripts\python -m pip install -q -r requirements.txt || goto failed
    echo ok> .venv\ready
)
start "" .venv\Scripts\pythonw main.py
exit /b

:failed
echo Setup failed. Python 3.10 or newer is required: https://www.python.org/downloads/
pause
