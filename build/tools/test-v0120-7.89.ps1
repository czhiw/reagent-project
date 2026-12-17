$ErrorActionPreference = 'Continue'
$log = 'D:\ReagentTestTemp\v0120-test.log'
function L($m) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m
    Add-Content -Path $log -Value $line -Encoding UTF8
}
function CurlCode($url) {
    $out = & cmd /c "curl.exe -k -s -o NUL -w `"%{http_code}`" $url"
    return ($out | Out-String).Trim()
}
function PortIsOpen($port) {
    $o = & cmd /c "netstat -ano -p TCP | findstr "":$port """
    return [bool]($o | Select-String LISTENING)
}

Set-Content -Path $log -Value ("=== v0.12.0 / pure 0.1.0 7.89 验收 " + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + " ===") -Encoding UTF8

$fullDir  = "$env:LOCALAPPDATA\Programs\Reagent"
$fullData = "$env:LOCALAPPDATA\Reagent\data"
$pureDir  = 'D:\ReagentPure79'
$pureData = 'D:\ReagentPureData79'
$setupFull = 'D:\ReagentTestTemp\Reagent-Setup-0.12.0-x64.exe'
$setupPure = 'D:\ReagentTestTemp\Reagent-Pure-Setup-0.1.0-x64.exe'

L "--- 0) 基线 ---"
$v0 = (Get-Content "$fullDir\app\package.json" -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json).version
L "已安装完整版 app 版本: $v0"
L "8787 监听: $(PortIsOpen 8787) ; 8001: $(PortIsOpen 8001) ; 8799: $(PortIsOpen 8799)"
$dbBefore = "$fullData\web.db"
$modelsBefore = -1
if (Test-Path $dbBefore) {
    Copy-Item $dbBefore 'D:\ReagentTestTemp\web.before.db' -Force
    $modelsBefore = (Get-Item $dbBefore).Length
    L "web.db 大小(基线): $($modelsBefore)"
}

# ---------------------------------------------------------------- Phase A
L "=== A) 完整版 0.11.1 -> 0.12.0 静默覆盖安装 ==="
$sw = [Diagnostics.Stopwatch]::StartNew()
$p = Start-Process -FilePath $setupFull -ArgumentList '/S' -PassThru
while (Get-Process -Id $p.Id -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 5 }
$sw.Stop()
L "安装退出码: $($p.ExitCode) 耗时: $([math]::Round($sw.Elapsed.TotalSeconds,0))s"

$v1 = (Get-Content "$fullDir\app\package.json" -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json).version
L "app 版本: $v1  $(if ($v1 -eq '1.0.2') {'PASS'} else {'FAIL'})"

L "bin\frpc.exe: $(Test-Path "$fullDir\bin\frpc.exe") ; tunnel.mjs: $(Test-Path "$fullDir\bin\tunnel.mjs") ; update-agent.mjs: $(Test-Path "$fullDir\bin\update-agent.mjs") ; codebuddy: $(Test-Path "$fullDir\codebuddy") ; py311: $(Test-Path "$fullDir\runtime\py311") ; client: $(Test-Path "$fullDir\client\ReAgent.exe")"
$mp = Get-Content "$fullDir\bin\model-platform.mjs" -Raw -ErrorAction SilentlyContinue
L "model-platform 已含防护补丁(NON_CHAT_NAME): $($mp -match 'NON_CHAT_NAME') ; 只认同名平台: $($mp -match 'foreign')"

Start-Sleep -Seconds 25
foreach ($i in 1..12) {
    $c = CurlCode 'https://127.0.0.1:8787/api/healthz'
    if ($c -eq '200') { break }
    Start-Sleep -Seconds 10
}
L "8787 healthz: $c ; 8001: $(PortIsOpen 8001) ; 8799: $(PortIsOpen 8799)"
L "web.db 大小(安装后): $((Get-Item $dbBefore -ErrorAction SilentlyContinue).Length)"
if (Test-Path "$fullData\start.log") { L "start.log 末尾: $((Get-Content "$fullData\start.log" -Tail 3) -join ' | ')" }
$webDb = Get-Content "$fullData\web.log" -Tail 5 -ErrorAction SilentlyContinue
L "web.log 末尾: $(($webDb -join ' | ').Substring(0, [Math]::Min(300, ($webDb -join ' | ').Length)))"

# 停掉完整版服务，为纯净版腾出 8787
L "--- 停完整版服务 ---"
& cmd /c "`"$fullDir\bin\server-stop.cmd`"" | Out-Null
Start-Sleep -Seconds 5
L "8787 监听(停后): $(PortIsOpen 8787)"

# 判定 0.12.0 结论
$passFull = ($v1 -eq '1.0.2') -and (Test-Path "$fullDir\bin\frpc.exe") -and ($mp -match 'NON_CHAT_NAME') -and ($c -eq '200')
L "A 结论: $(if ($passFull) {'PASS'} else {'FAIL'})"

# ---------------------------------------------------------------- Phase B
L "=== B) 纯净版 0.1.0 静默安装（独立目录/独立数据目录） ==="
$sw = [Diagnostics.Stopwatch]::StartNew()
$p2 = Start-Process -FilePath $setupPure -ArgumentList "/S /DATADIR=$pureData /D=$pureDir" -PassThru
while (Get-Process -Id $p2.Id -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 5 }
$sw.Stop()
L "纯净版安装退出码: $($p2.ExitCode) 耗时: $([math]::Round($sw.Elapsed.TotalSeconds,0))s"

L "安装目录存在: $(Test-Path $pureDir) ; app\launcher.mjs: $(Test-Path "$pureDir\app\launcher.mjs") ; 客户端: $(Test-Path "$pureDir\client\ReAgent.exe")"
L "runtime: node=$(Test-Path "$pureDir\runtime\node\node.exe") jre=$(Test-Path "$pureDir\runtime\jre\bin\java.exe") git=$(Test-Path "$pureDir\runtime\git\cmd\git.exe") python=$(Test-Path "$pureDir\runtime\python\python.exe") pi=$(Test-Path "$pureDir\runtime\pi\node_modules\@earendil-works\pi-coding-agent\package.json")"
L "skills: $(@(Get-ChildItem "$pureDir\skills" -Directory -ErrorAction SilentlyContinue).Count) 个 ; tools\workbuddy-auto-signin: $(Test-Path "$pureDir\tools\workbuddy-auto-signin\signin.py")"

$bad = @()
foreach ($x in @("$pureDir\codebuddy", "$pureDir\runtime\py311", "$pureDir\bin\frpc.exe", "$pureDir\bin\tunnel.mjs", "$pureDir\bin\update-agent.mjs", "$pureDir\bin\update-pubkey.pem", "$pureDir\bin\gateway-url.txt", "$pureDir\bin\gateway-enroll.txt", "$pureDir\bin\codebuddy-stop.cmd")) {
    if (Test-Path $x) { $bad += $x }
}
L "纯净版不应存在的项: $(if ($bad.Count -eq 0) {'PASS 全部不存在'} else {'FAIL ' + ($bad -join ', ')})"
$regRoot = & cmd /c "reg query `"HKCU\Software\ReagentPure`""
L "注册表 HKCU\Software\ReagentPure: $(if ($LASTEXITCODE -eq 0) {'存在'} else {'缺失'})"
$regFull = & cmd /c "reg query `"HKCU\Software\Reagent`" /v Version"
L "完整版注册表 Version: $(($regFull | Select-String 'Version') -join '')"

Start-Sleep -Seconds 20
$c2 = ''
foreach ($i in 1..12) {
    $c2 = CurlCode 'https://127.0.0.1:8787/api/healthz'
    if ($c2 -eq '200') { break }
    Start-Sleep -Seconds 10
}
L "纯净版 8787 healthz: $c2 ; 8001: $(PortIsOpen 8001) ; 8799: $(PortIsOpen 8799)"
L "纯净版数据目录 web.db: $(Test-Path "$pureData\web.db") ; 大小: $((Get-Item "$pureData\web.db" -ErrorAction SilentlyContinue).Length)"
if (Test-Path "$pureData\web.log") { L "纯净版 web.log 末尾: $(((Get-Content "$pureData\web.log" -Tail 4) -join ' | '))" }

# 纯净版 web.db 里的模型条数（sql.js 未运行时会落盘；用 node 的 sqlite 读不方便，这里用 strings 粗略统计 model 表行数意义不大，改为查 API 未登录 401）
L "纯净版 API 未登录探测: $(CurlCode 'https://127.0.0.1:8787/api/settings/agent/models')"

# 卸载纯净版
L "=== C) 卸载纯净版 ==="
if (Test-Path "$pureDir\Uninstall.exe") {
    $pu = Start-Process -FilePath "$pureDir\Uninstall.exe" -ArgumentList '/S' -PassThru
    while (Get-Process -Id $pu.Id -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 3 }
    L "卸载退出码: $($pu.ExitCode)"
} else { L "FAIL 找不到 Uninstall.exe" }
Start-Sleep -Seconds 5
& cmd /c 'reg query "HKCU\Software\ReagentPure"' 2>$null | Out-Null
$regPureAfter = ($LASTEXITCODE -eq 0)
L "卸载后安装目录存在: $(Test-Path $pureDir) ; 数据目录保留: $(Test-Path $pureData) ; 注册表存在: $regPureAfter"

# 恢复完整版服务
L "=== D) 恢复完整版 0.12.0 服务 ==="
& cmd /c "`"$fullDir\bin\start-background.cmd`"" | Out-Null
Start-Sleep -Seconds 25
$c3 = ''
foreach ($i in 1..12) {
    $c3 = CurlCode 'https://127.0.0.1:8787/api/healthz'
    if ($c3 -eq '200') { break }
    Start-Sleep -Seconds 10
}
L "完整版 8787 healthz: $c3"

$passPure = (Test-Path "$pureDir" -ErrorAction SilentlyContinue) -eq $false -and $c3 -eq '200' -and $bad.Count -eq 0 -and $c2 -eq '200'
L "=== 总结: A(完整版 0.12.0)=$(if ($passFull) {'PASS'} else {'FAIL'})  B/C(纯净版 0.1.0)=$(if ($passPure) {'PASS'} else {'FAIL'}) ==="
L "DONE"
