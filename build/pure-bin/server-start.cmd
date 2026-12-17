@echo off
setlocal
call "%~dp0env.cmd"

rem ---- self check: bundled Node must be executable (blocked by AV is a common cause) ----
if exist "%REAGENT_ROOT%\runtime\node\node.exe" (
  "%REAGENT_ROOT%\runtime\node\node.exe" -v >nul 2>&1
  if errorlevel 1 (
    echo [ERROR] Bundled Node runtime cannot run: %REAGENT_ROOT%\runtime\node\node.exe
    echo         Usually blocked by antivirus [360/Huorong/Defender]. Add this folder to whitelist:
    endlocal & exit /b 1
  )
) else (
  echo [ERROR] Bundled Node runtime is missing. The installation may be incomplete; please reinstall.
  endlocal & exit /b 1
)

rem sync bundled default skills + verify bundled Python runtime
"%REAGENT_NODE%" "%REAGENT_ROOT%\bin\defaults.mjs" >nul 2>&1

rem ensure the daily sign-in scheduled tasks exist (auto claim points once CodeBuddy is logged in)
"%REAGENT_NODE%" "%REAGENT_ROOT%\bin\signin-task.mjs" --ensure >nul 2>&1

rem ---- detect the system default browser for Playwright MCP (chrome / msedge / firefox) ----
if not defined REAGENT_BROWSER (
  "%REAGENT_NODE%" "%REAGENT_ROOT%\bin\detect-browser.mjs" > "%TEMP%\reagent-browser.txt" 2>nul
  if exist "%TEMP%\reagent-browser.txt" (
    set /p REAGENT_BROWSER=<"%TEMP%\reagent-browser.txt"
    del /q "%TEMP%\reagent-browser.txt" >nul 2>&1
  )
)

echo Starting Reagent server ...
"%REAGENT_NODE%" "%REAGENT_ROOT%\app\launcher.mjs" start %*
set "CODE=%ERRORLEVEL%"
if not "%CODE%"=="0" goto :end
echo URL: %REAGENT_URL%

:end
echo URL: %REAGENT_URL%

rem background onboarding helper (license gate / CodeBuddy auto-configuration)
netstat -ano -p TCP | findstr /C:":%ONBOARD_PORT% " | findstr /I LISTENING >nul 2>&1
if errorlevel 1 "%REAGENT_NODE%" "%REAGENT_ROOT%\bin\onboard.mjs" --daemon-start >nul 2>&1

rem make sure the bundled CodeBuddy2API service is up (pure build has no model service: skip)
if exist "%REAGENT_ROOT%\codebuddy\run.py" "%REAGENT_NODE%" "%REAGENT_ROOT%\bin\onboard.mjs" --ensure-codebuddy >nul 2>&1
rem ---- start public tunnel for mobile App (failure does not affect local use) ----
if exist "%REAGENT_ROOT%\bin\tunnel.mjs" "%REAGENT_NODE%" "%REAGENT_ROOT%\bin\tunnel.mjs" --ensure >nul 2>&1

:end
endlocal & exit /b %CODE%
