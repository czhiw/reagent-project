# ReAgent 远程测试代理（文件队列模式）
# 放在远端机器上运行；本机通过 SMB 往 queue\ 里丢 .cmd，代理执行后把输出写到 out\
$ErrorActionPreference = 'Continue'

$base  = $PSScriptRoot
$queue = Join-Path $base 'queue'
$outd  = Join-Path $base 'out'
$done  = Join-Path $base 'done'
foreach ($d in @($queue, $outd, $done)) {
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
}

$alive = Join-Path $base 'agent.alive'

$enc936 = [System.Text.Encoding]::GetEncoding(936)
function WriteLog([string]$path, [string]$text) {
    [System.IO.File]::WriteAllText($path, $text, $enc936)
}
function AppendLog([string]$path, [string]$text) {
    [System.IO.File]::AppendAllText($path, $text, $enc936)
}

$host.ui.RawUI.WindowTitle = 'ReAgent Test Agent - do not close'

function Note($msg) {
    Write-Host ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg)
}

"started pid=$PID at $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') host=$env:COMPUTERNAME user=$env:USERNAME" |
    Set-Content -Path $alive -Encoding UTF8
Note "agent base: $base"
Note "watching: $queue"

while ($true) {
    (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | Set-Content -Path $alive -Encoding UTF8

    $jobs = @()
    try { $jobs = Get-ChildItem -Path $queue -Filter '*.cmd' -File -ErrorAction SilentlyContinue | Sort-Object Name } catch { }

    foreach ($j in $jobs) {
        $name = $j.BaseName
        $log  = Join-Path $outd ($name + '.log')
        Note "run $($j.Name)"

        WriteLog $log ("=== START {0} {1} ===`r`n" -f $j.Name, (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))

        $cmdline = 'chcp 936 >nul 2>&1 & call "' + $j.FullName + '" >> "' + $log + '" 2>&1'
        # 不能用 Start-Process -Wait：它会等待整个进程树，
        # 而作业常常会拉起常驻服务（node/python），那样代理会永久卡住。
        $p = Start-Process -FilePath $env:ComSpec -ArgumentList '/c', $cmdline -PassThru -WindowStyle Hidden
        $p.WaitForExit()
        $code = $p.ExitCode

        # 退出码单独写一个文件：日志可能仍被作业拉起的子进程占用
        $exitFile = Join-Path $outd ($name + '.exit')
        WriteLog $exitFile ("EXITCODE={0}" -f $code)
        AppendLog $log ("`r`n=== EXITCODE={0} ===`r`n" -f $code)
        Note "done $($j.Name) exit=$code"

        try { Move-Item -Path $j.FullName -Destination (Join-Path $done ($j.Name)) -Force } catch { }
    }

    Start-Sleep -Milliseconds 700
}
