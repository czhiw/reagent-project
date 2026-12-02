param(
    [Parameter(Mandatory = $true)][string]$Path,
    [int]$Tail = 0
)
$ErrorActionPreference = 'Continue'

if (-not (Test-Path -LiteralPath $Path)) {
    Write-Output "NO_FILE $Path"
    exit 0
}

function Read-Shared([string]$p) {
    $fs = [System.IO.File]::Open($p, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    try {
        $ms = New-Object System.IO.MemoryStream
        $fs.CopyTo($ms)
        return $ms.ToArray()
    } finally {
        $fs.Dispose()
    }
}

try {
    $bytes = Read-Shared $Path
} catch {
    Write-Output ("READ_ERR " + $_.Exception.Message)
    exit 0
}

Write-Output ("SIZE=" + $bytes.Length)

$s = [System.Text.Encoding]::UTF8.GetString($bytes)
$fffd = ([regex]::Matches($s, [string][char]0xFFFD)).Count
if ($fffd -gt 0) {
    Write-Output ("FAIL utf8_replacement_count=" + $fffd)
} else {
    Write-Output "PASS utf8_clean"
}

if ($Tail -gt 0) {
    Write-Output "--- tail ---"
    $text = $s -replace "`r`n", "`n"
    $all = $text -split "`n"
    $start = [Math]::Max(0, $all.Count - $Tail)
    for ($i = $start; $i -lt $all.Count; $i++) { Write-Output $all[$i] }
}
