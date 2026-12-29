@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto failed
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
".venv\Scripts\python.exe" app.py || goto failed
exit /b 0
:failed
echo Check your Python installation and run the setup commands in README.md.
pause
exit /b 1
