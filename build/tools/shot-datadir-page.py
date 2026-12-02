"""抓图验证：安装向导里的「选择数据存放位置」页面"""
import os, subprocess, time
from ctypes import windll

EXE = r'D:\code\48reagent-for-window\release\Reagent-Setup-0.6.4-x64.exe'
OUT = r'D:\code\48reagent-for-window\build\tmp\datadir-page.png'

# 预置一个上次选择的值，验证会预填
subprocess.run(['powershell', '-NoProfile', '-Command',
                "New-Item -Path 'HKCU:\\Software\\Reagent' -Force | Out-Null; "
                "Set-ItemProperty -Path 'HKCU:\\Software\\Reagent' -Name DataDir -Value 'D:\\ReagentData64'"],
               capture_output=True)

proc = subprocess.Popen([EXE])
time.sleep(6)

# 用 SendKeys 走到数据目录页：欢迎 -> 组件 -> 安装目录 -> 数据目录
ps = ['powershell', '-NoProfile', '-Command']
for _ in range(3):
    subprocess.run(ps + ['Add-Type -AssemblyName System.Windows.Forms; '
                         '[System.Windows.Forms.SendKeys]::SendWait("{ENTER}")'],
                   capture_output=True)
    time.sleep(2)

time.sleep(1)
# 抓全屏
snap = r'''
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$b = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
$bmp.Save('%s', [System.Drawing.Imaging.ImageFormat]::Png)
''' % OUT
subprocess.run(ps + [snap], capture_output=True)
print('screenshot ->', OUT, os.path.isfile(OUT))

# 关掉安装程序（不实际安装）
subprocess.run(['taskkill', '/F', '/IM', os.path.basename(EXE)], capture_output=True)
time.sleep(1)
subprocess.run(['taskkill', '/F', '/IM', 'Un_A.exe'], capture_output=True)
subprocess.run(['powershell', '-NoProfile', '-Command',
                "Remove-Item 'HKCU:\\Software\\Reagent' -Recurse -ErrorAction SilentlyContinue"], capture_output=True)
