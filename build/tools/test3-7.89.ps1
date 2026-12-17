$ErrorActionPreference = 'Continue'
$log = 'D:\ReagentTestTemp\v0120-test3.log'
function L($m) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m
    Add-Content -Path $log -Value $line -Encoding UTF8
}
$inst   = "$env:LOCALAPPDATA\Programs\Reagent"
$data   = "$env:LOCALAPPDATA\Reagent\data"
$node    = "$inst\runtime\node\node.exe"
$setupPure = 'D:\ReagentTestTemp\Reagent-Pure-Setup-0.12.0-x64.exe'
$setupFull = 'D:\ReagentTestTemp\Reagent-Pure-Setup-0.12.0-x64.exe'
$setupFull = 'D:\ReagentTestTemp\Reagent-Setup-0.12.0-x64.exe'

function Health {
    if (-not (Test-Path "$inst\runtime\node\node.exe")) { return 'no-node' }
    $out = & "$inst\runtime\node\node.exe" 'D:\ReagentTestTemp\healthz.mjs' 8787 2>&1
    return ($out | Out-String).Trim()
}
function Ports {
    $o = & cmd /c 'netstat -ano -p TCP | findstr ":8787 :8001 :8799"'
    return (($o | Select-String LISTENING) -join ' ; ')
}
function WaitExit($exe, $argline, $timeoutSec) {
    $p = Start-Process -FilePath $exe -ArgumentList $argline -PassThru
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Process -Id $p.Id -ErrorAction SilentlyContinue) -and ((Get-Date) -lt $deadline)) { Start-Sleep -Seconds 5 }
    return (Test-Path $exe) -and (-not (Get-Process -Id $p.Id -ErrorAction SilentlyContinue))
}

Set-Content -Path $log -Value ("=== v0.12.0 重建版 / 无模型变体 7.89 复验 " + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + " ===") -Encoding UTF8

# ---------------- 0) 先卸载已装完整版，释放 Reagent 身份 ----------------
L "--- 0) 卸载机器上已装的 Reagent（静默，备份模式） ---"
if (Test-Path "$inst\Uninstall.exe") {
    $u = Start-Process -FilePath "$inst\Uninstall.exe" -ArgumentList '/S' -PassThru
    Start-Sleep -Seconds 15
    for ($i = 0; $i -lt 40; $i++) {
        if (-not (Test-Path $inst)) { break }
        Start-Sleep -Seconds 8
    }
    L "卸载后安装目录已删除: $(-not (Test-Path $inst))"
} else { L "没有已装实例" }
& cmd /c 'reg query "HKCU\Software\Reagent"' 2>$null | Out-Null
L "卸载后 HKCU\Software\Reagent 存在: $($LASTEXITCODE -eq 0)"

# ---------------- 1) 安装无模型变体（默认目录/默认数据目录） ----------------
L "--- 1) 安装 Reagent-Pure-Setup-0.12.0-x64.exe /S ---"
$sw = [Diagnostics.Stopwatch]::StartNew()
WaitExit $setupPure '/S' 1800 | Out-Null
$sw.Stop()
L "安装完成，耗时 $([math]::Round($sw.Elapsed.TotalSeconds,0))s ; 安装目录存在: $(Test-Path $inst)"

L "app 版本: $((Get-Content "$inst\app\package.json" -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json).version)"
$exists = @{}
foreach ($x in @('codebuddy', 'runtime\py311', 'bin\frpc.exe', 'bin\tunnel.mjs', 'bin\update-agent.mjs', 'bin\onboard.mjs', 'bin\model-platform.mjs', 'client\ReAgent.exe', 'runtime\node\node.exe', 'runtime\jre\bin\java.exe', 'runtime\git\cmd\git.exe', 'runtime\python\python.exe')) {
    $exists[$x] = Test-Path (Join-Path $inst $x)
}
L ("组件: " + (($exists.Keys | Sort-Object | ForEach-Object { "$_=" + $exists[$_] }) -join ' '))

$reg = & cmd /c 'reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Reagent" /v DisplayName'
L ("卸载项 DisplayName: " + (($reg | Select-String 'DisplayName') -join ''))
$reg2 = & cmd /c 'reg query "HKCU\Software\Reagent" /v Version'
L ("注册表 Version: " + (($reg2 | Select-String 'Version') -join ''))

$idx = Get-Content "$inst\app\dist\client\index.html" -Raw -ErrorAction SilentlyContinue
L ("引导页: 含'模型自动配置'=$($idx -match '模型自动配置') 含'配置模型接入'=$($idx -match '配置模型接入') 含'模型接入使用条款'=$($idx -match '模型接入使用条款') 含'管理员账号'=$($idx -match '管理员账号') 含'软件授权'=$($idx -match '软件授权') 含'pure/纯净'=$($idx -match '纯净|Pure')")
$rd = Get-Content "$inst\README.txt" -Raw -ErrorAction SilentlyContinue
L ("README: 含'8001'=$($rd -match '8001') 含'codebuddy'=$($rd -match 'codebuddy') 含'模型管理面板'=$($rd -match '模型管理面板') 含'纯净'=$($rd -match '纯净')")

$menu = @(Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Reagent" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
L ("开始菜单(Reagent): " + ($menu -join ' | '))

# ---------------- 2) 启动服务 ----------------
L "--- 2) 启动服务（start.vbs） ---"
Start-Process -FilePath "$env:WINDIR\System32\wscript.exe" -ArgumentList '//nologo', "$inst\bin\start.vbs"
$h = ''
for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep -Seconds 10
    $h = Health
    if ($h -match '^HTTP 200') { break }
}
L "healthz: $h"
L "端口: $(Ports)"
L "数据目录 web.db: $(Test-Path "$data\web.db")"

# ---------------- 3) 卸载无模型变体 ----------------
L "--- 3) 卸载无模型变体（静默） ---"
$u2 = Start-Process -FilePath "$inst\Uninstall.exe" -ArgumentList '/S' -PassThru
Start-Sleep -Seconds 15
for ($i = 0; $i -lt 40; $i++) {
    if (-not (Test-Path $inst)) { break }
    Start-Sleep -Seconds 8
}
L "卸载后安装目录已删除: $(-not (Test-Path $inst))"
& cmd /c 'reg query "HKCU\Software\Reagent"' 2>$null | Out-Null
L "卸载后 HKCU\Software\Reagent 存在: $($LASTEXITCODE -eq 0)"
L "端口: $(Ports)"

# ---------------- 4) 安装新完整版 0.12.0 ----------------
L "--- 4) 安装 Reagent-Setup-0.12.0-x64.exe /S（完整版） ---"
$sw = [Diagnostics.Stopwatch]::StartNew()
WaitExit $setupFull '/S' 2400 | Out-Null
$sw.Stop()
L "完整版安装完成，耗时 $([math]::Round($sw.Elapsed.TotalSeconds,0))s ; 安装目录存在: $(Test-Path $inst)"
L "app 版本: $((Get-Content "$inst\app\package.json" -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json).version)"
L ("完整版组件: frpc=$(Test-Path "$inst\bin\frpc.exe") tunnel=$(Test-Path "$inst\bin\tunnel.mjs") update=$(Test-Path "$inst\bin\update-agent.mjs") codebuddy=$(Test-Path "$inst\codebuddy\run.py") py311=$(Test-Path "$inst\runtime\py311\python.exe")")
$idx2 = Get-Content "$inst\app\dist\client\index.html" -Raw -ErrorAction SilentlyContinue
L ("完整版引导页: 含'模型自动配置'=$($idx2 -match '模型自动配置')")

Start-Process -FilePath "$env:WINDIR\System32\wscript.exe" -ArgumentList '//nologo', "$inst\bin\start.vbs"
$h2 = ''
for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep -Seconds 10
    $h2 = Health
    if ($h2 -match '^HTTP 200') { break }
}
L "完整版 healthz: $h2"
L "端口: $(Ports)"
L "DONE"
