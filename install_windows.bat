@echo off
setlocal enabledelayedexpansion
set "REPO_DIR=%~dp0"
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR:~0,-1%"

echo ==> Installing GeoPulse in %REPO_DIR%
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python 3.10+ not found on PATH. Install Python from python.org first.
    pause
    exit /b 1
)

if not exist "%REPO_DIR%\.venv" (
    python -m venv "%REPO_DIR%\.venv"
)
"%REPO_DIR%\.venv\Scripts\python.exe" -m pip install --upgrade pip >nul
"%REPO_DIR%\.venv\Scripts\pip.exe" install -r "%REPO_DIR%\requirements.txt"
"%REPO_DIR%\.venv\Scripts\python.exe" -c "import site, pathlib, sys; p = pathlib.Path(site.getsitepackages()[0]) / 'geopulse.pth'; p.write_text(sys.argv[1] + '\n', encoding='utf-8')" "%REPO_DIR%"

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop'); $s = $ws.CreateShortcut((Join-Path $desk 'GeoPulse Research Brief.lnk')); $s.TargetPath = '%REPO_DIR%\run_windows.bat'; $s.WorkingDirectory = '%REPO_DIR%'; $s.WindowStyle = 7; $s.Save()"

if "%~1"=="--autostart" (
    powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $st = [Environment]::GetFolderPath('Startup'); $s = $ws.CreateShortcut((Join-Path $st 'GeoPulse Research Brief.lnk')); $s.TargetPath = '%REPO_DIR%\run_windows.bat'; $s.Arguments = '--minimized'; $s.WorkingDirectory = '%REPO_DIR%'; $s.WindowStyle = 7; $s.Save()"
    echo ==> Enabled Windows login autostart.
)

echo ==> Installed! Double-click "GeoPulse Research Brief" on your Desktop or run run_windows.bat.
pause
