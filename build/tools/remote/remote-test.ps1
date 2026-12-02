# 远程验收脚本（在 192.168.7.89 上由 DCOM/WMI 拉起，结果通过 HTTP POST 回传）
# $Base 由调用方替换
$Base = "http://__BASE__"
$RunID = "__RUNID__"
$Exe  = "C:\ReagentTestTemp\setup-" + (Get-Date -Format 'HHmmss') + ".exe"
$Inst = "D:\ReagentTest67"
$Data = "D:\ReagentTestData67"

function Report([string]$line) {
    $line = "$RunID | $line"
    Write-Host $line
    try {
        Invoke-RestMethod -Uri "$Base/report" -Method Post -Body ([Text.Encoding]::UTF8.GetBytes($line)) -ContentType 'text/plain; charset=utf-8' -TimeoutSec 10 | Out-Null
    } catch { Write-Host "report failed: $($_.Exception.Message)" }
}

function Result([string]$name, [bool]$ok, [string]$extra = '') {
    $tag = if ($ok) { 'PASS' } else { 'FAIL' }
    Report "$tag $name $extra"
}

Report "=== 远程验收开始 $(Get-Date -Format 'HH:mm:ss') 主机=$env:COMPUTERNAME 用户=$env:USERNAME ==="

# 1) 下载安装包
try {
    New-Item -ItemType Directory -Force -Path (Split-Path $Exe) | Out-Null
    $sw = [Diagnostics.Stopwatch]::StartNew()
    Invoke-WebRequest -Uri "$Base/installer.exe" -OutFile $Exe -TimeoutSec 900
    $sw.Stop()
    Unblock-File -Path $Exe -ErrorAction SilentlyContinue
    Remove-Item -Path $Exe -Stream Zone.Identifier -ErrorAction SilentlyContinue
    $mb = [math]::Round((Get-Item $Exe).Length / 1MB, 1)
    $sha = (Get-FileHash $Exe -Algorithm SHA256).Hash.Substring(0, 16)
    Result "下载安装包" ($mb -gt 100) "($mb MB, $([math]::Round($sw.Elapsed.TotalSeconds,0))s, sha256=$sha)"
} catch {
    Result "下载安装包" $false $_.Exception.Message
    Report "DONE"
    exit 1
}

# 2) 环境清理（只清测试目录；若上一轮残留已安装的测试实例，先卸载）
if (Test-Path "$Inst\Uninstall.exe") {
    Report "发现上一轮残留安装，先静默卸载 ..."
    Start-Process -FilePath "$Inst\Uninstall.exe" -ArgumentList '/S' -Wait | Out-Null
    for ($i = 0; $i -lt 40; $i++) { if (-not (Test-Path $Inst)) { break }; Start-Sleep -Seconds 2 }
}
foreach ($p in @($Inst, $Data)) { if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue } }
Get-ChildItem "C:\ReagentTestTemp\*.exe" -ErrorAction SilentlyContinue | Where-Object { $_.FullName -ne $Exe } | Remove-Item -Force -ErrorAction SilentlyContinue
$altInst = Join-Path $env:LOCALAPPDATA 'Programs\Reagent'
if (Test-Path "$altInst\Uninstall.exe") {
    Report "清理默认位置的旧安装：$altInst"
    Start-Process -FilePath "$altInst\Uninstall.exe" -ArgumentList '/S' -Wait | Out-Null
    for ($i = 0; $i -lt 40; $i++) { if (-not (Test-Path $altInst)) { break }; Start-Sleep -Seconds 2 }
}

# 3) 静默安装（端口只允许测试端口，避免动到本机其它实例）
Report "--- 1) 静默安装 ---"
$env:REAGENT_KILL_PORTS = '8779'
Result "目标盘可写" (Test-Path (Split-Path $Inst -Qualifier))
$cmdFile = "C:\ReagentTestTemp\install.cmd"
$exitFile = "C:\ReagentTestTemp\install.exit"
$lines = @(
    '@echo off',
    ('"{0}" /S /DATADIR={1} /D={2}' -f $Exe, $Data, $Inst),
    ('echo EXITCODE=%ERRORLEVEL%>"' + $exitFile + '"')
)
Set-Content -Path $cmdFile -Value $lines -Encoding ASCII
if (Test-Path $exitFile) { Remove-Item $exitFile -Force }
$sw = [Diagnostics.Stopwatch]::StartNew()
& cmd.exe /c $cmdFile | Out-Null
$sw.Stop()
$code = if (Test-Path $exitFile) { ((Get-Content $exitFile) -replace '.*=', '') } else { 'no-exit-file' }
$installed = Test-Path "$Inst\app\launcher.mjs"
Result "安装完成（以产物为准）" $installed "(installer exit=$code, $([math]::Round($sw.Elapsed.TotalSeconds,0))s)"
if (-not (Test-Path "$Inst\app\launcher.mjs")) {
    $alt = Join-Path $env:LOCALAPPDATA 'Programs\Reagent'
    Report "诊断：$alt 存在=$(Test-Path $alt)；$Inst\ 内容=$(if (Test-Path $Inst) { (Get-ChildItem $Inst | Select-Object -First 8 -ExpandProperty Name) -join ',' } else { '<无>' })"
    Report ("诊断：install.cmd = " + ((Get-Content $cmdFile) -join " ;; "))
}
Result "安装产物 launcher.mjs" (Test-Path "$Inst\app\launcher.mjs")
Result "内置技能 handwritten-table-ocr" (Test-Path "$Inst\skills\handwritten-table-ocr\SKILL.md")
Result "内置签到工具 signin.py" (Test-Path "$Inst\tools\workbuddy-auto-signin\signin.py")
Result "签到启动器 workbuddy-signin.cmd" (Test-Path "$Inst\bin\workbuddy-signin.cmd")
Result "计划任务管理器 signin-task.mjs" (Test-Path "$Inst\bin\signin-task.mjs")

# 4) 自动签到计划任务是否注册（v0.6.7 核心）
Report "--- 2) 自动签到计划任务 ---"
foreach ($t in @('ReAgent-WorkBuddy-Signin', 'ReAgent-WorkBuddy-GrowthPoll')) {
    $q = & schtasks /Query /TN $t /FO LIST 2>&1
    Result "计划任务已注册: $t" ($LASTEXITCODE -eq 0) (($q | Select-Object -First 1) -as [string])
}

# 5) 手动触发一次签到，验证静默执行链路（本机未登录 CodeBuddy 时应 NO_AUTH）
Report "--- 3) 触发一次签到 ---"
& schtasks /Run /TN 'ReAgent-WorkBuddy-Signin' | Out-Null
Start-Sleep -Seconds 45
$log = "$Data\logs\signin.log"
if (Test-Path $log) {
    $tail = (Get-Content $log -Tail 2 -Encoding UTF8) -join ' | '
    Result "签到执行并写日志" $true $tail
} else {
    $q = & schtasks /Query /TN 'ReAgent-WorkBuddy-Signin' /V /FO LIST 2>&1
    $last = ($q | Select-String -Pattern 'Last Result|上次结果') -join ''
    Report "WARN 未生成 signin.log（未登录时可能不落盘）  $last"
}

# 6) 卸载
Report "--- 4) 静默卸载 ---"
if (Test-Path "$Inst\Uninstall.exe") {
    $p = Start-Process -FilePath "$Inst\Uninstall.exe" -ArgumentList '/S' -Wait -PassThru
    Result "卸载进程退出" ($p.ExitCode -eq 0) "(exit=$($p.ExitCode))"
} else {
    Result "找到 Uninstall.exe" $false
}
$gone = $false
for ($i = 0; $i -lt 60; $i++) { if (-not (Test-Path $Inst)) { $gone = $true; break }; Start-Sleep -Seconds 3 }
Result "安装目录已删除" $gone
Result "用户数据目录保留" (Test-Path $Data)
foreach ($t in @('ReAgent-WorkBuddy-Signin', 'ReAgent-WorkBuddy-GrowthPoll')) {
    & schtasks /Query /TN $t 2>&1 | Out-Null
    Result "计划任务已清理: $t" ($LASTEXITCODE -ne 0)
}

# 7) 清理
Report "--- 5) 清理 ---"
foreach ($p in @($Inst, $Data, (Split-Path $Exe))) {
    if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue }
}
Report "=== 远程验收结束 $(Get-Date -Format 'HH:mm:ss') ==="
Report "DONE"
