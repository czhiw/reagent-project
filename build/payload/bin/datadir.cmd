@echo off
setlocal
call "%~dp0env.cmd"
if not exist "%REAGENT_WEB_DATA_DIR%" mkdir "%REAGENT_WEB_DATA_DIR%"
start "" explorer.exe "%REAGENT_WEB_DATA_DIR%"
endlocal
