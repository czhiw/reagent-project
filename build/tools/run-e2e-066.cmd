@echo off
rem ===========================================================================
rem  v0.6.6 installer E2E acceptance test (isolated / safe)
rem
rem  Why cmd and not python as orchestrator:
rem    On a fresh install $INSTDIR\bin\killall.cmd does not exist yet, so the
rem    installer takes the fallback branch (taskkill /F /IM python.exe /T) and
rem    would kill the python process running this test.
rem  Countermeasures:
rem    1) pre-seed $INSTDIR\bin\killall.cmd so the port-based branch is used;
rem    2) REAGENT_KILL_PORTS=8769 only - the host instance on 8787 is never hit;
rem    3) install/uninstall driven by cmd, python only runs after install;
rem    4) HKCU env REAGENT_WEB_DATA_DIR is snapshotted and restored.
rem ===========================================================================
setlocal enabledelayedexpansion
cd /d D:\code\48reagent-for-window

set "EXE=release\Reagent-Setup-0.6.6-x64.exe"
set "ROOT=D:\ReagentTest66"
set "DATA=D:\ReagentTestData66"
set "BK=D:\Backup-reagent-20261109"
set "LOG=build\tmp\e2e066.log"
set "KILLPORTS=8769"
set "REAGENT_KILL_PORTS=8769"
set "PYTHONPATH=build\tools"
set "PYTHONIOENCODING=utf-8"

echo ===== v0.6.6 E2E (isolated) %DATE% %TIME% > "%LOG%"
call :log "install dir = %ROOT%"
call :log "data dir    = %DATA%"
call :log "kill ports  = %KILLPORTS% (host 8787 untouched)"

if not exist "%BK%" mkdir "%BK%"
reg query HKCU\Environment /v REAGENT_WEB_DATA_DIR > "%BK%\env-before.txt" 2>&1
call :log "snapshot REAGENT_WEB_DATA_DIR:"
for /f "delims=" %%L in (%BK%\env-before.txt) do call :log "  %%L"

rem --- 1) clean only dedicated test dirs ---
if exist "%ROOT%" rmdir /s /q "%ROOT%"
if exist "%DATA%" rmdir /s /q "%DATA%"

rem --- 2) pre-seed killall.cmd (forces port-based branch) ---
mkdir "%ROOT%\bin" 2>nul
copy /y "build\payload\bin\killall.cmd" "%ROOT%\bin\killall.cmd" >nul
if exist "%ROOT%\bin\killall.cmd" (call :log "pre-seeded killall.cmd") else (call :log "!! pre-seed killall.cmd FAILED")

rem --- 3) silent install ---
call :log "--- 1) silent install ---"
start /wait "" "%EXE%" /S /DATADIR=%DATA% /D=%ROOT%
call :log "  installer exit = !ERRORLEVEL!"
if not exist "%ROOT%\app\launcher.mjs" (
  call :log "FAIL install: missing %ROOT%\app\launcher.mjs"
  goto :envrestore
)
call :log "PASS install ok"

rem --- 4) post-install checks (python is safe now) ---
call :log "--- 2) content & runtime checks (check-066.py) ---"
python build\tools\check-066.py >> "%LOG%" 2>&1
call :log "  check-066 exit = !ERRORLEVEL!"

rem --- 5) silent uninstall ---
call :log "--- 3) silent uninstall ---"
if exist "%ROOT%\Uninstall.exe" (
  start /wait "" "%ROOT%\Uninstall.exe" /S
  call :log "  uninstaller exit = !ERRORLEVEL!"
) else (
  call :log "FAIL Uninstall.exe not found"
)
set /a N=0
:waitgone
if not exist "%ROOT%" goto :gonedone
set /a N+=1
if !N! GEQ 90 goto :gontimeout
ping -n 3 127.0.0.1 >nul
goto :waitgone
:gontimeout
call :log "FAIL uninstall timeout, install dir still exists"
goto :envrestore
:gonedone
call :log "PASS uninstall done (!N! polls)"

:envrestore
call :log "--- 4) restore REAGENT_WEB_DATA_DIR ---"
findstr /C:"REAGENT_WEB_DATA_DIR" "%BK%\env-before.txt" >nul 2>&1
if errorlevel 1 (
  reg delete HKCU\Environment /v REAGENT_WEB_DATA_DIR /f >nul 2>&1
  call :log "  no original value: removed test value"
) else (
  set "VAL="
  for /f "tokens=2,*" %%A in ('reg query HKCU\Environment /v REAGENT_WEB_DATA_DIR ^| findstr REAGENT_WEB_DATA_DIR') do set "VAL=%%B"
  if defined VAL reg add HKCU\Environment /v REAGENT_WEB_DATA_DIR /t REG_EXPAND_SZ /d "!VAL!" /f >nul
  call :log "  restored to: !VAL!"
)
reg query HKCU\Environment /v REAGENT_WEB_DATA_DIR 2>nul | findstr REAGENT_WEB_DATA_DIR >> "%LOG%"

if exist "%DATA%" rmdir /s /q "%DATA%"
call :log "===== done %DATE% %TIME%"
type "%LOG%"
endlocal & exit /b 0

:log
echo %~1
echo %~1>> "%LOG%"
exit /b 0
