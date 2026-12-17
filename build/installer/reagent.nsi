; ============================================================================
;  Reagent - Windows 安装包脚本 (NSIS 3, Unicode)
;  编译: makensis reagent.nsi
; ============================================================================

Unicode true

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "WinVer.nsh"
!include "x64.nsh"
!include "nsDialogs.nsh"
!include "WinMessages.nsh"

; ---------------------------------------------------------------- 可配置项
!ifndef VERSION
	!define VERSION "0.1.0"
!endif
!ifndef STAGE
	!define STAGE "..\stage"
!endif
!ifndef ICON
	!define ICON "..\tools\icon\reagent.ico"
!endif

!define APP_NAME       "Reagent"
!define APP_DISPLAY    "Reagent 智能体工作台"
!define APP_PUBLISHER  ""
!define APP_UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Reagent"
!define APP_RUN_KEY    "Software\Microsoft\Windows\CurrentVersion\Run"
!define APP_PORT       "8787"

; ---------------------------------------------------------------- 基本信息
Name "${APP_DISPLAY}"
OutFile "..\out\Reagent-Setup-${VERSION}-x64.exe"
BrandingText "${APP_NAME} ${VERSION}"
InstallDir "$LOCALAPPDATA\Programs\Reagent"
InstallDirRegKey HKCU "Software\Reagent" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
CRCCheck on
XPStyle on
ShowInstDetails show
ShowUninstDetails show

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=2052 "ProductName"     "${APP_DISPLAY}"
VIAddVersionKey /LANG=2052 "FileDescription" "${APP_DISPLAY} 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion"     "${VERSION}"
VIAddVersionKey /LANG=2052 "ProductVersion"  "${VERSION}"

; ---------------------------------------------------------------- 界面
!define MUI_ICON   "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_TITLE "${APP_DISPLAY} 安装完成"
!define MUI_FINISHPAGE_TEXT "点击“完成”后 Reagent 将在后台启动，并在浏览器中打开工作台。$\r$\n$\r$\n服务地址：https://127.0.0.1:${APP_PORT}"
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "立即启动 ${APP_NAME}"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchReagent

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
Page custom InstallModePage InstallModePageLeave
Page custom DataDirPage DataDirPageLeave
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
UninstPage custom un.DataPage un.DataPageLeave
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"

; ---------------------------------------------------------------- 完成后启动
Function LaunchReagent
	Exec '"$SYSDIR\wscript.exe" //nologo "$INSTDIR\bin\start.vbs"'
FunctionEnd

; ============================================================================
;  数据目录选择页
;   会话、项目、工作区、附件、授权文件、数据库都放在这里（程序本体仍在安装目录）
;   优先取值顺序：命令行 /DATADIR=  >  已安装时记录的目录  >  环境变量  >  默认 %LOCALAPPDATA%\Reagent\data
; ============================================================================
Var /GLOBAL DataDir
Var InstallMode        ; 0 = 首次安装，1 = 卸载后重装
Var ModeFirstRadio
Var ModeRestoreRadio
Var RestoreZip
Var RestoreZipInput
Var RestoreBrowseBtn
Var RestoreHint
Var /GLOBAL UnBackupMode      ; 0 = 备份数据，1 = 直接删除数据
Var DataDirInput
Var DataDirBrowse


; ============================================================================
;  安装方式：首次安装 / 卸载后重装（重装可导入之前备份的数据）
;   卸载时支持「把数据备份到指定文件夹」；重装时在这里选那个备份包即可恢复。
; ============================================================================
Function InstallModePage
	; 命令行已指定 /RESTOREZIP=：静默恢复，无需询问
	${If} $RestoreZip != ""
		Abort
	${EndIf}
	; 已有安装（升级安装）：自动当作重装，沿用现有数据，不需要询问
	${If} ${FileExists} "$INSTDIR\bin\env.cmd"
		StrCpy $InstallMode 1
		Abort
	${EndIf}

	!insertmacro MUI_HEADER_TEXT "选择安装方式" "如果是卸载后重新安装，可以在这里直接恢复之前备份的数据。"
	nsDialogs::Create 1018
	Pop $0
	${If} $0 == error
		Abort
	${EndIf}

	${NSD_CreateLabel} 0 0 100% 26u "请选择安装方式：$\r$\n如果你刚刚卸载了 ReAgent，并且卸载时备份过数据，请选第二项并选中那个备份包，安装完成后会自动恢复。"
	Pop $0

	${NSD_CreateRadioButton} 0 30u 100% 12u "首次安装（全新使用）"
	Pop $ModeFirstRadio
	${If} $InstallMode != 1
		SendMessage $ModeFirstRadio ${BM_SETCHECK} ${BST_CHECKED} 0
	${EndIf}

	${NSD_CreateRadioButton} 0 46u 100% 12u "卸载后重新安装（有数据备份，需要恢复）"
	Pop $ModeRestoreRadio
	${If} $InstallMode == 1
		SendMessage $ModeRestoreRadio ${BM_SETCHECK} ${BST_CHECKED} 0
	${EndIf}

	${NSD_CreateLabel} 10u 64u 100% 11u "备份包（reagent-data-*.zip）："
	Pop $0
	${NSD_CreateDirRequest} 10u 76u -32u 13u "$RestoreZip"
	Pop $RestoreZipInput
	${NSD_CreateBrowseButton} -20u 76u 20u 13u "选择文件..."
	Pop $RestoreBrowseBtn
	${NSD_OnClick} $RestoreBrowseBtn OnBrowseRestoreZip

	${NSD_CreateLabel} 10u 94u 100% 24u ""
	Pop $RestoreHint
	${NSD_SetText} $RestoreHint "提示：备份包是卸载时生成的 reagent-data-<时间>.zip。$\r$\n只选了备份包不做任何事的情况不会发生——选第二项才会恢复数据。"

	nsDialogs::Show
FunctionEnd

Function OnBrowseRestoreZip
	nsDialogs::SelectFileDialog open "" "数据备份包|reagent-data*.zip|ZIP 文件|*.zip|所有文件|*.*"
	Pop $0
	${If} $0 != error
		${NSD_SetText} $RestoreZipInput "$0"
	${EndIf}
FunctionEnd

Function InstallModePageLeave
	SendMessage $ModeRestoreRadio ${BM_GETCHECK} 0 0 $0
	${If} $0 == ${BST_CHECKED}
		StrCpy $InstallMode 1
		${NSD_GetText} $RestoreZipInput $RestoreZip
		${If} $RestoreZip == ""
			MessageBox MB_ICONEXCLAMATION "请选择之前备份的数据包（reagent-data-*.zip），或改选「首次安装」。" /SD IDOK
			Abort
		${EndIf}
		${IfNot} ${FileExists} "$RestoreZip"
			MessageBox MB_ICONEXCLAMATION "备份包不存在：$RestoreZip" /SD IDOK
			Abort
		${EndIf}
	${Else}
		StrCpy $InstallMode 0
		StrCpy $RestoreZip ""
	${EndIf}
FunctionEnd
Function DataDirPage
	; $DataDir 已在 .onInit 里解析好（命令行 / 上次选择 / 环境变量 / 默认）

	!insertmacro MUI_HEADER_TEXT "选择数据存放位置" "会话记录、项目工作区、上传附件和授权文件都会保存在这里。"
	nsDialogs::Create 1018
	Pop $0
	${If} $0 == error
		Abort
	${EndIf}

	${NSD_CreateLabel} 0 0 100% 30u "程序本体安装在上一页选择的目录；下面这个目录用来存放你的数据（数据库、会话记录、项目工作区、上传附件、授权文件）。$\r$\n如果程序装在 C 盘而 C 盘空间紧张，可以把数据放到其它盘。"
	Pop $0

	${NSD_CreateLabel} 0 34u 100% 12u "数据目录："
	Pop $0
	${NSD_CreateDirRequest} 0 46u -22u 13u "$DataDir"
	Pop $DataDirInput
	${NSD_CreateBrowseButton} -20u 46u 20u 13u "浏览..."
	Pop $DataDirBrowse
	${NSD_OnClick} $DataDirBrowse OnBrowseDataDir

	${NSD_CreateLabel} 0 66u 100% 40u "说明：$\r$\n  • 卸载时不会自动删除这个目录（除非你在卸载时另外确认删除数据）。$\r$\n  • 升级安装会沿用上次选择的位置，不会丢数据。$\r$\n  • 若选择可移动磁盘，请确保启动时该磁盘已插入。"
	Pop $0

	nsDialogs::Show
FunctionEnd

Function OnBrowseDataDir
	${NSD_GetText} $DataDirInput $0
	${If} $0 == ""
		StrCpy $0 "$LOCALAPPDATA\Reagent\data"
	${EndIf}
	nsDialogs::SelectFolderDialog "选择数据存放目录" "$0"
	Pop $0
	${If} $0 != error
		${NSD_SetText} $DataDirInput "$0"
	${EndIf}
FunctionEnd

Function DataDirPageLeave
	${NSD_GetText} $DataDirInput $DataDir
	${If} $DataDir == ""
		MessageBox MB_ICONEXCLAMATION "请选择数据存放目录。" /SD IDOK
		Abort
	${EndIf}
	; 不允许放在安装目录内部（卸载时会连带清掉）
	StrLen $2 "$INSTDIR"
	StrCpy $3 $DataDir $2
	${If} $3 == "$INSTDIR"
		MessageBox MB_ICONEXCLAMATION "数据目录不能放在安装目录内部（卸载时会一并删除），请另选一个目录。" /SD IDOK
		Abort
	${EndIf}
	; 也不允许反过来：数据目录是安装目录的上级目录
	; （例：数据 D:\AI助手、安装 D:\AI助手\Reagent，卸载勾选删除数据会把程序一起删掉）
	StrLen $0 "$DataDir"
	StrCpy $1 "$INSTDIR" $0
	${If} $0 < $2
		${If} $1 == "$DataDir"
			MessageBox MB_ICONEXCLAMATION "数据目录不能是安装目录的上级目录（卸载时可能连程序一起删除），请另选一个目录。" /SD IDOK
			Abort
		${EndIf}
	${EndIf}
FunctionEnd

; ============================================================================
;  结束安装目录下的所有进程（node / bash / java / python / 模型服务 等）
;  重装或卸载时若旧进程仍在运行，会出现「不能打开要写入的文件」
; ============================================================================
; 结束所有占用安装目录的进程。
;   不依赖 PowerShell（企业环境常被执行策略 / EDR 拦掉，静默失败），改为：
;     1) 按端口杀：8787 工作台 / 8001 模型服务 / 8799 引导服务（这些进程由我们自己启动）
;     2) 按镜像名 + 可执行路径过滤（tasklist，不依赖 WMI）
;     3) 轮询等待端口释放，最多重试 6 次
;   v0.6.5：原来只跑一段 Win32_Process 的 PowerShell，策略拦掉后 python.exe 仍在运行，
;   升级安装覆盖 runtime\py311\vcruntime140.dll 时报「不能打开要写入的文件」。
; 结束所有占用安装目录的进程（安装/卸载前调用）
;   实际逻辑在 bin\killall.cmd（纯 cmd，不依赖 PowerShell 做核心判断），
;   这里先停服务脚本、再按端口+路径清理，最后确认端口已释放。
;   v0.6.5：旧版只跑一段 PowerShell，企业环境被执行策略/EDR 拦掉后静默失败，
;   runtime\py311\python.exe 仍在运行，覆盖 vcruntime140.dll 会报「不能打开要写入的文件」。
; 结束所有占用安装目录的进程（安装/卸载前调用）
;   实际逻辑在 bin\killall.cmd：按端口(8787/8001/8799) + 按可执行文件路径，
;   并且会跳过安装程序自身及其父进程链（REAGENT_KILL_GUARD_PID）。
;   v0.6.5：旧版只跑一段 PowerShell 查 Win32_Process，被执行策略/EDR 拦掉后静默失败，
;   runtime\py311\python.exe 仍在运行，覆盖 vcruntime140.dll 会报
;   「不能打开要写入的文件」。
!macro ReagentKillInstallDir
	DetailPrint "停止仍在运行的相关进程 ..."
	ReadEnvStr $0 "REAGENT_KILL_GUARD_PID"
	; 没有外部指定时，用当前安装程序进程 PID 作为保护根
	${If} $0 == ""
		System::Call 'kernel32::GetCurrentProcessId() i .r0'
	${EndIf}
	; 用 cmd 的 set 传环境变量（NSIS 没有内置 SetEnv）
	System::Call 'kernel32::SetEnvironmentVariable(t "REAGENT_KILL_GUARD_PID", t r0)'
	${If} ${FileExists} "$INSTDIR\bin\killall.cmd"
		nsExec::ExecToLog 'cmd /c "$INSTDIR\bin\killall.cmd" "$INSTDIR"'
		Pop $0
	${Else}
		; 老版本安装目录里没有 killall.cmd（v0.6.4 及更早）。
		; 这里只结束名字唯一、不可能误伤其它软件的 CodeBuddy2API.exe；
		; node / bash / java / python 交给安装区里的 ReagentPreCleanInstallDir（按路径精确清理），
		; 否则全新安装或普通升级时会误杀用户正在运行的其它 Node / Python / Git bash 进程。
		nsExec::ExecToLog 'cmd /c taskkill /F /IM CodeBuddy2API.exe /T'
	${EndIf}
	Sleep 1000
!macroend

; ============================================================================
;  预清理（v0.6.9）：用安装包自带的 killall.cmd + killbypath.py
;    不依赖旧版本是否安装过 killall.cmd（v0.6.4 及更早没有）
;    killbypath.py 用 ctypes 枚举进程并按路径结束，再兜底把仍被占用的
;    exe/dll/jar 改名成 *.reagent-old —— 运行中的 exe 允许改名，
;    这样即使杀不掉（其它会话 / 提权进程 / 杀软）也不会卡在
;    「不能打开要写入的文件」上。
; ============================================================================
!macro ReagentPreCleanInstallDir
	DetailPrint "预清理：结束占用安装目录的进程 / 解锁被占用的文件 ..."
	InitPluginsDir
	SetOutPath "$PLUGINSDIR"
	File /oname=killall.cmd "${STAGE}\bin\killall.cmd"
	File /oname=killbypath.py "${STAGE}\bin\killbypath.py"
	ReadEnvStr $0 "REAGENT_KILL_GUARD_PID"
	${If} $0 == ""
		System::Call 'kernel32::GetCurrentProcessId() i .r0'
	${EndIf}
	System::Call 'kernel32::SetEnvironmentVariable(t "REAGENT_KILL_GUARD_PID", t r0)'
	nsExec::ExecToLog 'cmd /c ""$PLUGINSDIR\killall.cmd" "$INSTDIR" "$PLUGINSDIR""'
	Pop $0
	Sleep 500
	; 上次运行 Python 会生成 __pycache__ / *.pyc，这些文件常被 python.exe 或安全软件占用，
	; 安装包不含 .pyc，这里先把它们清掉，避免覆盖安装时被锁住。
	DetailPrint "预清理：删除运行期生成的 Python 缓存 ..."
	nsExec::ExecToLog 'cmd /c for /d /r "$INSTDIR\runtime" %d in (__pycache__) do @if exist "%d" rd /s /q "%d" 2>nul' 
	Pop $0
!macroend

; ---------------------------------------------------------------- 安装前检查
Function .onInit
	; 静默安装可用 /DATADIR="D:\ReagentData" 指定数据目录
	${GetParameters} $R0
	ClearErrors
	${GetOptions} $R0 "/DATADIR=" $R1
	${If} ${Errors}
		StrCpy $DataDir ""
	${Else}
		StrCpy $DataDir "$R1"
	${EndIf}
	; 未指定时：沿用上次选择 > 环境变量 > 默认位置（静默安装同样适用）
	${If} $DataDir == ""
		ReadRegStr $DataDir HKCU "Software\Reagent" "DataDir"
	${EndIf}
	${If} $DataDir == ""
		ReadEnvStr $DataDir "REAGENT_WEB_DATA_DIR"
	${EndIf}
	${If} $DataDir == ""
		StrCpy $DataDir "$LOCALAPPDATA\Reagent\data"
	${EndIf}
	; 静默安装可用 /RESTOREZIP="D:\backup\reagent-data-xxx.zip" 直接恢复数据
	ClearErrors
	${GetOptions} $R0 "/RESTOREZIP=" $R2
	${IfNot} ${Errors}
		${If} ${FileExists} "$R2"
			StrCpy $InstallMode 1
			StrCpy $RestoreZip "$R2"
		${EndIf}
	${EndIf}

	${IfNot} ${RunningX64}
		MessageBox MB_ICONSTOP "本安装包仅支持 64 位 Windows。" /SD IDOK
		Abort
	${EndIf}
	${IfNot} ${AtLeastWin10}
		MessageBox MB_ICONEXCLAMATION|MB_OKCANCEL "检测到系统版本低于 Windows 10，Reagent 可能无法正常运行。是否继续？" /SD IDOK IDOK +2
		Abort
	${EndIf}
	; 升级/重装：先停旧服务，再结束安装目录下所有残留进程（避免覆盖文件时弹窗）
	${If} ${FileExists} "$INSTDIR\bin\server-stop.cmd"
		nsExec::ExecToLog 'cmd /c "$INSTDIR\bin\server-stop.cmd"'
		Pop $0
	${EndIf}
	!insertmacro ReagentKillInstallDir

	; 覆盖安装：用安装包自带的 killall（按端口 8787/8001/8799 + 按可执行路径）再清一遍。
	; 旧实例可能装在别的目录（$INSTDIR 里还没有 killall.cmd），只靠上面那步杀不到，
	; 于是端口仍被占用、向导会要求用户手工停进程 —— 这里提前处理掉。
	!insertmacro ReagentPreCleanInstallDir

	; 端口占用提示（已自动尝试清理；仍被占用也不阻断安装）
	nsExec::ExecToStack 'cmd /c netstat -ano -p TCP | findstr /C:":${APP_PORT} " | findstr /I LISTENING'
	Pop $0
	Pop $1
	${If} $0 == 0
		MessageBox MB_ICONINFORMATION|MB_OK "端口 ${APP_PORT} 目前仍被占用（安装程序已尝试自动结束占用进程）。$\r$\n$\r$\n安装会继续；若装完打不开页面，请重启电脑，或结束占用该端口的程序后重试。$\r$\n$\r$\n也可以设置环境变量 WEB_PORT 使用其它端口。" /SD IDOK
	${EndIf}

FunctionEnd

; ---------------------------------------------------------------- 组件
Section "Reagent 运行环境（必需）" SEC_CORE
	SectionIn RO
	SetOutPath "$INSTDIR"
	SetOverwrite on

	; v0.6.9：先用安装包自带的 killall.cmd + killbypath.py 预处理。
	; 必须在第一条 File 之前执行，否则 runtime 里的 exe/dll 已被占用时
	; NSIS 会弹「不能打开要写入的文件」。
	!insertmacro ReagentPreCleanInstallDir
	SetOutPath "$INSTDIR"

	; 应用本体
	SetOutPath "$INSTDIR\app"
	File /r "${STAGE}\app\*.*"

	; 运行时：Node.js / JRE / pi
	; 运行时里的 .pyc/.pyd 可能被上一次运行的 python.exe 占用（甚至被安全软件扫描），
	; 这里用 try：写不进去就跳过（.pyc 下次启动会自动重建），不弹「不能打开要写入的文件」把安装卡死。
	SetOverwrite try
	SetOutPath "$INSTDIR\runtime"
	File /r "${STAGE}\runtime\*.*"
	SetOverwrite on

	; 启动脚本
	SetOutPath "$INSTDIR\bin"
	File /r "${STAGE}\bin\*.*"

	; 内置默认技能（首次启动同步到 %USERPROFILE%\.agents\skills）
	SetOutPath "$INSTDIR\skills"
	File /r "${STAGE}\skills\*.*"

	; 内置工具：每日签到（WorkBuddy / Qoder）
	SetOutPath "$INSTDIR\tools"
	File /r "${STAGE}\tools\*.*"

	; 内置模型服务（OpenAI 兼容，127.0.0.1:8001）
	; 升级安装：清理 1.5 及更早版本的独立 exe 残留（1.6 起为源码 + 内置 Python）
	Delete "$INSTDIR\codebuddy\CodeBuddy2API.exe"
	RMDir /r "$INSTDIR\codebuddy\_internal"
	SetOverwrite try
	SetOutPath "$INSTDIR\codebuddy"
	File /r "${STAGE}\codebuddy\*.*"
	SetOverwrite on

	; 桌面客户端外壳（Electron：内置 Chromium，独立窗口 + 托盘）
	SetOutPath "$INSTDIR\client"
	File /r "${STAGE}\client\*.*"

	SetOutPath "$INSTDIR"
	File "${ICON}"
	File "${STAGE}\README.txt"

	FileOpen $R8 "$TEMP\reagent-install.log" a
	FileWrite $R8 "STEP files-copied$\r$\n"
	FileClose $R8
	; 让内置 pi 能解析扩展依赖: app\extensions\node_modules -> runtime\pi\node_modules
	DetailPrint "链接依赖目录 ..."
	nsExec::ExecToLog 'cmd /c if exist "$INSTDIR\app\extensions\node_modules\" rmdir "$INSTDIR\app\extensions\node_modules"'
	Pop $0
	nsExec::ExecToLog 'cmd /c mklink /J "$INSTDIR\app\extensions\node_modules" "$INSTDIR\runtime\pi\node_modules"'
	Pop $0
	${If} $0 != 0
		DetailPrint "创建目录链接失败，改为复制依赖（较慢）..."
		nsExec::ExecToLog 'cmd /c xcopy /E /I /H /Y "$INSTDIR\runtime\pi\node_modules" "$INSTDIR\app\extensions\node_modules"'
		Pop $0
	${EndIf}

	FileOpen $R8 "$TEMP\reagent-install.log" a
	FileWrite $R8 "STEP junction-done$\r$\n"
	FileClose $R8
	; 数据目录（安装时选择，会话/项目/工作区/附件/授权都在这里）
	CreateDirectory "$DataDir"

	; 卸载后重装：把选中的备份包恢复到数据目录
	${If} $InstallMode == 1
		${If} $RestoreZip != ""
			${If} ${FileExists} "$RestoreZip"
				DetailPrint "恢复备份数据：$RestoreZip"
				; 已有数据先留一份，避免覆盖后找不回
				${If} ${FileExists} "$DataDir\web.db"
					DetailPrint "现有数据保留到 $DataDir.before-restore"
					RMDir /r "$DataDir.before-restore"
					nsExec::ExecToLog 'cmd /c xcopy "$DataDir" "$DataDir.before-restore" /E /I /H /Y >nul'
				${EndIf}
				InitPluginsDir
				RMDir /r "$PLUGINSDIR\restore"
				CreateDirectory "$PLUGINSDIR\restore"
				; 直接调用 tar（不要 cmd /c "..." 包一层：cmd 会把引号路径+参数解析坏）
				nsExec::ExecToStack '"$SYSDIR\tar.exe" -xf "$RestoreZip" -C "$PLUGINSDIR\restore"'
				Pop $0
				Pop $1
				${If} ${FileExists} "$PLUGINSDIR\restore\data\web.db"
					RMDir /r "$DataDir"
					nsExec::ExecToLog 'cmd /c xcopy "$PLUGINSDIR\restore\data" "$DataDir" /E /I /H /Y >nul'
					DetailPrint "数据已恢复"
					FileOpen $R9 "$TEMP\reagent-install.log" a
					FileWrite $R9 "restore OK from $RestoreZip$\r$\n"
					FileClose $R9
				${Else}
					FileOpen $R9 "$TEMP\reagent-install.log" a
					FileWrite $R9 "restore FAILED tar_exit=$0 out=$1$\r$\n"
					FileClose $R9
					MessageBox MB_ICONEXCLAMATION "备份包内容不正确或无法解压（缺少 data\web.db），已跳过数据恢复。" /SD IDOK
				${EndIf}
			${EndIf}
		${EndIf}
	${EndIf}

	FileOpen $R8 "$TEMP\reagent-install.log" a
	FileWrite $R8 "STEP datadir-done$\r$\n"
	FileClose $R8
	; 注册表
	WriteRegStr HKCU "Software\Reagent" "InstallDir" "$INSTDIR"
	WriteRegStr HKCU "Software\Reagent" "Version" "${VERSION}"
	WriteRegStr HKCU "Software\Reagent" "DataDir" "$DataDir"
	; 同时写入用户环境变量，供所有启动方式（快捷方式 / 自启 / 脚本）统一读到
	WriteRegExpandStr HKCU "Environment" "REAGENT_WEB_DATA_DIR" "$DataDir"
	; 不再广播 WM_SETTINGCHANGE（session 0 下可能阻塞；脚本都直接读注册表）
	WriteUninstaller "$INSTDIR\Uninstall.exe"
	FileOpen $R8 "$TEMP\reagent-install.log" a
	FileWrite $R8 "STEP uninstaller-written$\r$\n"
	FileClose $R8

	WriteRegStr   HKCU "${APP_UNINST_KEY}" "DisplayName"     "${APP_DISPLAY}"
	WriteRegStr   HKCU "${APP_UNINST_KEY}" "DisplayVersion"  "${VERSION}"
	WriteRegStr   HKCU "${APP_UNINST_KEY}" "DisplayIcon"     "$INSTDIR\reagent.ico"
	WriteRegStr   HKCU "${APP_UNINST_KEY}" "InstallLocation" "$INSTDIR"
	WriteRegStr   HKCU "${APP_UNINST_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
	WriteRegStr   HKCU "${APP_UNINST_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
	WriteRegDWORD HKCU "${APP_UNINST_KEY}" "NoModify" 1
	WriteRegDWORD HKCU "${APP_UNINST_KEY}" "NoRepair" 1
	${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
	IntFmt $0 "0x%08X" $0
	WriteRegDWORD HKCU "${APP_UNINST_KEY}" "EstimatedSize" "$0"

	; 把本机自签证书装进「当前用户 → 受信任的根证书颁发机构」，这样工作台的 HTTPS
	; 不再弹「您的连接不是私密连接 → 高级 → 继续前往」。
	; 注意：往 Root 存储加证书 Windows 一定会弹一次确认框，而且静默安装里会永久卡住，
	; 所以交互安装时才询问，/S 静默安装直接跳过（托盘菜单里可随时补做）。
	${IfNot} ${Silent}
		MessageBox MB_YESNO|MB_ICONQUESTION "是否让浏览器不再提示「连接不是私密连接」？$\r$\n$\r$\n会在当前用户证书存储里添加一张本机自签名证书，Windows 还会再弹一次确认框，点「是」即可。" IDNO +3
		DetailPrint "信任本机工作台证书 ..."
		nsExec::ExecToStack 'certutil.exe -user -addstore Root "$INSTDIR\app\ssl\reagent-ca.cer"'
		Pop $0
	${EndIf}


	FileOpen $R8 "$TEMP\reagent-install.log" a
	FileWrite $R8 "STEP registry-done$\r$\n"
	FileClose $R8
	; 开始菜单
	CreateDirectory "$SMPROGRAMS\${APP_NAME}"
	; 主入口：桌面 + 开始菜单第一项都指向桌面客户端，名称统一叫 ReAgent
	CreateShortCut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\client\ReAgent.exe" "" "$INSTDIR\reagent.ico" 0
	Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME} 工作台（桌面客户端）.lnk"
	; 删掉旧版本遗留的菜单项（0.8.0 及更早用「启动 Reagent」「打开工作台」命名）
	Delete "$SMPROGRAMS\${APP_NAME}\启动 ${APP_NAME}.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\打开工作台.lnk"
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\client\ReAgent.exe" "" "$INSTDIR\reagent.ico" 0
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\打开工作台（浏览器）.lnk" "cmd.exe" '/c "$INSTDIR\bin\open.cmd"' "$INSTDIR\reagent.ico" 0
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\停止服务.lnk" "cmd.exe" '/c "$INSTDIR\bin\server-stop.cmd" & pause' "$INSTDIR\reagent.ico" 0
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\重启服务.lnk" "cmd.exe" '/c "$INSTDIR\bin\server-restart.cmd" & pause' "$INSTDIR\reagent.ico" 0
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\使用说明.lnk" "notepad.exe" '"$INSTDIR\README.txt"'
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\诊断（启动异常时）.lnk" "cmd.exe" '/c "$INSTDIR\bin\diagnose.cmd"' "$INSTDIR\reagent.ico" 0
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\启动（显示窗口，排查用）.lnk" "cmd.exe" '/c "$INSTDIR\bin\server-start.cmd" & pause' "$INSTDIR\reagent.ico" 0
	Delete "$SMPROGRAMS\${APP_NAME}\CodeBuddy 管理面板.lnk"
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\模型管理面板.lnk" "http://127.0.0.1:8001/" "" "$INSTDIR\reagent.ico" 0
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\每日签到（积分领取）.lnk" "cmd.exe" '/c "$INSTDIR\bin\workbuddy-signin.cmd"' "$INSTDIR\reagent.ico" 0

	; 自动签到计划任务：只要用户登录过 CodeBuddy，每天静默领取积分（无需点击）
	; 注册失败不影响安装（企业策略可能禁止创建计划任务）
	nsExec::ExecToLog '"$INSTDIR\bin\signin-task.cmd" --ensure --force'
	; 公网隧道：注册公网地址（需要云网关可达；失败不影响本地使用）
	nsExec::ExecToLog '"$INSTDIR\runtime\node\node.exe" "$INSTDIR\bin\tunnel.mjs" --ensure'
	; 校验隧道程序是否还在：装完立刻被杀毒软件删掉的情况很常见（frpc 易被误判）
	${IfNot} ${FileExists} "$INSTDIR\bin\frpc.exe"
		DetailPrint "bin\frpc.exe 缺失，尝试从网关自动恢复 ..."
		nsExec::ExecToLog '"$INSTDIR\runtime\node\node.exe" "$INSTDIR\bin\tunnel.mjs" --repair'
	${EndIf}
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\数据目录.lnk" "cmd.exe" '/c "$INSTDIR\bin\datadir.cmd"' "$INSTDIR\reagent.ico" 0
	CreateShortCut "$SMPROGRAMS\${APP_NAME}\卸载 ${APP_NAME}.lnk" "$INSTDIR\Uninstall.exe" "" "$INSTDIR\reagent.ico" 0
	FileOpen $R8 "$TEMP\reagent-install.log" a
	FileWrite $R8 "STEP shortcuts-done$\r$\n"
	FileClose $R8
SectionEnd

Section "登录 Windows 时自动启动服务" SEC_AUTOSTART
	WriteRegStr HKCU "${APP_RUN_KEY}" "${APP_NAME}" '"$INSTDIR\client\ReAgent.exe" --hidden'
SectionEnd

Section "创建桌面快捷方式" SEC_DESKTOP
	; 真正的快捷方式在 SEC_CORE 里必定创建；这里保留空分区以兼容旧的组件选择记录
SectionEnd

; ---------------------------------------------------------------- 组件说明
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
	!insertmacro MUI_DESCRIPTION_TEXT ${SEC_CORE}      "Reagent 主程序，已内置 Node.js 22、Java 17 运行时与 pi 智能体，无需预装任何环境。"
	!insertmacro MUI_DESCRIPTION_TEXT ${SEC_AUTOSTART} "登录 Windows 后自动在后台启动 Reagent 服务（推荐）。"
	!insertmacro MUI_DESCRIPTION_TEXT ${SEC_DESKTOP}   "在桌面创建 Reagent 快捷方式。"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; ---------------------------------------------------------------- 卸载
; ============================================================================
;  卸载：数据怎么办
;   默认「备份到指定文件夹」——用户不看提示直接点「下一步 / 是」也不会丢数据。
;   重装时在安装向导里选择这个备份包即可恢复。
; ============================================================================
Function un.onInit
	StrCpy $UnBackupMode 0
	; 默认备份位置：桌面上一级（用户文档目录），不放在安装目录里
	StrCpy $RestoreZip "$DOCUMENTS\Reagent备份"
	IfSilent +3
	MessageBox MB_YESNO|MB_ICONQUESTION "确定要卸载 ${APP_DISPLAY} 吗？" /SD IDYES IDYES +2
	Abort
FunctionEnd

Function un.DataPage
	!insertmacro MUI_HEADER_TEXT "卸载前备份数据" "会话记录、项目工作区、上传附件都会保留——重装后可以直接导入。"
	nsDialogs::Create 1018
	Pop $0
	${If} $0 == error
		Abort
	${EndIf}

	${NSD_CreateLabel} 0 0 100% 28u "卸载会删除程序文件。你的数据（数据库、会话记录、项目工作区、上传附件）默认会被$\r$\n打包备份到下面这个文件夹，重装时可以直接导入，不会丢。"
	Pop $0

	${NSD_CreateRadioButton} 0 32u 100% 12u "备份数据到指定文件夹（推荐）"
	Pop $ModeFirstRadio
	SendMessage $ModeFirstRadio ${BM_SETCHECK} ${BST_CHECKED} 0

	${NSD_CreateDirRequest} 10u 46u -32u 13u "$RestoreZip"
	Pop $RestoreZipInput
	${NSD_CreateBrowseButton} -20u 46u 20u 13u "浏览..."
	Pop $RestoreBrowseBtn
	${NSD_OnClick} $RestoreBrowseBtn un.OnBrowseBackupDir

	${NSD_CreateRadioButton} 0 64u 100% 12u "不备份，直接删除数据（不可恢复）"
	Pop $ModeRestoreRadio

	${NSD_CreateLabel} 10u 82u 100% 20u "备份文件名形如 reagent-data-<时间>.zip。重装时在安装向导第一页选「卸载后重新安装」并选中它即可恢复。"
	Pop $0

	nsDialogs::Show
FunctionEnd

Function un.OnBrowseBackupDir
	${NSD_GetText} $RestoreZipInput $0
	nsDialogs::SelectFolderDialog "选择数据备份存放文件夹" "$0"
	Pop $0
	${If} $0 != error
		${NSD_SetText} $RestoreZipInput "$0"
	${EndIf}
FunctionEnd

Function un.DataPageLeave
	SendMessage $ModeRestoreRadio ${BM_GETCHECK} 0 0 $0
	${If} $0 == ${BST_CHECKED}
		StrCpy $UnBackupMode 1
		; 选了「直接删除」再确认一次（避免手滑）
		MessageBox MB_YESNO|MB_ICONEXCLAMATION "确定不备份、直接删除全部数据吗？删除后无法恢复。" /SD IDNO IDNO +2
		MessageBox MB_ICONSTOP "已取消卸载。" /SD IDOK
		Abort
	${Else}
		StrCpy $UnBackupMode 0
		${NSD_GetText} $RestoreZipInput $RestoreZip
		${If} $RestoreZip == ""
			StrCpy $RestoreZip "$DOCUMENTS\Reagent备份"
			${NSD_SetText} $RestoreZipInput "$RestoreZip"
		${EndIf}
	${EndIf}
FunctionEnd
Section "Uninstall"
	; v0.6.9：先把自带的清理工具解到 $PLUGINSDIR 并跑一遍，避免卸载时旧进程占文件
	!insertmacro ReagentPreCleanInstallDir

	; 读取安装时选择的数据目录（下面提示删除数据 / 保留数据时使用）
	ReadRegStr $DataDir HKCU "Software\Reagent" "DataDir"
	${If} $DataDir == ""
		StrCpy $DataDir "$LOCALAPPDATA\Reagent\data"
	${EndIf}

	; 静默卸载时留下诊断线索（便于排查数据备份/删除问题）
	FileOpen $R9 "$TEMP\reagent-uninstall.log" a
	FileWrite $R9 "===== uninstall start =====$\r$\n"
	FileWrite $R9 "DataDir=$DataDir$\r$\n"
	FileWrite $R9 "UnBackupMode=$UnBackupMode$\r$\n"
	FileWrite $R9 "RestoreZip=$RestoreZip$\r$\n"
	FileClose $R9

	DetailPrint "停止 Reagent 服务 ..."
	${If} ${FileExists} "$INSTDIR\bin\server-stop.cmd"
		nsExec::ExecToLog 'cmd /c "$INSTDIR\bin\server-stop.cmd"'
		Pop $0
		Sleep 600
	${EndIf}
	!insertmacro ReagentKillInstallDir

	; 移除安装时信任的本机证书（按主题名删除，避免残留信任根）
	nsExec::ExecToLog 'certutil.exe -user -delstore Root "ReAgent Local Workbench"'

	; 停止内置模型服务
	${If} ${FileExists} "$INSTDIR\bin\codebuddy-stop.cmd"
		nsExec::ExecToLog 'cmd /c "$INSTDIR\bin\codebuddy-stop.cmd"'
		Pop $0
	${EndIf}
	; ---- 数据：默认备份到用户指定文件夹（不删除，避免误删） ----
	;   注意：本块必须在删除安装目录「之前」执行，因为要用到 $INSTDIR\bin\backup-data.ps1
	${If} ${FileExists} "$DataDir\web.db"
		${If} $UnBackupMode == 0
			StrCpy $2 "$RestoreZip\reagent-data.zip"
			${If} ${FileExists} "$2"
				System::Call 'kernel32::GetTickCount() i .r4'
				StrCpy $2 "$RestoreZip\reagent-data-$4"
				StrCpy $2 "$2.zip"
			${EndIf}
			DetailPrint "备份数据到：$2"
			; 不要用 cmd /c "..." 包一层：cmd 会把「引号开头的程序路径 + 后续参数」解析坏（报"文件名…语法不正确"）
			nsExec::ExecToStack '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\bin\backup-data.ps1" -Source "$DataDir" -Dest "$2"'
			Pop $R8
			Pop $R7
			FileOpen $R9 "$TEMP\reagent-uninstall.log" a
			FileWrite $R9 "zip=$2$\r$\n"
			FileWrite $R9 "ps_exit=$R8$\r$\n"
			FileWrite $R9 "ps_out=$R7$\r$\n"
			FileClose $R9
			${If} ${FileExists} "$2"
				DetailPrint "数据已备份：$2"
				${If} $R8 == 0
					DetailPrint "备份完成，移除原数据目录"
					RMDir /r "$DataDir"
				${EndIf}
			${Else}
				; 备份失败：保守处理，保留数据目录，绝不删
				MessageBox MB_ICONEXCLAMATION "数据备份失败，已保留原始数据：$DataDir$\r$\n$\r$\n请手动拷贝该文件夹后删除。" /SD IDOK
			${EndIf}
		${Else}
			DetailPrint "按用户选择删除数据：$DataDir"
			RMDir /r "$DataDir"
		${EndIf}
	${EndIf}

	; 清理本工具创建的计划任务（每日签到）
	nsExec::ExecToLog 'cmd /c schtasks /Delete /TN "ReAgent-WorkBuddy-Signin" /F'
	nsExec::ExecToLog 'cmd /c schtasks /Delete /TN "ReAgent-WorkBuddy-GrowthPoll" /F'
	Pop $0
	DeleteRegValue HKCU "${APP_RUN_KEY}" "${APP_NAME}"
	DeleteRegValue HKCU "Environment" "REAGENT_WEB_DATA_DIR"
	DeleteRegKey HKCU "${APP_UNINST_KEY}"
	DeleteRegKey HKCU "Software\Reagent"

	Delete "$DESKTOP\${APP_NAME}.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME} 工作台（桌面客户端）.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\启动 ${APP_NAME}.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\打开工作台.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\停止服务.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\重启服务.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\使用说明.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\诊断（启动异常时）.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\启动（显示窗口，排查用）.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\模型管理面板.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\CodeBuddy 管理面板.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\每日签到（积分领取）.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\数据目录.lnk"
	Delete "$SMPROGRAMS\${APP_NAME}\卸载 ${APP_NAME}.lnk"
	RMDir "$SMPROGRAMS\${APP_NAME}"

	; 先移除 junction，避免递归删除 runtime\pi
	nsExec::ExecToLog 'cmd /c if exist "$INSTDIR\app\extensions\node_modules\" rmdir "$INSTDIR\app\extensions\node_modules"'
	Pop $0
	RMDir /r "$INSTDIR\app"
	RMDir /r "$INSTDIR\runtime"
	RMDir /r "$INSTDIR\bin"
	RMDir /r "$INSTDIR\skills"
	RMDir /r "$INSTDIR\tools"
	RMDir /r "$INSTDIR\codebuddy"
	Delete "$INSTDIR\reagent.ico"
	Delete "$INSTDIR\README.txt"
	Delete "$INSTDIR\Uninstall.exe"
	RMDir "$INSTDIR"
	RMDir /r "$INSTDIR"

SectionEnd
