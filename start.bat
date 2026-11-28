@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title 衡鉴 · 法律智能辅助系统

echo ============================================
echo   轻量化合同审查与法律咨询辅助系统
echo   一键启动：环境检查 → 依赖安装 → 前端构建 → 后端服务
echo ============================================
echo.

set "PY=%CD%\.venv\Scripts\python.exe"

rem ---------- 1/5 Python 环境 ----------
if not exist "%PY%" (
  echo [1/5] 未检测到 .venv，正在创建虚拟环境...
  where python >nul 2>nul
  if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.11+ 并加入 PATH。
    goto :fail
  )
  python -m venv .venv
  if errorlevel 1 goto :fail
) else (
  echo [1/5] Python 环境已就绪
)

rem ---------- 2/5 后端依赖 ----------
"%PY%" -c "import fastapi, uvicorn, pydantic_settings" >nul 2>nul
if errorlevel 1 (
  echo [2/5] 正在安装后端依赖...
  "%PY%" -m pip install --upgrade pip >nul 2>nul
  "%PY%" -m pip install -r backend\requirements.txt
  if errorlevel 1 goto :fail
) else (
  echo [2/5] 后端依赖已就绪
)

rem ---------- 3/5 前端依赖 ----------
where npm >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 npm，请先安装 Node.js 18+ 并加入 PATH。
  goto :fail
)
if not exist "frontend\node_modules" (
  echo [3/5] 正在安装前端依赖（npm install）...
  pushd frontend
  call npm install
  if errorlevel 1 (
    popd
    goto :fail
  )
  popd
) else (
  echo [3/5] 前端依赖已就绪
)

rem ---------- 4/5 构建前端 ----------
echo [4/5] 正在构建前端产物（约 20-30 秒）...
pushd frontend
call npm run build
if errorlevel 1 (
  popd
  goto :fail
)
popd
echo [4/5] 前端构建完成

rem ---------- 5/5 释放端口并启动 ----------
netstat -ano | findstr "127.0.0.1:8000" | findstr "LISTENING" >nul
if not errorlevel 1 (
  echo [提示] 8000 端口已被占用，正在结束旧实例...
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr "127.0.0.1:8000" ^| findstr "LISTENING"') do taskkill /PID %%p /F >nul 2>nul
  timeout /t 1 >nul
)

echo [5/5] 正在启动后端服务...
if not defined LA_NO_BROWSER (
  start "" cmd /c "ping -n 3 127.0.0.1 >nul & start http://127.0.0.1:8000"
)
echo.
echo   访问地址: http://127.0.0.1:8000
echo   按 Ctrl+C 可停止服务。
echo.

cd backend
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto :fail
goto :end

:fail
echo.
echo [错误] 启动未完成，请根据上方提示处理后重试。
pause
exit /b 1

:end
pause
exit /b 0