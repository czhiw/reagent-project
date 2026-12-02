# 在远程 Windows 机器上跑安装包验收（安装 -> 自动签到计划任务 -> 卸载）
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File build\tools\test-remote-installer.ps1 `
#     -Computer 192.168.7.89 -User admin -Pass hanxing1302 `
#     -Exe release\Reagent-Setup-0.6.7-x64.exe
#
# 前置条件（在远程机器上，一次性）：
#   1) 打开「文件和打印机共享」，允许管理共享 C$/D$
#   2) 若用本地账号远程管理：reg add HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System ^
#        /v LocalAccountTokenFilterPolicy /t REG_DWORD /d 1 /f
#      或改用域账号
#   3) 或者启用 WinRM：Enable-PSRemoting -Force（脚本会优先用 WinRM，不可用时退回 schtasks /S）
#
# 说明：本脚本只在远程机器上安装/卸载，不碰本机任何实例。

[CmdletBinding()]
param(
    [string]$Computer = '192.168.7.89',
    [string]$User     = 'admin',
    [string]$Pass     = 'hanxing1302',
    [string]$Exe      = 'release\Reagent-Setup-0.6.7-x64.exe',
    [string]$InstallDir = 'D:\ReagentTest67',
    [string]$DataDir    = 'D:\ReagentTestData67',
    [string]$Port       = '8779'
)

$ErrorActionPreference = 'Continue'
$buildRoot = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path))
Set-Location $buildRoot
$Exe = (Resolve-Path $Exe).Path
$log = Join-Path $buildRoot 'tmp\remote-test.log'
New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null
function Log($m) { $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m; Write-Host $line; Add-Content -Path $log -Value $line -Encoding UTF8 }

Log "== 远程验收开始：$Computer  安装=$InstallDir 数据=$DataDir 端口=$Port"
Log "   安装包：$Exe ($([math]::Round((Get-Item $Exe).Length/1MB,1)) MB)"

# ---------- 1) 打通远程访问 ----------
$cShare = "\\$Computer\C$"
$dShare = "\\$Computer\D$"
Log '--- 1) 建立 SMB 连接'
cmd /c "net use $cShare /delete /y" 2>$null | Out-Null
cmd /c "net use $dShare /delete /y" 2>$null | Out-Null
$r1 = cmd /c "net use $cShare `"$Pass`" /user:$Computer\$User /persistent:no" 2>&1
$r2 = cmd /c "net use $dShare `"$Pass`" /user:$Computer\$User /persistent:no" 2>&1
if (-not (Test-Path $cShare)) {
    Log "FAIL 无法访问 $cShare ：$r1"
    Log '在远程机器上执行以下任一项后重跑：'
    Log '  a) 打开「文件和打印机共享」+ 允许管理共享'
    Log '  b) reg add HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System /v LocalAccountTokenFilterPolicy /t REG_DWORD /d 1 /f'
    Log '  c) Enable-PSRemoting -Force'
    exit 1
}
Log "OK 已连接 $cShare / $dShare"

function RunRemoteTask([string]$name, [string]$cmdline, [int]$timeoutSec = 600) {
    $tr = '"' + $cmdline + '"'
    cmd /c "schtasks /S $Computer /U $Computer\$User /P `"$Pass`" /Create /TN `"$name`" /TR $tr /SC ONCE /ST 23:59 /RL HIGHEST /F" 2>&1 | Out-Null
    cmd /c "schtasks /S $Computer /U $Computer\$User /P `"$Pass`" /Run /TN `"$name`"" 2>&1 | Out-Null
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 5
        $q = cmd /c "schtasks /S $Computer /U $Computer\$User /P `"$Pass`" /Query /TN `"$name`" /FO LIST /V" 2>&1
        $running = ($q | Select-String -Pattern 'Running|正在运行' -Quiet)
        if (-not $running) { break }
    }
    cmd /c "schtasks /S $Computer /U $Computer\$User /P `"$Pass`" /Delete /TN `"$name`" /F" 2>&1 | Out-Null
}

# ---------- 2) 复制安装包 ----------
Log '--- 2) 复制安装包到远程 C:\Temp'
New-Item -ItemType Directory -Force -Path "\\$Computer\C$\Temp" | Out-Null
$remoteExe = "\\$Computer\C$\Temp\$(Split-Path $Exe -Leaf)"
Copy-Item $Exe $remoteExe -Force
Log "OK $remoteExe"

# ---------- 3) 静默安装 ----------
Log '--- 3) 静默安装（远程计划任务执行）'
$installArgs = "/S /DATADIR=$DataDir /D=$InstallDir"
RunRemoteTask 'ReagentTestInstall' "C:\Temp\$(Split-Path $Exe -Leaf) $installArgs" 900
$launcher = "\\$Computer\D$\$(($InstallDir -split ':')[1].TrimStart('\'))\app\launcher.mjs"
if (Test-Path $launcher) { Log 'PASS 安装成功（launcher.mjs 存在）' }
else { Log 'FAIL 安装失败：未找到 app\launcher.mjs'; }

# ---------- 4) 自动签到计划任务是否注册 ----------
Log '--- 4) 检查自动签到计划任务'
foreach ($t in @('ReAgent-WorkBuddy-Signin', 'ReAgent-WorkBuddy-GrowthPoll')) {
    $q = cmd /c "schtasks /S $Computer /U $Computer\$User /P `"$Pass`" /Query /TN `"$t`"" 2>&1
    if ($LASTEXITCODE -eq 0) { Log "PASS 任务已注册：$t" } else { Log "FAIL 任务缺失：$t :: $q" }
}

# ---------- 5) 手动触发一次签到，看日志 ----------
Log '--- 5) 触发一次每日签到（未登录应静默 NO_AUTH）'
RunRemoteTask 'ReagentTestSigninRun' "cmd /c `"$InstallDir\bin\workbuddy-signin.cmd`" auto" 180
$signinLog = "\\$Computer\D$\$(($DataDir -split ':')[1].TrimStart('\'))\logs\signin.log"
if (Test-Path $signinLog) {
    Log 'PASS 已产生签到日志：'
    Get-Content $signinLog -Tail 2 | ForEach-Object { Log "   $_" }
} else {
    Log 'WARN 未找到 signin.log（未登录时 silent 模式可能不落盘，或权限问题）'
}

# ---------- 6) 卸载 ----------
Log '--- 6) 静默卸载'
RunRemoteTask 'ReagentTestUninstall' "$InstallDir\Uninstall.exe /S" 900
$gone = -not (Test-Path "\\$Computer\D$\$(($InstallDir -split ':')[1].TrimStart('\'))")
if ($gone) { Log 'PASS 卸载完成（安装目录已删除）' } else { Log 'FAIL 卸载后安装目录仍存在' }
if (Test-Path "\\$Computer\D$\$(($DataDir -split ':')[1].TrimStart('\'))") { Log 'PASS 用户数据目录保留' } else { Log 'FAIL 数据目录被删除' }

# ---------- 7) 清理 ----------
Log '--- 7) 清理'
Remove-Item $remoteExe -Force -ErrorAction SilentlyContinue
cmd /c "net use $cShare /delete /y" 2>$null | Out-Null
cmd /c "net use $dShare /delete /y" 2>$null | Out-Null
Log '== 远程验收结束（详见上方 PASS/FAIL）'
