@echo off
setlocal
pushd "%~dp0latex-workspace" || exit /b 1
wsl.exe -d Ubuntu --exec python3 -B setup_codex.py %*
set "result=%errorlevel%"
popd
if not "%result%"=="0" echo Setup did not finish. See the message above.
pause
exit /b %result%
