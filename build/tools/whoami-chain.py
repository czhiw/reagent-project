"""找出当前进程的完整祖先链（避免测试时误杀自己）"""
import subprocess

ps = r'''
$p = Get-CimInstance Win32_Process -Filter "ProcessId=29976"
$guard = 0
while ($p -and $guard -lt 12) {
  Write-Output ("{0}`t{1}`t{2}" -f $p.ProcessId, $p.Name, $p.ExecutablePath)
  if (-not $p.ParentProcessId) { break }
  $p = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $p.ParentProcessId) -ErrorAction SilentlyContinue
  $guard++
}
'''
r = subprocess.run(['powershell', '-NoProfile', '-Command', ps],
                   capture_output=True, text=True, encoding='gbk', errors='replace')
print('---- 祖先链 ----')
print((r.stdout or '').strip()[:1500])
print('---- stderr ----')
print((r.stderr or '').strip()[:300])
