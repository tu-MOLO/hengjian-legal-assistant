' 衡鉴 · 法律智能辅助系统 —— 桌面双击入口
' 启动前自动检查环境与前端源码变更；需要时以可见窗口运行 准备环境.bat，完成后再无窗口启动
Option Explicit
Dim shell, fso, here, root, launcher, launcherPy, checkPy, distIndex, nodeModules, prepBat
Dim needSetup, rc, checkCmd, q
Dim srcDir, indexHtml, packageJson, viteConfig, buildTime, latestSrc

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(fso.GetParentFolderName(here))
launcher = here & "\desktop.py"
launcherPy = root & "\.venv\Scripts\pythonw.exe"
checkPy = root & "\.venv\Scripts\python.exe"
distIndex = root & "\frontend\dist\index.html"
nodeModules = root & "\frontend\node_modules"
srcDir = root & "\frontend\src"
indexHtml = root & "\frontend\index.html"
packageJson = root & "\frontend\package.json"
viteConfig = root & "\frontend\vite.config.ts"
prepBat = here & "\准备环境.bat"

Function LatestModified(folderPath)
    Dim fldr, f, subF, latest, subLatest
    Set fldr = fso.GetFolder(folderPath)
    latest = fldr.DateLastModified
    For Each f In fldr.Files
        If f.DateLastModified > latest Then latest = f.DateLastModified
    Next
    For Each subF In fldr.SubFolders
        If subF.DateLastModified > latest Then latest = subF.DateLastModified
        subLatest = LatestModified(subF.Path)
        If subLatest > latest Then latest = subLatest
    Next
    LatestModified = latest
End Function

If Not fso.FileExists(launcher) Then
    MsgBox "未找到 desktop.py，请确认 scripts\windows 目录下的文件完整。", 16, "衡鉴"
    WScript.Quit 1
End If

shell.CurrentDirectory = root

needSetup = False
If Not fso.FileExists(launcherPy) Then needSetup = True
If Not fso.FolderExists(nodeModules) Then needSetup = True
If Not fso.FileExists(distIndex) Then needSetup = True

If Not needSetup Then
    If Not fso.FileExists(checkPy) Then
        needSetup = True
    Else
        q = Chr(34)
        checkCmd = q & checkPy & q & " -c " & q & "import fastapi, uvicorn, pydantic_settings" & q
        rc = shell.Run(checkCmd, 0, True)
        If rc <> 0 Then needSetup = True
    End If
End If

' 前端源码比构建产物新时重新构建，避免双击启动仍是旧版
If Not needSetup Then
    If fso.FolderExists(srcDir) Then
        buildTime = fso.GetFile(distIndex).DateLastModified
        latestSrc = LatestModified(srcDir)
        If fso.FileExists(indexHtml) Then
            If fso.GetFile(indexHtml).DateLastModified > latestSrc Then latestSrc = fso.GetFile(indexHtml).DateLastModified
        End If
        If fso.FileExists(packageJson) Then
            If fso.GetFile(packageJson).DateLastModified > latestSrc Then latestSrc = fso.GetFile(packageJson).DateLastModified
        End If
        If fso.FileExists(viteConfig) Then
            If fso.GetFile(viteConfig).DateLastModified > latestSrc Then latestSrc = fso.GetFile(viteConfig).DateLastModified
        End If
        If latestSrc > buildTime Then needSetup = True
    End If
End If

If needSetup Then
    If Not fso.FileExists(prepBat) Then
        MsgBox "未找到 准备环境.bat，无法自动准备环境。", 16, "衡鉴"
        WScript.Quit 1
    End If
    rc = shell.Run("""" & prepBat & """ --auto", 1, True)
    If rc <> 0 Then
        MsgBox "环境准备未完成，请查看窗口中的提示后重试。", 16, "衡鉴"
        WScript.Quit 1
    End If
    If Not fso.FileExists(launcherPy) Or Not fso.FileExists(distIndex) Then
        MsgBox "环境准备已结束，但关键文件仍缺失，请手动运行 准备环境.bat。", 16, "衡鉴"
        WScript.Quit 1
    End If
End If

shell.Run """" & launcherPy & """ """ & launcher & """", 0, False
