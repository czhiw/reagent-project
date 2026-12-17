@echo off
rem 内置 pi 的启动器（走 pi-shim.mjs：兼容应用本体传的 --mcp / --workflow 参数）
setlocal
set "PI_ROOT=%~dp0.."
"%PI_ROOT%\runtime\node\node.exe" "%PI_ROOT%\bin\pi-shim.mjs" %*
set "CODE=%ERRORLEVEL%"
endlocal & exit /b %CODE%
