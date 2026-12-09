@echo off
setlocal
title Audio Filter Tools
rem Double-click to run. Works from a local folder or straight from a Samba
rem share (\\server\share\...). The first run on a PC installs the Python
rem packages into %LOCALAPPDATA%\AudioFilterTools\venv automatically.

rem pushd maps a temporary drive letter when the folder is a UNC path
rem ("cd /d" cannot use UNC paths as the current directory).
pushd "%~dp0" || (
    echo Cannot open the project folder: "%~dp0"
    pause
    exit /b 1
)

if not exist "main.py" (
    echo main.py was not found in this folder.
    echo Please keep this bat file in the Audio Filter Tools project root.
    goto :fail
)

if not defined AFT_HOME set "AFT_HOME=%LOCALAPPDATA%\AudioFilterTools"
set "VENV_PY=%AFT_HOME%\venv\Scripts\python.exe"
rem Do not write .pyc files onto the shared folder; use UTF-8 for file names in logs.
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"

"%VENV_PY%" -c "import PyQt5.QtWidgets, mutagen" >nul 2>nul
if errorlevel 1 (
    echo Python environment for this PC is not ready. Running setup...
    echo.
    set "AFT_NO_PAUSE=1"
    call "EnvSetup\setup_env.bat"
    if errorlevel 1 goto :fail
)

"%VENV_PY%" "main.py"
if errorlevel 1 (
    echo.
    echo Audio Filter Tools exited with an error.
    echo Check logs\debug.log for details.
    goto :fail
)

popd
endlocal
exit /b 0

:fail
echo.
pause
popd
endlocal
exit /b 1
