@echo off
rem giftoqq entry point (ASCII only on purpose: cmd reads this file in OEM codepage)
rem Real logic lives in giftoqq-impl.ps1 next to this file.
setlocal
set "PS1=%~dp0giftoqq-impl.ps1"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%PS1%" %*
set "CODE=%errorlevel%"
endlocal & exit /b %CODE%

