param(
    [Parameter(Mandatory = $true)][string]$OutFile
)
# 把「已安装的 start.vbs」改成不启动服务、不弹窗、把弹窗文本写到文件的版本，
# 目的：在真机上验证 Tail() / ResolveDataDir() 的实际行为（这正是乱码 bug 的位置）。
$ErrorActionPreference = 'Continue'
$bs = [char]92
$src = "C:${bs}ReagentTest610${bs}bin${bs}start.vbs"
$dst = "C:${bs}ReagentTest610${bs}bin${bs}start-probe.vbs"

if (-not (Test-Path -LiteralPath $src)) { Write-Output "NO_SRC $src"; exit 1 }

$txt = [System.IO.File]::ReadAllText($src, [System.Text.Encoding]::Unicode)

$txt = $txt.Replace('sh.Run "cmd /c """ & bgCmd & """", 0, False', 'rem probe: no start')
$txt = $txt.Replace('If WaitForServer(url & "/api/healthz", 120) Then', 'If False Then')
$txt = $txt.Replace('MsgBox msg, vbExclamation, "Reagent 启动失败"', 'DumpToFile msg')
$txt = $txt.Replace('sh.Run "explorer.exe """ & dataDir & """', 'rem probe: no explorer')

$dump = @"

Sub DumpToFile(t)
    Dim st
    Set st = CreateObject("ADODB.Stream")
    st.Type = 2
    st.Charset = "utf-8"
    st.Open
    st.WriteText t
    st.SaveToFile "$OutFile", 2
    st.Close
End Sub
"@

$txt = $txt.TrimEnd() + "`r`n" + $dump
[System.IO.File]::WriteAllText($dst, $txt, [System.Text.Encoding]::Unicode)

Write-Output "probe written: $dst"
Write-Output "out will be: $OutFile"
