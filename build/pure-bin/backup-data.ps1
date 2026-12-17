param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$Dest
)
# 备份数据目录为 zip：
#   - 包内固定顶层目录 data/（安装时「从备份恢复」按 data/web.db 查找）
#   - 先复制到临时目录再压缩，避免数据目录直接在盘根时路径拼接出问题
$ErrorActionPreference = 'Stop'
try {
    if (-not (Test-Path -LiteralPath $Source)) { Write-Output 'NO_SOURCE'; exit 2 }

    $tmp = Join-Path $env:TEMP ('reagent-bk-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    Copy-Item -LiteralPath $Source -Destination (Join-Path $tmp 'data') -Recurse -Force

    $destDir = Split-Path -Parent $Dest
    if ($destDir -and -not (Test-Path -LiteralPath $destDir)) {
        New-Item -ItemType Directory -Path $destDir -Force | Out-Null
    }
    if (Test-Path -LiteralPath $Dest) { Remove-Item -LiteralPath $Dest -Force }

    Compress-Archive -Path (Join-Path $tmp 'data') -DestinationPath $Dest -CompressionLevel Optimal
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue

    if (Test-Path -LiteralPath $Dest) {
        Write-Output ('OK size=' + (Get-Item -LiteralPath $Dest).Length)
        exit 0
    }
    Write-Output 'ERR archive not created'
    exit 1
} catch {
    Write-Output ('ERR ' + $_.Exception.Message)
    exit 1
}
