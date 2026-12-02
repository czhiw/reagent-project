import io
TAB = chr(9)
BS = chr(92)
p = 'reagent.nsi'
lines = io.open(p, encoding='utf-8-sig').read().replace('\r\n', '\n').split('\n')

def find(pred, start=0):
    for i in range(start, len(lines)):
        if pred(lines[i]):
            return i
    return -1

# 1) 客户端文件：插在 codebuddy 的 File /r 之后
i = find(lambda l: 'File /r' in l and 'codebuddy' in l)
assert i > 0, 'codebuddy file line not found'
block = ['',
         TAB + '; 桌面客户端外壳（Electron：内置 Chromium，独立窗口 + 托盘）',
         TAB + 'SetOutPath "$INSTDIR' + BS + 'client"',
         TAB + 'File /r "${STAGE}' + BS + 'client' + BS + '*.*"']
lines[i+1:i+1] = block

# 2) 证书信任：插在 registry-done 那段 FileOpen 之前
j = find(lambda l: 'STEP registry-done' in l)
assert j > 0
k = j
while not lines[k].lstrip().startswith('FileOpen'):
    k -= 1
cert = [TAB + '; 把本机自签证书装进「当前用户 → 受信任的根证书颁发机构」，',
        TAB + '; 这样工作台的 HTTPS 不再弹「您的连接不是私密连接 → 高级 → 继续前往」。',
        TAB + 'DetailPrint "信任本机工作台证书 ..."',
        TAB + "nsExec::ExecToLog 'certutil.exe -user -addstore Root \"$INSTDIR" + BS + 'app' + BS + 'ssl' + BS + 'reagent-ca.cer\""' + "'",
        '']
lines[k:k] = cert

# 3) 快捷方式：启动/打开工作台 两类
m = find(lambda l: '启动 ${APP_NAME}.lnk' in l)
assert m > 0
lines[m] = (TAB + 'CreateShortCut "$SMPROGRAMS' + BS + '${APP_NAME}' + BS + '${APP_NAME} 工作台（桌面客户端）.lnk" '
            + '"$INSTDIR' + BS + 'client' + BS + 'ReAgent.exe" "" "$INSTDIR' + BS + 'reagent.ico" 0')
n = find(lambda l: '打开工作台.lnk' in l, m)
assert n > 0
lines[n] = (TAB + 'CreateShortCut "$SMPROGRAMS' + BS + '${APP_NAME}' + BS + '打开工作台（浏览器）.lnk" '
            + '"cmd.exe" ' + "'/c \"$INSTDIR" + BS + 'bin' + BS + 'open.cmd\"" "$INSTDIR' + BS + 'reagent.ico" 0')

# 4) 桌面快捷方式 → 客户端
d = find(lambda l: '$DESKTOP' in l and 'CreateShortCut' in l)
assert d > 0
lines[d] = (TAB + 'CreateShortCut "$DESKTOP' + BS + '${APP_NAME}.lnk" "$INSTDIR' + BS + 'client' + BS
            + 'ReAgent.exe" "" "$INSTDIR' + BS + 'reagent.ico" 0')

# 5) 开机自启 → 客户端静默启动
a = find(lambda l: 'APP_RUN_KEY' in l and 'WriteRegStr' in l)
assert a > 0
lines[a] = (TAB + 'WriteRegStr HKCU "${APP_RUN_KEY}" "${APP_NAME}" '
            + "'\"$INSTDIR" + BS + 'client' + BS + 'ReAgent.exe\" --hidden' + "'")

io.open(p, 'w', encoding='utf-8-sig', newline='').write('\n'.join(lines).replace('\n', '\r\n'))
print('patched ok')
