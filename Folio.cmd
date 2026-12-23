@echo off
setlocal
pushd "%~dp0" || exit /b 1
wsl.exe -d Ubuntu --exec python3 -B latex-workspace/server.py %*
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
