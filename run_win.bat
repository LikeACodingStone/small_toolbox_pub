@echo off
rem EcoPower Windows launcher (self-elevating)
net session >nul 2>&1
if errorlevel 1 (
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
    )
    exit /b
)
rem No arguments: open the window.
if not "%~1"=="" goto console
py -3 -c "import PyQt5" >nul 2>&1 || python -c "import PyQt5" >nul 2>&1 || (
    echo Installing PyQt5...
    py -3 -m pip install PyQt5==5.15.11 || python -m pip install PyQt5==5.15.11
)
where pyw >nul 2>&1
if not errorlevel 1 (
    start "" pyw -3 "%~dp0ecopower_gui.py"
    exit /b
)
where pythonw >nul 2>&1
if not errorlevel 1 (
    start "" pythonw "%~dp0ecopower_gui.py"
    exit /b
)
goto nopython
:console
where py >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0ecopower.py" %*
    goto done
)
where python >nul 2>&1
if not errorlevel 1 (
    python "%~dp0ecopower.py" %*
    goto done
)
:nopython
echo Python 3 not found. Install it from https://www.python.org/downloads/ (check "Install for all users").
:done
pause
