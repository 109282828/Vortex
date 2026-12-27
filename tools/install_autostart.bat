@echo off
setlocal
set "APPDIR=%APPDATA%\VortexBots"
set "TARGET=%APPDIR%\VortexBots.exe"
if not exist "%TARGET%" (
  echo [ERROR] %TARGET% not found.
  echo Put VortexBots.exe into %APPDIR% or run this from the folder with the exe.
  pause
  exit /b 1
)
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%STARTUP%\VortexBots.lnk'); $s.TargetPath='%TARGET%'; $s.WorkingDirectory='%APPDIR%'; $s.WindowStyle=7; $s.Description='VortexBots auto-start'; $s.Save()"
echo Autostart installed: %STARTUP%\VortexBots.lnk
echo To remove: delete that shortcut.
pause
