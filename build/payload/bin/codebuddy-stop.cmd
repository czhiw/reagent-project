@echo off
rem Stop the bundled model service (used by uninstaller).
setlocal
call "%~dp0env.cmd"

rem 1) 1.5 及更早版本：独立进程
taskkill /F /IM CodeBuddy2API.exe /T >nul 2>&1

rem 2) 1.6 起：内置 Python 运行 web.py，按端口定位进程
for /f "tokens=5" %%p in ('netstat -ano -p TCP ^| findstr /C:":%CODEBUDDY_PORT% " ^| findstr /I LISTENING') do (
  taskkill /F /PID %%p /T >nul 2>&1
)

endlocal & exit /b 0
