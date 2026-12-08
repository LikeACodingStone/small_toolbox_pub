@echo off
setlocal
rem Audio Filter Tools - Windows environment setup.
rem Works from a local folder or straight from a Samba share (\\server\share\...).
rem The virtual environment is created on THIS PC (not on the share), so the
rem Linux .venv in the project folder is never touched and every Windows PC
rem gets a venv that matches its own Python install.

rem pushd maps a temporary drive letter when the folder is a UNC path.
pushd "%~dp0.." || (
    echo Cannot open the project folder: "%~dp0.."
    goto :fail_nopopd
)

if not defined AFT_HOME set "AFT_HOME=%LOCALAPPDATA%\AudioFilterTools"
set "VENV_DIR=%AFT_HOME%\venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "PIP_CACHE_DIR=%AFT_HOME%\pip_cache"
set "TMP=%AFT_HOME%\tmp"
set "TEMP=%AFT_HOME%\tmp"
set "PYTHONDONTWRITEBYTECODE=1"
if not exist "%PIP_CACHE_DIR%" mkdir "%PIP_CACHE_DIR%"
if not exist "%TMP%" mkdir "%TMP%"

rem Prefer the py launcher; "python" may be the Microsoft Store stub.
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && set "PY=python"
if not defined PY (
    echo Python 3.9 or newer was not found.
    echo Install it from https://www.python.org/downloads/windows/
    echo and tick "Add python.exe to PATH" during setup.
    goto :fail
)

rem Recreate the venv if it is missing or broken (e.g. Python was upgraded).
if exist "%VENV_PY%" (
    "%VENV_PY%" -c "import sys" >nul 2>nul || (
        echo Existing virtual environment is broken, recreating it...
        rmdir /s /q "%VENV_DIR%"
    )
)
if not exist "%VENV_PY%" (
    echo Creating virtual environment in "%VENV_DIR%" ...
    %PY% -m venv "%VENV_DIR%" || goto :fail
)

"%VENV_PY%" -m pip install --upgrade pip || goto :fail
"%VENV_PY%" -m pip install -r requirements.txt || goto :fail

echo.
echo Environment setup complete.
echo Virtual environment: "%VENV_DIR%"
echo Start the app with Start_AudioFilterTools.bat
popd
if not defined AFT_NO_PAUSE pause
endlocal
exit /b 0

:fail
popd
:fail_nopopd
echo.
echo Environment setup FAILED.
if not defined AFT_NO_PAUSE pause
endlocal
exit /b 1
