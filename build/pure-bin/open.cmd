@echo off
setlocal
call "%~dp0env.cmd"
start "" "%REAGENT_URL%"
endlocal
