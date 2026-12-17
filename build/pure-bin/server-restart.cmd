@echo off
setlocal
call "%~dp0server-stop.cmd" >nul 2>&1
call "%~dp0server-start.cmd" %*
set "CODE=%ERRORLEVEL%"
endlocal & exit /b %CODE%
