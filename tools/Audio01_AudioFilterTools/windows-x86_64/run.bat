@echo off
rem Audio01_AudioFilterTools: portable Windows release. Nothing needs to be installed.
rem  run.bat                start the app
rem  run.bat --self-check   check that the release loads
setlocal
set "ROOT=%~dp0"
set "TOOLBOX_PACKAGE_ROOT=%ROOT:~0,-1%"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
"%ROOT%python\python.exe" -c "import base64;exec(base64.b64decode('aW1wb3J0IGltcG9ydGxpYiwganNvbiwgb3MsIHN5cwpmcm9tIHBhdGhsaWIgaW1wb3J0IFBhdGgKcm9vdCA9IFBhdGgob3MuZW52aXJvblsnVE9PTEJPWF9QQUNLQUdFX1JPT1QnXSkKc3lzLnBhdGguaW5zZXJ0KDAsIHN0cihyb290IC8gJ2xpYicpKQptb2R1bGUgPSBpbXBvcnRsaWIuaW1wb3J0X21vZHVsZSgnYXVkaW9fZmlsdGVyX3Rvb2xzLmFwcCcpCmlmIHN5cy5hcmd2WzE6XSA9PSBbJy0tc2VsZi1jaGVjayddOgogICAgYXNzZXJ0IGNhbGxhYmxlKG1vZHVsZS5tYWluKQogICAgcHJpbnQoanNvbi5kdW1wcyh7J3N0YXR1cyc6ICdvaycsICd0b29sJzogJ0F1ZGlvMDFfQXVkaW9GaWx0ZXJUb29scycsICdtb2R1bGUnOiBtb2R1bGUuX19maWxlX199KSkKZWxzZToKICAgIHN5cy5leGl0KG1vZHVsZS5tYWluKCkpCg=='))" %*
if not errorlevel 1 exit /b 0
echo.
echo The tool stopped with an error. Details are in logs\debug.log next to run.bat.
if not defined TOOLBOX_NO_PAUSE pause
exit /b 1
