@echo off
rem MCP stdio launcher. All paths absolute; cwd chosen by 8787 spawn is irrelevant.
rem Prefer the dsh Python (3.12.14): the isolated cleanup suite is stable 41/41
rem on it, while C:\Python312 (3.12.1) yields a flaky 40/41 on S8.
set "PY=C:\Users\admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=C:\Python312\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "D:\code\48reagent-for-window\tools\reagent-test-agent\server.py"
