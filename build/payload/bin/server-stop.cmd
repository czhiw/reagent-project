@echo off
setlocal
call "%~dp0env.cmd"

rem stop the onboarding helper first
set "OB_PID_FILE=%REAGENT_WEB_DATA_DIR%\onboard.pid"
if not exist "%OB_PID_FILE%" goto :skip_onboard
set /p OB_PID=<"%OB_PID_FILE%"
if not defined OB_PID goto :skip_onboard
taskkill /F /PID %OB_PID% /T >nul 2>&1
del /q "%OB_PID_FILE%" >nul 2>&1
:skip_onboard

"%REAGENT_NODE%" "%REAGENT_ROOT%\app\launcher.mjs" stop %*
set "CODE=%ERRORLEVEL%"
endlocal & exit /b %CODE%
