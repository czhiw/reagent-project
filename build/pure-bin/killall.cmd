@echo off
rem ===========================================================================
rem  清理占用安装目录的进程 / 解锁被占用的文件（安装、卸载前调用）
rem  用法: killall.cmd "<安装目录>" ["<工具目录>，默认脚本所在目录"]
rem
rem  v0.6.9：新增 killbypath.py（纯 ctypes，不依赖 PowerShell / WMI）
rem    1) 停服务脚本；2) 按端口杀 8787 / 8001 / 8799
rem    3) 按可执行路径杀（PowerShell，可能被策略或 EDR 拦掉，失败不影响后续）
rem    4) 按可执行路径杀（killbypath.py --kill，纯 ctypes，可靠）
rem    5) 兜底：仍被占用的 exe/dll/jar 改名成 *.reagent-old（运行中的文件允许改名）
rem
rem  背景：v0.6.8 报「不能打开要写入的文件: runtime\git\usr\bin\bash.exe」。
rem  孤儿 bash.exe 不监听任何端口，PowerShell 被拦掉时无人清理，NSIS 只能 Abort。
rem  运行中的 exe 无法覆盖但可以改名，所以改名兜底能保证安装流程不中断。
rem
rem  注意：本文件必须是 GBK(936) + CRLF，UTF-8 会让尾部 CR 或双字节字符破坏 rem 行。
rem ===========================================================================
setlocal enabledelayedexpansion

set "TARGET=%~1"
if "%TARGET%"=="" for %%I in ("%~dp0..") do set "TARGET=%%~fI"
set "TOOLS=%~2"
if "%TOOLS%"=="" set "TOOLS=%~dp0"
if "%TOOLS:~-1%"=="\" set "TOOLS=%TOOLS:~0,-1%"
if "%REAGENT_KILL_PORTS%"=="" set "REAGENT_KILL_PORTS=8787 8001 8799"
set "SELF=%REAGENT_KILL_GUARD_PID%"
set "PSX=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "HELPER=%TOOLS%\killbypath.py"
set "GUARDARG="
if defined SELF set "GUARDARG=--guard %SELF%"

echo [killall] target: %TARGET%

rem ---- 0) 找内置 python（py311 优先，其次 3.12） ----
set "PY="
if exist "%TARGET%\runtime\py311\python.exe" set "PY=%TARGET%\runtime\py311\python.exe"
if not defined PY if exist "%TARGET%\runtime\python\python.exe" set "PY=%TARGET%\runtime\python\python.exe"
if not exist "%HELPER%" echo [killall] WARN: helper missing: %HELPER%
if not defined PY echo [killall] WARN: no bundled python, fallback to image-name kill

rem ---- 1) 停服务脚本 ----
if exist "%TARGET%\bin\server-stop.cmd" call "%TARGET%\bin\server-stop.cmd" >nul 2>&1
if exist "%TARGET%\bin\codebuddy-stop.cmd" call "%TARGET%\bin\codebuddy-stop.cmd" >nul 2>&1

rem ---- 2) 清理上次遗留的 *.reagent-old ----
if defined PY if exist "%HELPER%" "%PY%" "%HELPER%" "%TARGET%" --cleanup

rem ---- 3) 三轮强制清理 ----
set "ROUND=0"
:rounds
set /a ROUND+=1
echo [killall] round !ROUND!

rem 3.1 按端口
for %%P in (%REAGENT_KILL_PORTS%) do (
  for /f "tokens=5" %%p in ('netstat -ano -p TCP ^| findstr /C:":%%P " ^| findstr /I LISTENING') do (
    if "%%p"=="%SELF%" (
      echo [killall] skip self pid %%p
    ) else (
      echo [killall] port %%P -^> pid %%p
      taskkill /F /PID %%p /T >nul 2>&1
    )
  )
)

rem 3.2 按可执行路径（PowerShell 版，可能被策略拦掉，失败忽略）
if not exist "%PSX%" goto :no_ps
set "REAGENT_KILL_TARGET=%TARGET%\"
if not defined SELF set "REAGENT_KILL_SELF=0"
if defined SELF set "REAGENT_KILL_SELF=%SELF%"
"%PSX%" -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "try{$t=$env:REAGENT_KILL_TARGET.ToLower();$s=$env:REAGENT_KILL_SELF;if(-not $s){$s='0'};$self=[int]$s;Get-CimInstance Win32_Process -ErrorAction SilentlyContinue|Where-Object{$_.ExecutablePath -and $_.ExecutablePath.ToLower().StartsWith($t) -and $_.ProcessId -ne $self}|ForEach-Object{Write-Host ('[killall] ps kill ' + $_.ProcessId + ' ' + $_.ExecutablePath);Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue}}catch{}" >nul 2>&1
:no_ps

rem 3.3 按可执行路径（ctypes 版，不依赖 PowerShell / WMI）
if defined PY if exist "%HELPER%" "%PY%" "%HELPER%" "%TARGET%" --kill %GUARDARG%

if !ROUND! LSS 3 (
  ping -n 2 127.0.0.1 >nul
  goto rounds
)

rem ---- 4) 兜底：仍被占用的文件改名，保证 NSIS 能写入新文件 ----
if defined PY if exist "%HELPER%" "%PY%" "%HELPER%" "%TARGET%" --unlock

rem 没有内置 python 时的镜像名兜底（只在该镜像确实属于本安装目录时执行）
if not defined PY (
  if exist "%TARGET%\runtime\git\usr\bin\bash.exe" taskkill /F /IM bash.exe /T >nul 2>&1
  if exist "%TARGET%\runtime\node\node.exe" taskkill /F /IM node.exe /T >nul 2>&1
  if exist "%TARGET%\runtime\jre\bin\java.exe" taskkill /F /IM java.exe /T >nul 2>&1
  if exist "%TARGET%\runtime\py311\python.exe" taskkill /F /IM python.exe /T >nul 2>&1
  if exist "%TARGET%\runtime\python\python.exe" taskkill /F /IM python.exe /T >nul 2>&1
)

rem ---- 5) 等端口释放（最多约 10 秒） ----
set "WAIT=0"
:waitloop
set "BUSY="
for %%P in (%REAGENT_KILL_PORTS%) do (
  for /f "tokens=5" %%p in ('netstat -ano -p TCP ^| findstr /C:":%%P " ^| findstr /I LISTENING') do (
    if not "%%p"=="%SELF%" set "BUSY=1"
  )
)
if not defined BUSY goto done
set /a WAIT+=1
if !WAIT! GEQ 10 goto done
ping -n 2 127.0.0.1 >nul
goto waitloop

:done
if defined BUSY (
  echo [killall] still busy, files renamed to *.reagent-old if possible
) else (
  echo [killall] done, ports free
)
endlocal & exit /b 0
