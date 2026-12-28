@echo off
rem Desktop, Start menu and login shortcuts for Small Toolbox. Run with --remove to undo.
set "TB_ROOT=%~dp0"
set "TB_REMOVE=%~1"
powershell -NoProfile -Command "$w=New-Object -ComObject WScript.Shell; foreach($k in 'Desktop','Programs','Startup'){ $p=Join-Path ([Environment]::GetFolderPath($k)) 'Small Toolbox.lnk'; if($env:TB_REMOVE -eq '--remove'){ Remove-Item $p -ErrorAction SilentlyContinue; continue }; $s=$w.CreateShortcut($p); $s.TargetPath=Join-Path $env:TB_ROOT 'run_toolbox_win.bat'; $s.WorkingDirectory=$env:TB_ROOT; $s.IconLocation=Join-Path $env:TB_ROOT 'code\icon.ico'; $s.WindowStyle=7; $s.Save() }"
pause
