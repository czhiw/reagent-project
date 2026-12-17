@echo off
rem Reagent runtime environment (called by the other scripts).
pushd "%~dp0.."
set "REAGENT_ROOT=%CD%"
popd

set "REAGENT_NODE=%REAGENT_ROOT%\runtime\node\node.exe"
if not exist "%REAGENT_NODE%" set "REAGENT_NODE=node"

set "JAVA_HOME=%REAGENT_ROOT%\runtime\jre"
rem bundled Python runtime (document skills: docx / pptx / xlsx / pdf)
set "PYTHON_COMMAND=%REAGENT_ROOT%\runtime\python\python.exe"
if not exist "%PYTHON_COMMAND%" set "PYTHON_COMMAND=python"

rem bundled Git for Windows (git + bash, used by the agent's shell tools)
if not defined GIT_INSTALL_ROOT set "GIT_INSTALL_ROOT=%REAGENT_ROOT%\runtime\git"

set "PATH=%REAGENT_ROOT%\runtime\jre\bin;%REAGENT_ROOT%\runtime\python;%REAGENT_ROOT%\runtime\node;%REAGENT_ROOT%\runtime\git\cmd;%REAGENT_ROOT%\runtime\git\usr\bin;%PATH%"

rem bundled pi coding agent
set "PI_AGENT_COMMAND=%REAGENT_ROOT%\bin\pi.cmd"

rem data directory: database, sessions, attachments, logs
rem 优先级：注册表（安装时写入，始终最新）> 环境变量 > 默认位置
rem 若反过来，重装后从旧会话（Explorer）启动的进程会带着上一次的
rem REAGENT_WEB_DATA_DIR，把新选择的数据目录盖掉（v0.7.0 真机 E2E 实测到）。
set "REAGENT_WEB_DATA_DIR="
for /f "tokens=2,*" %%a in ('reg query "HKCU\Software\ReagentPure" /v DataDir 2^>nul ^| findstr /i DataDir') do if not defined REAGENT_WEB_DATA_DIR set "REAGENT_WEB_DATA_DIR=%%b"
if not defined REAGENT_WEB_DATA_DIR set "REAGENT_WEB_DATA_DIR=%LOCALAPPDATA%\Reagent\data"
if not exist "%REAGENT_WEB_DATA_DIR%" mkdir "%REAGENT_WEB_DATA_DIR%" 2>nul
rem listen port
if not defined WEB_PORT set "WEB_PORT=8787"
set "WEB_PUBLIC_PORT=%WEB_PORT%"

rem bundled local model service (OpenAI compatible, 127.0.0.1:8001)
if not defined CODEBUDDY_DIR set "CODEBUDDY_DIR=%REAGENT_ROOT%\codebuddy"
if not defined CODEBUDDY_PORT set "CODEBUDDY_PORT=8001"

rem local onboarding helper (license gate -> model auth -> model config)
if not defined ONBOARD_PORT set "ONBOARD_PORT=8799"

set "REAGENT_URL=https://127.0.0.1:%WEB_PORT%"
