Option Explicit
' Autostart hook: start Reagent server in background without opening a browser.
' Output is captured in %LOCALAPPDATA%\Reagent\data\start.log for troubleshooting.
Dim fso, sh, root, bgCmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")

root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
bgCmd = root & "\bin\start-background.cmd"

sh.Run "cmd /c """ & bgCmd & """", 0, False
