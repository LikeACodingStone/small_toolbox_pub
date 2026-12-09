@echo off
setlocal
set "TOOL=%~dp0..\..\tools\Audio01_AudioFilterTools\windows-x86_64\run.bat"
if not exist "%TOOL%" (
    echo Tool is not packaged. On Linux run: python3 packaging/package_win.py Audio01
    exit /b 1
)
set "TOOLBOX_NO_PAUSE=1"
call "%TOOL%" %*
