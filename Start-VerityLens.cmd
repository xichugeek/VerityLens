@echo off
setlocal
pushd "%~dp0" || exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
set "result=%ERRORLEVEL%"
popd
if not "%result%"=="0" if "%~1"=="" pause
exit /b %result%
