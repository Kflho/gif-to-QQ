@echo off
rem gif-to-QQ installer launcher (ASCII only: cmd reads this file in the OEM codepage)
rem Passes all arguments through to install.ps1 next to this file.
setlocal
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "CODE=%errorlevel%"
endlocal & exit /b %CODE%
