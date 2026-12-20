@echo off
setlocal
set "REPO_DIR=%~dp0"
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR:~0,-1%"

cd /d "%REPO_DIR%"
set "PYTHONPATH=%REPO_DIR%;%PYTHONPATH%"

if exist "%REPO_DIR%\.venv\Scripts\pythonw.exe" (
    start "" "%REPO_DIR%\.venv\Scripts\pythonw.exe" -m researchpulse.main %*
) else (
    "%REPO_DIR%\.venv\Scripts\python.exe" -m researchpulse.main %*
)
