param([string]$Action = 'diag')
# 在远程机上做「覆盖安装」复现与诊断；结果写入 util\out.txt
$ErrorActionPreference = 'Continue'
$log = Join-Path $PSScriptRoot 'out.txt'
function W($m) { Add-Content -LiteralPath $log -Value $m -Encoding UTF8 }

$LIVE = 'C:\Users\admin\AppData\Local\Programs\Reagent'
$PKG = 'C:\Users\admin\Desktop\ReAgentTestAgent\pkg\Reagent-Setup-0.6.10-x64.exe'

Set-Content -LiteralPath $log -Value ("=== $Action @ " + (Get-Date -Format 'HH:mm:ss') + " ===") -Encoding UTF8

if ($Action -eq 'diag') {
    W '--- asyncio*.pyc under live py311 ---'
    Get-ChildItem -Path (Join-Path $LIVE 'runtime\py311') -Filter '*asyncio*' -Recurse -ErrorAction SilentlyContinue |
        ForEach-Object { W ($_.FullName + '  ' + $_.Length) }

    W '--- registry ---'
    foreach ($n in @('InstallDir', 'Version', 'DataDir')) {
        $v = (Get-ItemProperty -Path 'HKCU:\Software\Reagent' -Name $n -ErrorAction SilentlyContinue).$n
        W ("$n = $v")
    }
    W ('env REAGENT_WEB_DATA_DIR = ' + [Environment]::GetEnvironmentVariable('REAGENT_WEB_DATA_DIR', 'User'))

    W '--- processes from live dir ---'
    Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like "$LIVE\*" } |
        ForEach-Object { W ("pid=$($_.ProcessId) $($_.Name) :: $($_.CommandLine)") }

    W '--- listening 8787 ---'
    $c = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
    if ($c) { foreach ($x in $c) { W ("8787 pid=" + $x.OwningProcess) } } else { W '8787 not listening' }

    W '--- install dir top ---'
    Get-ChildItem -LiteralPath $LIVE -ErrorAction SilentlyContinue | Select-Object -First 12 |
        ForEach-Object { W $_.Name }
    exit 0
}

if ($Action -eq 'repro') {
    W '--- ensure live service running ---'
    $startBg = Join-Path $LIVE 'bin\start-background.cmd'
    if (Test-Path $startBg) { & cmd /c "`"$startBg`"" | Out-Null }
    Start-Sleep -Seconds 12
    $c = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
    W ('before install: 8787 ' + $(if ($c) { 'BUSY pid=' + $c[0].OwningProcess } else { 'free' }))

    W '--- asyncio*.pyc before ---'
    Get-ChildItem -Path (Join-Path $LIVE 'runtime\py311') -Filter '*asyncio*' -Recurse -ErrorAction SilentlyContinue |
        ForEach-Object { W $_.FullName }

    W '--- run installer over live dir (silent) ---'
    $p = Start-Process -FilePath $PKG -ArgumentList "/S", "/D=$LIVE" -Wait -PassThru
    W ('install_exit=' + $p.ExitCode)
    Start-Sleep -Seconds 5

    W '--- asyncio*.pyc after ---'
    Get-ChildItem -Path (Join-Path $LIVE 'runtime\py311') -Filter '*asyncio*' -Recurse -ErrorAction SilentlyContinue |
        ForEach-Object { W $_.FullName }

    W '--- .reagent-old leftovers ---'
    $old = Get-ChildItem -Path $LIVE -Filter '*.reagent-old' -Recurse -ErrorAction SilentlyContinue
    W ('count=' + (@($old).Count))
    foreach ($o in @($old)) { W $o.FullName }

    W '--- registry after ---'
    foreach ($n in @('InstallDir', 'Version', 'DataDir')) {
        $v = (Get-ItemProperty -Path 'HKCU:\Software\Reagent' -Name $n -ErrorAction SilentlyContinue).$n
        W ("$n = $v")
    }
    exit 0
}

W 'unknown action'
exit 1
