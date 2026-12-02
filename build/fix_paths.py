import io, re
BS = chr(92)
p = 'build-installer.ps1'
s = io.open(p, encoding='utf-8').read()

s = re.sub(r'Copy-Item \(Join-Path \$sslSrc "reagent-ca\.cer"\) \(Join-Path \$StageDir "[^"]*"\) -Force',
           lambda m: 'Copy-Item (Join-Path $sslSrc "reagent-ca.cer") (Join-Path $StageDir "app' + BS + 'ssl' + BS + 'reagent-ca.cer") -Force', s)

s = re.sub(r'\$fallback = Join-Path \$BuildDir "client\s*\n?\s*ode_modules' + re.escape(BS) + r'electron' + re.escape(BS) + r'dist"',
           lambda m: '$fallback = Join-Path $BuildDir "client' + BS + 'node_modules' + BS + 'electron' + BS + 'dist"', s)

s = re.sub(r'\$appRes = Join-Path \$clientDir "resources[^"]*"',
           lambda m: '$appRes = Join-Path $clientDir "resources' + BS + 'app"', s)

io.open(p, 'w', encoding='utf-8', newline='').write(s)
print('fixed')
