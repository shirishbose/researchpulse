@echo off
setlocal
set "REPO_DIR=%~dp0"
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR:~0,-1%"

if exist "%REPO_DIR%\.venv\Scripts\pythonw.exe" (
    start "" "%REPO_DIR%\.venv\Scripts\pythonw.exe" "%REPO_DIR%\scripts\launch_widget.py" %*
) else (
    "%REPO_DIR%\.venv\Scripts\python.exe" "%REPO_DIR%\scripts\launch_widget.py" %*
)
