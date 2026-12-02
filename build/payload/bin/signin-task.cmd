@echo off
rem Daily sign-in scheduled-task helper (called by installer / server-start).
setlocal
call "%~dp0env.cmd"
if not exist "%REAGENT_ROOT%\runtime\node\node.exe" (
  echo [signin-task] bundled node missing
  endlocal & exit /b 1
)
"%REAGENT_ROOT%\runtime\node\node.exe" "%REAGENT_ROOT%\bin\signin-task.mjs" %*
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
