@echo off
setlocal
set "TOOL=%~dp0..\..\tools\System01_EcoPower\windows-x86_64\run.bat"
if not exist "%TOOL%" (
    echo Tool is not packaged. On Linux run: ./package.sh System01
    exit /b 1
)
call "%TOOL%" %*
