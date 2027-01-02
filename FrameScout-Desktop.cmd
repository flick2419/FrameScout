@echo off
setlocal
cd /d "%~dp0"
set "APP=apps\desktop\src-tauri\target\debug\framescout.exe"
if not exist ".venv\Scripts\python.exe" goto setup
if not exist "%APP%" goto setup
start "" "%APP%"
exit /b 0
:setup
echo Follow the Windows setup in apps\desktop\README.md to build the desktop preview.
pause
exit /b 1
