@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "VPY=.venv\Scripts\python.exe"
set "VPYW=.venv\Scripts\pythonw.exe"

if exist "%VPY%" goto check_env

goto setup

:check_env
"%VPY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 goto setup
"%VPY%" -c "import pystray, PIL, pypresence, requests, PySide6; from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager" >nul 2>&1
if errorlevel 1 goto setup
goto launch

:setup
echo Setting up Python environment...
where py >nul 2>&1
if errorlevel 1 goto use_python
set "PY=py -3"
goto check_python

:use_python
where python >nul 2>&1
if errorlevel 1 goto no_python
set "PY=python"

:check_python
%PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 goto no_python

if exist ".venv" rmdir /s /q ".venv"
%PY% -m venv ".venv"
if errorlevel 1 goto install_failed
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto install_failed
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto install_failed
"%VPY%" -c "import pystray, PIL, pypresence, requests, PySide6; from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager"
if errorlevel 1 goto install_failed

echo.
echo Setup completed.

:launch
if not exist "%VPYW%" goto install_failed
start "" "%VPYW%" "%~dp0main.py"
exit /b 0

:no_python
echo Python 3.11 or newer was not found.
echo Install Python from https://www.python.org/downloads/windows/
echo Enable the Python Launcher or Add Python to PATH during setup.
pause
exit /b 1

:install_failed
echo.
echo Setup or dependency validation failed.
echo Check your internet connection, Python version, and requirements.txt.
echo Run run_debug.bat to see the detailed error.
pause
exit /b 1
