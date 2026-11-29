' 衡鉴 · 法律智能辅助系统 —— 桌面双击入口
' 用 pythonw 启动，全程无命令行窗口
Option Explicit
Dim shell, fso, root, launcher
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

root = fso.GetParentFolderName(WScript.ScriptFullName)
launcher = root & "\desktop.py"

If Not fso.FileExists(launcher) Then
    MsgBox "未找到 desktop.py，请将快捷方式保留在原项目目录。", 16, "衡鉴"
    WScript.Quit 1
End If

shell.CurrentDirectory = root
shell.Run """" & root & "\.venv\Scripts\pythonw.exe"" """ & launcher & """", 0, False
