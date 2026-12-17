@echo off
rem Background start: runs server-start.cmd and captures output to data\start.log
setlocal
call "%~dp0env.cmd"
if not exist "%REAGENT_WEB_DATA_DIR%" mkdir "%REAGENT_WEB_DATA_DIR%" >nul 2>&1
rem %DATE% 在中文系统里含本地化字（如"周五"），GBK 字节会污染 UTF-8 的 start.log
rem 用 PowerShell 生成纯 ASCII 时间戳
set "STAMP="
for /f "usebackq delims=" %%t in (`powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd-HH:mm:ss"`) do set "STAMP=%%t"
if not defined STAMP set "STAMP=unknown"
echo ===== start %STAMP% ===== >> "%REAGENT_WEB_DATA_DIR%\start.log"
call "%~dp0server-start.cmd" >> "%REAGENT_WEB_DATA_DIR%\start.log" 2>&1
endlocal
