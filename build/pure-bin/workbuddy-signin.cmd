@echo off
rem ===========================================================================
rem  每日签到（WorkBuddy / Qoder CN）—— 无需用户点击的自动领取
rem
rem  用法：
rem    workbuddy-signin.cmd                 显示菜单
rem    workbuddy-signin.cmd install-task    注册/更新每日自动签到计划任务（推荐）
rem    workbuddy-signin.cmd remove-task     删除计划任务
rem    workbuddy-signin.cmd status          查看计划任务状态
rem    workbuddy-signin.cmd auto            静默签到一次（无窗口，结果写日志）
rem    workbuddy-signin.cmd auto-poll       静默补签 + 成长中心（计划任务轮询用）
rem    workbuddy-signin.cmd once            前台签到一次（显示结果）
rem    workbuddy-signin.cmd qoder           领取 Qoder CN 每日 Credits
rem    workbuddy-signin.cmd doctor          检查本机登录凭据
rem
rem  说明：
rem    * 只读取本机 WorkBuddy / Qoder 客户端的登录态，脚本内不保存任何密钥
rem    * 自动模式在用户未登录时静默跳过（signin.py 返回 NO_AUTH），不弹窗、不报错
rem    * 计划任务由 bin\signin-task.mjs 注册（每天 09:00 + 每 4 小时补签）
rem    * 登录凭据一旦出现，下一次触发即自动领取，无需再做任何操作
rem ===========================================================================
setlocal EnableDelayedExpansion
call "%~dp0env.cmd"

set "TOOLDIR=%REAGENT_ROOT%\tools\workbuddy-auto-signin"
set "PY=%REAGENT_ROOT%\runtime\python\python.exe"
rem 内置 Python 的 stdout 默认 UTF-8，本脚本在 936 代码页下运行 -> 中文会乱码；
rem 让 Python 按控制台代码页输出（极个别符号会降级为 ?）
if not defined PYTHONIOENCODING set "PYTHONIOENCODING=gbk:replace"
set "PYW=%REAGENT_ROOT%\runtime\python\pythonw.exe"
if not exist "%PYW%" set "PYW=%PY%"
set "NODE=%REAGENT_ROOT%\runtime\node\node.exe"
if not exist "%NODE%" set "NODE=node"
set "TASKTOOL=%REAGENT_ROOT%\bin\signin-task.mjs"
set "ACTION=%~1"
if "%ACTION%"=="" set "ACTION=menu"

rem 签到日志统一落到数据目录（覆盖脚本目录默认值）
if defined REAGENT_WEB_DATA_DIR (
  if not exist "%REAGENT_WEB_DATA_DIR%\logs" mkdir "%REAGENT_WEB_DATA_DIR%\logs" 2>nul
  set "WORKBUDDY_SIGNIN_LOG=%REAGENT_WEB_DATA_DIR%\logs\signin.log"
)

if not exist "%TOOLDIR%\signin.py" (
  echo [错误] 找不到签到脚本：%TOOLDIR%\signin.py
  echo        安装包可能不完整，请重新安装。
  goto :end_fail
)
if not exist "%PY%" (
  echo [错误] 找不到内置 Python：%PY%
  goto :end_fail
)

if /i "%ACTION%"=="menu" goto :menu
if /i "%ACTION%"=="once" goto :once
if /i "%ACTION%"=="auto" goto :auto
if /i "%ACTION%"=="auto-poll" goto :auto_poll
if /i "%ACTION%"=="qoder" goto :qoder
if /i "%ACTION%"=="doctor" goto :doctor
if /i "%ACTION%"=="install-task" goto :install_task
if /i "%ACTION%"=="remove-task" goto :remove_task
if /i "%ACTION%"=="status" goto :status
echo [错误] 未知参数：%ACTION%
goto :usage

:menu
echo ============================================================
echo  每日签到（WorkBuddy / Qoder CN）
echo ============================================================
echo   1. 立即签到一次（显示结果）
echo   2. 开启 / 更新【每日自动签到】（计划任务，无需再点）
echo   3. 查看 / 删除自动签到计划任务
echo   4. 立即领取 Qoder CN 每日 Credits
echo   5. 检查本机登录凭据
echo   6. 静默签到一次（结果写入日志，可配合排错）
echo   0. 退出
echo ------------------------------------------------------------
echo   提示：注册过自动签到后，只要本机登录过 CodeBuddy，
echo         每天 09:00（以及每 4 小时补签）会自动领取积分。
echo ------------------------------------------------------------
set /p "CHOICE=请选择 [0-6]："
if "%CHOICE%"=="1" goto :once
if "%CHOICE%"=="2" goto :install_task
if "%CHOICE%"=="3" goto :status
if "%CHOICE%"=="4" goto :qoder
if "%CHOICE%"=="5" goto :doctor
if "%CHOICE%"=="6" goto :auto
goto :end_ok

:once
echo.
echo [WorkBuddy] 立即签到 ...
"%PY%" "%TOOLDIR%\signin.py" auto
set "RC=%ERRORLEVEL%"
goto :pause_done

:auto
"%PYW%" "%TOOLDIR%\signin.py" silent
set "RC=%ERRORLEVEL%"
if /i "%ACTION%"=="menu" goto :pause_done
goto :end_rc

:auto_poll
"%PYW%" "%TOOLDIR%\signin.py" silent-poll
set "RC=%ERRORLEVEL%"
goto :end_rc

:qoder
echo.
echo [Qoder CN] 领取每日 Credits ...
"%PY%" "%TOOLDIR%\qoder_signin.py"
set "RC=%ERRORLEVEL%"
goto :pause_done

:doctor
echo.
"%PY%" "%TOOLDIR%\signin.py" doctor
set "RC=%ERRORLEVEL%"
goto :pause_done

:install_task
echo.
echo 正在注册每日自动签到计划任务 ...
if not exist "%TASKTOOL%" (
  echo [错误] 找不到 %TASKTOOL%
  set "RC=1"
  goto :pause_done
)
"%NODE%" "%TASKTOOL%" --force --verbose
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" (
  echo [成功] 已注册：每天 09:00 自动签到 + 每 4 小时补签（错过会自动补跑）
  echo        未登录 CodeBuddy 时静默跳过；登录后下次触发即自动领取。
) else (
  echo [失败] 计划任务注册失败。若提示“拒绝访问”，请用登录 CodeBuddy 的同一账号以管理员身份重试。
)
goto :pause_done

:remove_task
echo.
"%NODE%" "%TASKTOOL%" --remove --verbose
set "RC=%ERRORLEVEL%"
goto :pause_done

:status
echo.
"%NODE%" "%TASKTOOL%" --status
set "RC=%ERRORLEVEL%"
if /i "%ACTION%"=="menu" (
  echo.
  set /p "DEL=要删除自动签到计划任务吗？[y/N]："
  if /i "!DEL!"=="y" goto :remove_task
)
goto :end_ok

:pause_done
echo.
if "%RC%"=="0" (
  echo [完成] 命令返回 0。
) else (
  echo [注意] 命令返回 %RC%。未登录时会返回 2（NO_AUTH），属正常。
)
if /i "%ACTION%"=="menu" pause
endlocal & exit /b %RC%

:usage
echo.
echo 用法：workbuddy-signin.cmd [install-task^|remove-task^|status^|auto^|auto-poll^|once^|qoder^|doctor]
echo.

:end_ok
endlocal & exit /b 0

:end_rc
endlocal & exit /b %RC%

:end_fail
endlocal & exit /b 1
