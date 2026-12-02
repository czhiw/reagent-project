@echo off
chcp 936 >nul 2>&1
setlocal enabledelayedexpansion
set "LANG=zh_CN.UTF-8"
call "%~dp0env.cmd"

set "REPORT=%USERPROFILE%\Desktop\Reagent-诊断报告.txt"
rem 每次用独立目录：上一次诊断启动的服务可能仍占着 start.txt，共用目录会清理失败
set "WORK=%TEMP%\reagent-diag-!RANDOM!"
mkdir "%WORK%" 2>nul
set "RB=%WORK%\report.txt"

echo ReAgent 诊断中，请稍候（约 20 秒）...
echo.

> "%RB%" echo ============================================================
>>"%RB%" echo  ReAgent 诊断报告
>>"%RB%" echo  生成时间: %DATE% %TIME%
>>"%RB%" echo ============================================================
>>"%RB%" echo.

call :section "一、系统信息"
>>"%RB%" ver
>>"%RB%" echo 计算机名: %COMPUTERNAME%    用户: %USERNAME%
>>"%RB%" echo 安装目录: %REAGENT_ROOT%
>>"%RB%" echo 数据目录: %REAGENT_WEB_DATA_DIR%
>>"%RB%" echo 端口: WEB_PORT=%WEB_PORT%  CODEBUDDY_PORT=%CODEBUDDY_PORT%  ONBOARD_PORT=%ONBOARD_PORT%
>>"%RB%" echo.

call :section "二、关键文件"
call :check "%REAGENT_ROOT%\app\dist\server\index.js"        "服务端 index.js"
call :check "%REAGENT_ROOT%\app\dist\client\index.html"      "前端 index.html"
call :check "%REAGENT_ROOT%\runtime\node\node.exe"           "内置 Node"
call :check "%REAGENT_ROOT%\runtime\jre\bin\java.exe"        "内置 Java"
call :check "%REAGENT_ROOT%\runtime\python\python.exe"       "内置 Python"
call :check "%REAGENT_ROOT%\runtime\pi\node_modules\@earendil-works\pi-coding-agent\dist\bundle\cli.js" "内置 pi"
call :check "%REAGENT_ROOT%\app\workers\pdf-redaction\pdf-redaction.jar" "PDF 处理程序"
call :check "%REAGENT_ROOT%\codebuddy\run.py"     "模型服务"
call :check "%REAGENT_ROOT%\app\ssl\key.pem"                 "SSL key"
>>"%RB%" echo.

call :section "三、运行时能否执行（最常被安全软件拦截）"
"%REAGENT_ROOT%\runtime\node\node.exe" -v > "%WORK%\node.txt" 2>&1
if errorlevel 1 (
  >>"%RB%" echo [失败] node.exe 无法运行：
  type "%WORK%\node.txt" >>"%RB%"
) else (
  >>"%RB%" echo [正常] node 版本：
  type "%WORK%\node.txt" >>"%RB%"
)
"%REAGENT_ROOT%\runtime\jre\bin\java.exe" -version > "%WORK%\java.txt" 2>&1
if errorlevel 1 (
  >>"%RB%" echo [失败] java.exe 无法运行
) else (
  >>"%RB%" echo [正常] java 可执行
)
"%REAGENT_ROOT%\runtime\python\python.exe" -c "print('ok')" > "%WORK%\py.txt" 2>&1
if errorlevel 1 (
  >>"%RB%" echo [失败] python.exe 无法运行
) else (
  >>"%RB%" echo [正常] python 可执行
)
if not exist "%REAGENT_ROOT%\app\extensions\node_modules\@earendil-works" (
  >>"%RB%" echo [警告] app\extensions\node_modules 目录联接缺失（扩展依赖可能解析失败）
) else (
  >>"%RB%" echo [正常] 扩展依赖联接存在
)
>>"%RB%" echo.

call :section "四、端口占用"
netstat -ano -p TCP | findstr /C:":%WEB_PORT% " > "%WORK%\port.txt" 2>&1
if errorlevel 1 (
  >>"%RB%" echo [信息] 端口 %WEB_PORT% 当前没有监听（服务未启动）
) else (
  >>"%RB%" echo [信息] 端口 %WEB_PORT% 监听情况：
  type "%WORK%\port.txt" >>"%RB%"
)
>>"%RB%" echo.

call :section "五、尝试前台启动服务"
>>"%RB%" echo 执行: server-start.cmd
call "%REAGENT_ROOT%\bin\server-start.cmd" > "%WORK%\start.txt" 2>&1
set "START_CODE=!ERRORLEVEL!"
>>"%RB%" echo 退出码: !START_CODE!
type "%WORK%\start.txt" >>"%RB%"
>>"%RB%" echo.

call :section "六、服务日志 web.log（末尾 40 行）"
if exist "%REAGENT_WEB_DATA_DIR%\web.log" (
  powershell -NoProfile -Command "Get-Content -Path '%REAGENT_WEB_DATA_DIR%\web.log' -Tail 40 -Encoding UTF8 | ForEach-Object { $_.Replace([string][char]0x2713,'[OK]').Replace([string][char]0x2717,'[X]').Replace([string][char]0x26A0,'[!]') }" >>"%RB%" 2>&1
) else (
  >>"%RB%" echo [缺失] 没有找到 %REAGENT_WEB_DATA_DIR%\web.log
  >>"%RB%" echo         说明服务从未成功写入日志，多为启动即失败（见下方 start.log）
)
>>"%RB%" echo.

call :section "七、启动输出 start.log（末尾 40 行）"
if exist "%REAGENT_WEB_DATA_DIR%\start.log" (
  powershell -NoProfile -Command "Get-Content -Path '%REAGENT_WEB_DATA_DIR%\start.log' -Tail 40 -Encoding UTF8 | ForEach-Object { $_.Replace([string][char]0x2713,'[OK]').Replace([string][char]0x2717,'[X]').Replace([string][char]0x26A0,'[!]') }" >>"%RB%" 2>&1
) else (
  >>"%RB%" echo [缺失] 没有找到 %REAGENT_WEB_DATA_DIR%\start.log
)
>>"%RB%" echo.

call :section "八、模型服务"
netstat -ano -p TCP | findstr /C:":%CODEBUDDY_PORT% " > "%WORK%\cb.txt" 2>&1
if errorlevel 1 ( >>"%RB%" echo [信息] 端口 %CODEBUDDY_PORT% 未监听 ) else ( type "%WORK%\cb.txt" >>"%RB%" )
if exist "%REAGENT_ROOT%\codebuddy\logs\service.err.log" (
  >>"%RB%" echo 日志末尾：
  powershell -NoProfile -Command "Get-Content -Path '%REAGENT_ROOT%\codebuddy\logs\service.err.log' -Tail 15 -Encoding UTF8 | ForEach-Object { $_.Replace([string][char]0x2713,'[OK]').Replace([string][char]0x2717,'[X]').Replace([string][char]0x26A0,'[!]') }" >>"%RB%" 2>&1
)
>>"%RB%" echo.

call :section "九、安全软件"
powershell -NoProfile -Command "Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction SilentlyContinue | ForEach-Object { $_.displayName }" > "%WORK%\av.txt" 2>&1
if errorlevel 1 ( >>"%RB%" echo 无法读取安全软件列表 ) else ( type "%WORK%\av.txt" >>"%RB%" )
>>"%RB%" echo.
>>"%RB%" echo 如果上面出现“无法运行 / 拒绝访问 / 文件缺失”，通常是安全软件（360、火绒、Defender 等）
>>"%RB%" echo 拦截了 runtime 下的 exe。请把安装目录加入信任/白名单后重试：
>>"%RB%" echo   %REAGENT_ROOT%
>>"%RB%" echo.

rem ---- 报告转 UTF-8（带 BOM）：cmd echo 是 GBK，直接交给上传/其它工具会变成乱码 ----
powershell -NoProfile -Command "$c=[IO.File]::ReadAllText('%RB%',[Text.Encoding]::GetEncoding(936)); [IO.File]::WriteAllText('%WORK%\report-utf8.txt', $c, (New-Object Text.UTF8Encoding $true))" >nul 2>&1
if not exist "%WORK%\report-utf8.txt" copy /y "%RB%" "%WORK%\report-utf8.txt" >nul 2>&1
rem 桌面上的旧报告可能正被记事本占用 -> 失败就换个文件名
copy /y "%WORK%\report-utf8.txt" "%REPORT%" >nul 2>&1
if errorlevel 1 (
  set "REPORT=%USERPROFILE%\Desktop\Reagent-诊断报告-!RANDOM!.txt"
  copy /y "%WORK%\report-utf8.txt" "!REPORT!" >nul 2>&1
)

echo.
echo 诊断完成，报告已保存到：
echo   %REPORT%
start "" notepad "%REPORT%"
rem 临时目录可能仍被刚启动的服务占用，删不掉就留着（下次用新目录）
rmdir /s /q "%WORK%" >nul 2>&1
exit /b 0

:section
>>"%RB%" echo ------------------------------------------------------------
>>"%RB%" echo %~1
>>"%RB%" echo ------------------------------------------------------------
exit /b 0

:check
if exist "%~1" (
  for %%A in ("%~1") do >>"%RB%" echo [正常] %~2  - %%~zA 字节
) else (
  >>"%RB%" echo [缺失] %~2  -^>  %~1
)
exit /b 0
