# ============================================================================
#  Reagent Windows 安装包 —— 一键重建脚本
#  用法: powershell -ExecutionPolicy Bypass -File build\build-installer.ps1
#        可选参数: -Version 0.1.0   -SkipDownload
# ============================================================================
param(
    [string]$Version = "0.12.0",
    [switch]$SkipDownload
)

$ErrorActionPreference = "Stop"
$OutputEncoding = [Console]::OutputEncoding = [Text.Encoding]::UTF8
$TarExe = Join-Path (Join-Path $env:SystemRoot 'System32') 'tar.exe'   # 注意：不要用 PATH 里的 Git tar

$RepoRoot  = Split-Path -Parent $PSScriptRoot
$BuildDir  = Join-Path $RepoRoot "build"
$TmpDir    = Join-Path $BuildDir "tmp"
$ToolsDir  = Join-Path $BuildDir "tools"
$StageDir  = Join-Path $BuildDir "stage"
$OutDir    = Join-Path $BuildDir "out"
$RelDir    = Join-Path $RepoRoot "release"
$SourceZip = Join-Path $RepoRoot "reagent-1.0.002-windows-x64.zip"

$NodeVersion = "24.21.0"
$JreZip      = "OpenJDK21U-jre_x64_windows_hotspot_21.0.13.1_2.zip"
$JreDir      = "jdk-21.0.13.1+2-jre"
$PiVersion   = "1.6.1"   # 1.6.x 删除了 --mcp/--workflow，由 bin\pi-shim.mjs 做兼容垫片
$Makensis    = Join-Path $ToolsDir "nsis-src\electron-builder-binaries-nsis-3.0.5.0\nsis\makensis.exe"

function Write-Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "    OK  $msg" -ForegroundColor Green }

function Get-File($url, $dest) {
    if ((Test-Path $dest) -and ((Get-Item $dest).Length -gt 1024)) { Write-Ok "cached $([IO.Path]::GetFileName($dest))"; return }
    Write-Host "    download $url"
    # 本机可能无法校验证书吊销列表，使用 --ssl-no-revoke
    & curl.exe --ssl-no-revoke -L --retry 3 --retry-all-errors -o $dest $url
    if ($LASTEXITCODE -ne 0) { throw "下载失败: $url" }
    Write-Ok "$([IO.Path]::GetFileName($dest)) $([math]::Round((Get-Item $dest).Length/1MB,1)) MB"
}

foreach ($d in @($TmpDir, $ToolsDir, $StageDir, $OutDir, $RelDir)) {
    New-Item -ItemType Directory -Force -Path $d | Out-Null
}

# ---------------------------------------------------------------- 1. 应用源码
# 结束上一次构建残留的运行时进程（否则 stage 里的 exe/.pyc 被占用，复制/剔除都会失败）
Get-CimInstance Win32_Process -Filter "Name='node.exe' OR Name='python.exe' OR Name='java.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($StageDir, [StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object { Write-Host "    结束残留进程 $($_.ProcessId) $($_.Name)"; Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Write-Step "解压应用分发包"
$AppSrc = Join-Path $BuildDir "app\reagent"
if (-not (Test-Path $SourceZip)) { throw "找不到 $SourceZip" }
$marker = Join-Path $BuildDir "app\.source.txt"
$zipStamp = (Split-Path -Leaf $SourceZip) + '|' + (Get-Item $SourceZip).Length + '|' + (Get-Item $SourceZip).LastWriteTimeUtc.ToString('o')
$oldStamp = if (Test-Path $marker) { (Get-Content $marker -Raw).Trim() } else { "" }
if (-not (Test-Path (Join-Path $AppSrc "dist\server\index.js")) -or $oldStamp -ne $zipStamp) {
    Write-Host "    重新解压（源包已更新）"
    Remove-Item (Join-Path $BuildDir "app") -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path (Join-Path $BuildDir "app") | Out-Null
    & $TarExe -xf $SourceZip -C (Join-Path $BuildDir "app")
    if ($LASTEXITCODE -ne 0) { throw "解压失败" }
    Set-Content -Path $marker -Value $zipStamp -Encoding UTF8
}
Write-Ok "app\reagent"

# ---------------------------------------------------------------- 2. 运行时下载
if (-not $SkipDownload) {
    Write-Step "下载 Node.js $NodeVersion"
    # 缓存文件名带上版本号：否则升级 Node 时会命中旧版本的 node.zip
    $nodeZip = Join-Path $TmpDir "node-$NodeVersion.zip"
    # nodejs.org 在部分网络下不可达，按镜像顺序回退
    foreach ($mirror in @(
        "https://registry.npmmirror.com/-/binary/node/v$NodeVersion/node-v$NodeVersion-win-x64.zip",
        "https://mirrors.tuna.tsinghua.edu.cn/nodejs-release/v$NodeVersion/node-v$NodeVersion-win-x64.zip",
        "https://nodejs.org/dist/v$NodeVersion/node-v$NodeVersion-win-x64.zip"
    )) {
        try { Get-File $mirror $nodeZip; break } catch { Write-Host "    镜像失败，换下一个：$mirror" }
    }
    if (-not (Test-Path $nodeZip)) { throw "Node.js $NodeVersion 下载失败（所有镜像）" }
    if (-not (Test-Path (Join-Path $ToolsDir "node\node-v$NodeVersion-win-x64\node.exe"))) {
        New-Item -ItemType Directory -Force -Path (Join-Path $ToolsDir "node") | Out-Null
        & $TarExe -xf $nodeZip -C (Join-Path $ToolsDir "node")
    }
    if (-not (Test-Path (Join-Path $ToolsDir "node\node-v$NodeVersion-win-x64\node.exe"))) {
        throw "Node.js 解压后缺少 node-v$NodeVersion-win-x64\node.exe（请检查 $nodeZip）"
    }
    Write-Ok "Node.js 解压完成"

    Write-Step "下载 Temurin JRE 21（1.0.1 的 PDF 脱敏 worker 用 Java 21 编译，class 版本 65）"
    $jreZipPath = Join-Path $TmpDir "jre21.zip"
    Get-File "https://mirrors.tuna.tsinghua.edu.cn/Adoptium/21/jre/x64/windows/$JreZip" $jreZipPath
    if (-not (Test-Path (Join-Path $ToolsDir "jre\$JreDir\bin\java.exe"))) {
        New-Item -ItemType Directory -Force -Path (Join-Path $ToolsDir "jre") | Out-Null
        & $TarExe -xf $jreZipPath -C (Join-Path $ToolsDir "jre")
    }
    Write-Ok "JRE 解压完成"
}

# ---------------------------------------------------------------- 3. 组装 stage
Write-Step "组装 stage\app"
Remove-Item (Join-Path $StageDir "app") -Recurse -Force -ErrorAction SilentlyContinue
# 目录联接（junction）不能被打包，先确保 stage 里没有
$stageJunction = Join-Path $StageDir "app\extensions\node_modules"
if (Test-Path $stageJunction) { cmd /c rmdir "$stageJunction" | Out-Null }
& robocopy $AppSrc (Join-Path $StageDir "app") /E /MT:16 /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy 失败: $LASTEXITCODE" }
Write-Ok "app 复制完成"

Write-Step "组装 stage\runtime"
# 整体重建，避免旧版本残留的运行时被误打包
Remove-Item (Join-Path $StageDir "runtime") -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path (Join-Path $StageDir "runtime\node") | Out-Null
Copy-Item (Join-Path $ToolsDir "node\node-v$NodeVersion-win-x64\node.exe") (Join-Path $StageDir "runtime\node\node.exe") -Force
Copy-Item (Join-Path $ToolsDir "node\node-v$NodeVersion-win-x64\LICENSE") (Join-Path $StageDir "runtime\node\LICENSE.txt") -Force -ErrorAction SilentlyContinue
# 内置 npm/npx：Playwright MCP 的启动命令是 `npx @playwright/mcp@latest`，
# 客户机没装 Node 时缺 npx 会导致浏览器自动化全部不可用（web.log 报 'npx' 不是内部或外部命令）
$nodeSrcDir = Join-Path $ToolsDir "node\node-v$NodeVersion-win-x64"
foreach ($nm in @("npm.cmd", "npx.cmd", "npm", "npx", "nodevars.bat")) {
    $p = Join-Path $nodeSrcDir $nm
    if (Test-Path $p) { Copy-Item $p (Join-Path $StageDir "runtime\node") -Recurse -Force }
}
if (Test-Path (Join-Path $nodeSrcDir "node_modules\npm")) {
    Copy-Item (Join-Path $nodeSrcDir "node_modules") (Join-Path $StageDir "runtime\node\node_modules") -Recurse -Force
} else {
    throw "Node 包内缺少 npm 模块：$nodeSrcDir\node_modules\npm"
}
Write-Ok "内置 npm/npx 完成"
Remove-Item (Join-Path $StageDir "runtime\jre") -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item (Join-Path $ToolsDir "jre\$JreDir") (Join-Path $StageDir "runtime\jre") -Recurse -Force

Write-Step "内置 Git for Windows（git + bash）"
$gitSrc = Join-Path $ToolsDir "git\mingit"
if (-not (Test-Path (Join-Path $gitSrc "cmd\git.exe"))) { throw "缺少内置 Git：$gitSrc（生成方法见 tools/git/README.md）" }
Copy-Item $gitSrc (Join-Path $StageDir "runtime\git") -Recurse -Force
Write-Ok "node + jre + git"


Write-Step "内置模型服务 CodeBuddy2API 1.6.7（源码包 + Python 运行时）"
$cbZip = Join-Path $RepoRoot "codebuddy2api-1.6.8.zip"
if (-not (Test-Path $cbZip)) { throw "找不到 $cbZip" }
$cbTmp = Join-Path $BuildDir "tmp\cb168"
Remove-Item $cbTmp -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $cbTmp | Out-Null
& $TarExe -xf $cbZip -C $cbTmp
$cbInner = Get-ChildItem $cbTmp -Directory | Select-Object -First 1
if (-not $cbInner) { throw "解压后未找到 codebuddy2api 目录" }

Write-Step "组装 codebuddy（剔除作者配置与 venv）"
$cbDir = Join-Path $StageDir "codebuddy"
Remove-Item $cbDir -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item $cbInner.FullName $cbDir -Recurse -Force
# 1) 删除运行产物与作者数据（必须：含作者密码/凭据/API Key）
foreach ($p in @("venv", "__pycache__", "src\__pycache__", ".env", ".run.pid", "BUILD-INFO.txt", "Dockerfile", "docker-compose.yml", "entrypoint.sh", "requirements.txt", "probe_models.py", "probe_vision.py", "start.bat", "stop.bat", ".gitignore", ".dockerignore")) {
    $target = Join-Path $cbDir $p
    if (Test-Path $target) { Remove-Item $target -Recurse -Force -ErrorAction SilentlyContinue }
}
Get-ChildItem $cbDir -Recurse -Include *.pyc -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem $cbDir -Recurse -Directory -Filter __pycache__ -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
# 2) 清空 config / creds / logs（保留目录）
foreach ($d in @("config", ".codebuddy_creds", "logs")) {
    $dir = Join-Path $cbDir $d
    Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
}
# 3) 启动器（嵌入式 Python 需要手动把脚本目录加入 sys.path）
Copy-Item (Join-Path $BuildDir "payload\codebuddy-run.py") (Join-Path $cbDir "run.py") -Force
Write-Ok "codebuddy 1.6.7"

Write-Step "内置 Python 3.11 运行时（模型服务用）"
$py311Src = Join-Path $ToolsDir "py311"
if (-not (Test-Path (Join-Path $py311Src "python.exe"))) { throw "缺少 tools\py311（含 fastapi/uvicorn/pydantic 依赖）" }
$py311Dst = Join-Path $StageDir "runtime\py311"
Remove-Item $py311Dst -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item $py311Src $py311Dst -Recurse -Force

Write-Ok "python 3.11 (py311)"

Write-Step "内置默认技能 + Python 运行时"
$skillsZip = Join-Path $RepoRoot "reagent-skill\skills.zip"
if (-not (Test-Path $skillsZip)) { throw "找不到 $skillsZip" }
$skillsDir = Join-Path $StageDir "skills"
Remove-Item $skillsDir -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $skillsDir | Out-Null
& $TarExe -xf $skillsZip -C $skillsDir
# 只保留白名单内的技能（其余从包中剔除）
$KeepSkills = @('skill-creator')
Get-ChildItem $skillsDir -Directory | Where-Object { $KeepSkills -notcontains $_.Name } | ForEach-Object {
    Remove-Item $_.FullName -Recurse -Force
    Write-Host "    剔除技能: $($_.Name)"
}

# 额外内置技能：来自 build\vendor 下的独立目录（不经过 skills.zip）
$vendorSkills = Join-Path $BuildDir "vendor"
foreach ($skillName in @('handwritten-table-ocr')) {
    $src = Join-Path $vendorSkills $skillName
    if (-not (Test-Path (Join-Path $src 'SKILL.md'))) { throw "缺少内置技能 $skillName：$src" }
    $dst = Join-Path $skillsDir $skillName
    Remove-Item $dst -Recurse -Force -ErrorAction SilentlyContinue
    Copy-Item $src $dst -Recurse -Force
    Write-Host "    内置技能: $skillName"
}
$pySrc = Join-Path $ToolsDir "python\embed"
if (-not (Test-Path (Join-Path $pySrc "python.exe"))) { throw "缺少内置 Python：$pySrc" }
$pyDst = Join-Path $StageDir "runtime\python"
Remove-Item $pyDst -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item $pySrc $pyDst -Recurse -Force

# 剔除 .pyc：Python 运行时会加载/重建它们。安装包一旦要覆盖同名 .pyc，
# 而模型服务的 python 仍持有（或杀软正在扫描），NSIS 就会报
# 「不能打开要写入的文件: runtime\py311\xxx.pyc」，
# 且这种占用既杀不掉也改不了名（Python 打开时没有 DELETE 共享）。
# 去掉后首次启动自行重新生成（一次性），覆盖安装从此不受影响。
$pycRemoved = 0
foreach ($pyDir in @($py311Dst, (Join-Path $StageDir "runtime\python"), (Join-Path $StageDir "skills"))) {
    if (-not (Test-Path $pyDir)) { continue }
    Get-ChildItem $pyDir -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue | ForEach-Object {
        $pycRemoved += @(Get-ChildItem $_.FullName -Filter *.pyc -File -ErrorAction SilentlyContinue).Count
        Remove-Item $_.FullName -Recurse -Force -ErrorAction SilentlyContinue
    }
    Get-ChildItem $pyDir -Recurse -File -Filter *.pyc -ErrorAction SilentlyContinue | ForEach-Object {
        $pycRemoved += 1
        Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue
    }
}
Write-Host "    剔除 .pyc: $pycRemoved 个"
$pycLeft = @(Get-ChildItem $StageDir -Recurse -File -Filter *.pyc -ErrorAction SilentlyContinue)
if ($pycLeft.Count -gt 0) { throw "剔除后仍有 $($pycLeft.Count) 个 .pyc（可能被进程占用）：`n$($pycLeft[0].FullName)" }
Write-Host "    校验 .pyc: 0 个"

Write-Ok "skills + python"

Write-Step "内置工具：每日签到（WorkBuddy / Qoder）"
$wbSrc = Join-Path $BuildDir "vendor\workbuddy-auto-signin"
if (-not (Test-Path (Join-Path $wbSrc 'signin.py'))) { throw "缺少签到脚本：$wbSrc" }
$wbDst = Join-Path $StageDir "tools\workbuddy-auto-signin"
Remove-Item (Join-Path $StageDir "tools") -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $wbDst | Out-Null
Copy-Item (Join-Path $wbSrc '*') $wbDst -Recurse -Force
Write-Ok "workbuddy-auto-signin"

Write-Step "定制 CodeBuddy 管理面板（默认密码提示）"
& (Join-Path $StageDir "runtime\node\node.exe") (Join-Path $ToolsDir "patch-codebuddy.mjs") (Join-Path $StageDir "codebuddy")
Write-Ok "codebuddy 前端"

Write-Step "安装内置 pi $PiVersion (runtime\pi)"
$piDir = Join-Path $StageDir "runtime\pi"
$piPkg = Join-Path $piDir "node_modules\@earendil-works\pi-coding-agent\package.json"
$piInstalled = if (Test-Path $piPkg) { (Get-Content $piPkg -Raw | ConvertFrom-Json).version } else { "" }
if ($piInstalled -ne $PiVersion) {
    if (Test-Path $piDir) { Remove-Item $piDir -Recurse -Force -ErrorAction SilentlyContinue }
    New-Item -ItemType Directory -Force -Path $piDir | Out-Null
    Set-Content -Path (Join-Path $piDir "package.json") -Encoding ASCII -Value '{ "name": "reagent-pi-runtime", "private": true }'
    Push-Location $piDir
    try {
        & npm install "@earendil-works/pi-coding-agent@$PiVersion" --registry=https://registry.npmmirror.com --omit=dev --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm install 失败" }
    } finally { Pop-Location }
}
Write-Ok "pi CLI $PiVersion"

Write-Step "生成图标 / 复制启动脚本"
& (Join-Path $StageDir "runtime\node\node.exe") (Join-Path $ToolsDir "make-icon.mjs") (Join-Path $ToolsDir "icon")
if ($LASTEXITCODE -ne 0) { throw "生成图标失败" }
New-Item -ItemType Directory -Force -Path (Join-Path $StageDir "bin") | Out-Null
Copy-Item (Join-Path $BuildDir "payload\bin\*") (Join-Path $StageDir "bin") -Recurse -Force
Copy-Item (Join-Path $BuildDir "payload\README.txt") (Join-Path $StageDir "README.txt") -Force
Write-Ok "payload"

Write-Step "替换 HTTPS 证书（带 SAN：localhost / 127.0.0.1，安装时写入受信任根）"
$sslSrc = Join-Path $BuildDir "payload\ssl"
if (-not (Test-Path (Join-Path $sslSrc "cert.pem"))) { throw "缺少证书：$sslSrc（用 build/client/gencert.mjs 生成）" }
Copy-Item (Join-Path $sslSrc "key.pem") (Join-Path $StageDir "app\ssl\key.pem") -Force
Copy-Item (Join-Path $sslSrc "cert.pem") (Join-Path $StageDir "app\ssl\cert.pem") -Force
Copy-Item (Join-Path $sslSrc "reagent-ca.cer") (Join-Path $StageDir "app\ssl\reagent-ca.cer") -Force
Write-Ok "证书已替换（旧证书没有 SAN，浏览器必然报错）"

Write-Step "桌面客户端外壳（Electron）"
$electronDist = Join-Path $ToolsDir "electron\dist"
if (-not (Test-Path (Join-Path $electronDist "electron.exe"))) {
    $fallback = Join-Path $BuildDir "client\node_modules\electron\dist"
    if (Test-Path (Join-Path $fallback "electron.exe")) {
        New-Item -ItemType Directory -Force -Path (Split-Path $electronDist) | Out-Null
        & robocopy $fallback $electronDist /E /MT:16 /NFL /NDL /NJH /NJS /NP | Out-Null
        Write-Ok "已从 build\client 缓存 Electron 运行时"
    } else {
        throw "缺少 Electron 运行时。请先执行：cd build\client; `$env:ELECTRON_MIRROR='https://npmmirror.com/mirrors/electron/'; npm i electron@38"
    }
}
$clientDir = Join-Path $StageDir "client"
if (Test-Path $clientDir) { Remove-Item $clientDir -Recurse -Force }
& robocopy $electronDist $clientDir /E /MT:16 /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "复制 Electron 失败: $LASTEXITCODE" }
Rename-Item (Join-Path $clientDir "electron.exe") "ReAgent.exe" -Force
Get-ChildItem (Join-Path $clientDir "locales") -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -notin @('zh-CN.pak', 'en-US.pak') } | Remove-Item -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $clientDir "LICENSES.chromium.html") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $clientDir "resources\default_app.asar") -Force -ErrorAction SilentlyContinue
$appRes = Join-Path $clientDir "resources\app"
New-Item -ItemType Directory -Force -Path $appRes | Out-Null
Copy-Item (Join-Path $BuildDir "client\main.mjs") $appRes -Force
Copy-Item (Join-Path $BuildDir "client\splash.html") $appRes -Force
$pkg = '{ "name": "reagent-client", "productName": "ReAgent", "version": "' + $Version + '", "main": "main.mjs" }'
[IO.File]::WriteAllText((Join-Path $appRes "package.json"), $pkg, (New-Object System.Text.UTF8Encoding($false)))
$clientMb = [int](((Get-ChildItem $clientDir -Recurse -File | Measure-Object -Property Length -Sum).Sum) / 1MB)
Write-Ok "client 组装完成（$clientMb MB）"

Write-Step "应用定制补丁（上传上限 1024MB / 企业名称留空 / 授权页 / 引导接口）"
& (Join-Path $StageDir "runtime\node\node.exe") (Join-Path $ToolsDir "patch-app.mjs") (Join-Path $StageDir "app")
if ($LASTEXITCODE -ne 0) { throw "应用补丁失败" }
Write-Ok "定制补丁"

# ---------------------------------------------------------------- 4. 编译
Write-Step "编译安装包 (LZMA 固实压缩, 约 4~5 分钟)"
if (-not (Test-Path $Makensis)) {
    throw "缺少 makensis: $Makensis`n请从 https://registry.npmmirror.com/-/binary/electron-builder-binaries/nsis-3.0.5.0/nsis-3.0.5.0.zip 解压到 $ToolsDir\nsis-src"
}
Push-Location (Join-Path $BuildDir "installer")
try {
    & $Makensis /V2 "/DVERSION=$Version" reagent.nsi
    if ($LASTEXITCODE -ne 0) { throw "makensis 失败" }
} finally { Pop-Location }

$setup = Join-Path $OutDir "Reagent-Setup-$Version-x64.exe"
Copy-Item $setup (Join-Path $RelDir "Reagent-Setup-$Version-x64.exe") -Force
$VerDir = Join-Path $RelDir "v1.0.002"
New-Item -ItemType Directory -Force -Path $VerDir | Out-Null
Copy-Item $setup (Join-Path $VerDir "Reagent-Setup-$Version-x64.exe") -Force
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash
Write-Step "完成"
Write-Host "    产物: $RelDir\Reagent-Setup-$Version-x64.exe" -ForegroundColor Yellow
Write-Host "    产物: $VerDir\Reagent-Setup-$Version-x64.exe" -ForegroundColor Yellow
Write-Host "    大小: $([math]::Round((Get-Item $setup).Length/1MB,1)) MB" -ForegroundColor Yellow
Write-Host "    SHA256: $hash" -ForegroundColor Yellow
