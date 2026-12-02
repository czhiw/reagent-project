param([string]$Action = 'diag')
# 远程诊断/安装执行器（纯 PowerShell，避免 cmd 引号与批处理竞态）
$ErrorActionPreference = 'Continue'
$log = Join-Path $PSScriptRoot 'out.txt'
function W($m) { Add-Content -LiteralPath $log -Value $((Get-Date -Format 'HH:mm:ss') + '  ' + $m) -Encoding UTF8 }

$LIVE = 'C:\Users\admin\AppData\Local\Programs\Reagent'
$PKG = 'C:\Users\admin\Desktop\ReAgentTestAgent\pkg\Reagent-Setup-0.6.10-x64.exe'
$MARK = Join-Path $env:TEMP 'reagent-install.log'

Set-Content -LiteralPath $log -Value ("=== $Action @ " + (Get-Date -Format 'HH:mm:ss') + " ===") -Encoding UTF8

switch ($Action) {
    'killinstaller' {
        Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'Reagent-Setup*' } | ForEach-Object {
            W ("kill installer pid=" + $_.ProcessId)
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
        exit 0
    }
    'killall' {
        $ka = Join-Path $LIVE 'bin\killall.cmd'
        W ("killall exists: " + (Test-Path $ka))
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $p = Start-Process -FilePath $env:ComSpec -ArgumentList '/c', ('"' + $ka + '" "' + $LIVE + '"') -PassThru -WindowStyle Hidden
        $p.WaitForExit()
        W ("killall exit=" + $p.ExitCode + " elapsed=" + [int]$sw.Elapsed.TotalSeconds + "s")
        exit 0
    }
    'install' {
        if (Test-Path $MARK) { Remove-Item $MARK -Force -ErrorAction SilentlyContinue }
        W '--- ensure service running (old instance) ---'
        $bg = Join-Path $LIVE 'bin\start-background.cmd'
        if (Test-Path $bg) {
            $q = Start-Process -FilePath $env:ComSpec -ArgumentList '/c', ('"' + $bg + '"') -PassThru -WindowStyle Hidden
            $q.WaitForExit()
        }
        Start-Sleep -Seconds 12
        $c = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
        W ('before: 8787 ' + $(if ($c) { 'BUSY pid=' + $c[0].OwningProcess } else { 'free' }))

        W '--- run installer over live dir ---'
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $p = Start-Process -FilePath $PKG -ArgumentList "/S", "/D=$LIVE" -PassThru
        $done = $p.WaitForExit(600000)
        W ('waited=' + [int]$sw.Elapsed.TotalSeconds + 's exited=' + $done)
        if (-not $done) {
            W 'TIMEOUT -> killing installer'
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        } else {
            W ('install_exit=' + $p.ExitCode)
        }
        W '--- markers ---'
        if (Test-Path $MARK) { Get-Content $MARK | ForEach-Object { W ('  ' + $_) } } else { W '  (no markers)' }
        W '--- registry ---'
        foreach ($n in @('InstallDir', 'Version', 'DataDir')) {
            W ("  $n = " + (Get-ItemProperty -Path 'HKCU:\Software\Reagent' -Name $n -ErrorAction SilentlyContinue).$n)
        }
        exit 0
    }
    'size' {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $items = Get-ChildItem -LiteralPath $LIVE -Recurse -File -ErrorAction SilentlyContinue
        W ('enumerated files=' + @($items).Count + ' in ' + [int]$sw.Elapsed.TotalSeconds + 's')
        $sw2 = [Diagnostics.Stopwatch]::StartNew()
        $sum = ($items | Measure-Object -Property Length -Sum).Sum
        W ('sum=' + [int]($sum/1MB) + 'MB in ' + [int]$sw2.Elapsed.TotalSeconds + 's')
        exit 0
    }
    'regtest' {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        New-Item -Path ('HKCU:\Software\Reagent') -Force | Out-Null
        Set-ItemProperty -Path ('HKCU:\Software\Reagent') -Name InstallDir -Value $LIVE
        Set-ItemProperty -Path ('HKCU:\Software\Reagent') -Name Version -Value '0.6.10'
        Set-ItemProperty -Path ('HKCU:\Software\Reagent') -Name DataDir -Value $env:LOCALAPPDATA
        [Environment]::SetEnvironmentVariable('REAGENT_WEB_DATA_DIR', ($env:LOCALAPPDATA + '\Reagent\data'), 'User')
        W ('regtest done in ' + [int]$sw.Elapsed.TotalSeconds + 's')
        exit 0
    }
    default { W 'unknown action'; exit 1 }
}
