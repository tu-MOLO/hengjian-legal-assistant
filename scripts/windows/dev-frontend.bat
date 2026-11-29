@echo off
chcp 65001 >nul
setlocal EnableExtensions
rem 脚本位于 scripts\windows\，回到项目根目录再执行
cd /d "%~dp0..\.."
title 衡鉴 · 前端开发服务器

echo ============================================
echo   前端开发服务器（热更新）
echo   Frontend  http://127.0.0.1:5173
echo   Backend   http://127.0.0.1:8000
echo ============================================
echo.

where npm >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 npm，请先安装 Node.js 18+ 并加入 PATH。
  pause
  exit /b 1
)

if not exist "%CD%\.venv\Scripts\python.exe" (
  echo [提示] 尚未初始化后端环境，请先运行 scripts\windows\准备环境.bat 完成首次准备。
  pause
  exit /b 1
)

rem ---------- 后端未运行时自动拉起 ----------
netstat -ano | findstr "127.0.0.1:8000" | findstr "LISTENING" >nul
if errorlevel 1 (
  echo [提示] 未检测到后端服务，正在新窗口启动后端...
  start "衡鉴后端" /D "%CD%\backend" cmd /k "..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
  ping -n 4 127.0.0.1 >nul
) else (
  echo [提示] 后端服务已在运行。
)

rem ---------- 前端依赖 ----------
if not exist "frontend\node_modules" (
  echo [提示] 正在安装前端依赖（npm install）...
  pushd frontend
  call npm install
  if errorlevel 1 (
    popd
    pause
    exit /b 1
  )
  popd
)

rem ---------- 释放 5173 端口 ----------
netstat -ano | findstr "127.0.0.1:5173" | findstr "LISTENING" >nul
if not errorlevel 1 (
  echo [提示] 5173 端口已被占用，正在结束旧实例...
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr "127.0.0.1:5173" ^| findstr "LISTENING"') do taskkill /PID %%p /F >nul 2>nul
  timeout /t 1 >nul
)

if not defined LA_NO_BROWSER (
  start "" cmd /c "ping -n 3 127.0.0.1 >nul & start http://127.0.0.1:5173"
)

echo.
echo   按 Ctrl+C 可停止前端服务。
echo.
cd frontend
call npm run dev -- --host 127.0.0.1
pause