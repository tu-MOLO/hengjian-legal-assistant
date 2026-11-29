@echo off
chcp 65001 >nul
setlocal EnableExtensions
rem 脚本位于 scripts\windows\，回到项目根目录再执行
cd /d "%~dp0..\.."
title 衡鉴 · 环境准备

set "AUTO_MODE="
if /i "%~1"=="--auto" set "AUTO_MODE=1"

echo ============================================
echo   轻量化合同审查与法律咨询辅助系统
echo   环境准备：虚拟环境 → 后端依赖 → 前端依赖 → 前端构建
echo ============================================
echo.

set "PY=%CD%\.venv\Scripts\python.exe"

rem ---------- 1/4 Python 环境 ----------
if not exist "%PY%" (
  echo [1/4] 未检测到 .venv，正在创建虚拟环境...
  where python >nul 2>nul
  if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.11+ 并加入 PATH。
    goto :fail
  )
  python -m venv .venv
  if errorlevel 1 goto :fail
) else (
  echo [1/4] Python 环境已就绪
)

rem ---------- 2/4 后端依赖 ----------
"%PY%" -c "import fastapi, uvicorn, pydantic_settings" >nul 2>nul
if errorlevel 1 (
  echo [2/4] 正在安装后端依赖...
  "%PY%" -m pip install --upgrade pip >nul 2>nul
  "%PY%" -m pip install -r backend\requirements.txt
  if errorlevel 1 goto :fail
) else (
  echo [2/4] 后端依赖已就绪
)

rem ---------- 3/4 前端依赖 ----------
where npm >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 npm，请先安装 Node.js 18+ 并加入 PATH。
  goto :fail
)
if not exist "frontend\node_modules" (
  echo [3/4] 正在安装前端依赖（npm install）...
  pushd frontend
  call npm install
  if errorlevel 1 (
    popd
    goto :fail
  )
  popd
) else (
  echo [3/4] 前端依赖已就绪
)

rem ---------- 4/4 构建前端 ----------
echo [4/4] 正在构建前端产物（约 20-30 秒）...
pushd frontend
call npm run build
if errorlevel 1 (
  popd
  goto :fail
)
popd
echo [4/4] 前端构建完成

echo.
echo   环境准备完成。以后双击桌面快捷方式「衡鉴」即可启动应用。
echo.
goto :end

:fail
echo.
echo [错误] 环境准备未完成，请根据上方提示处理后重试。
if not defined AUTO_MODE pause
exit /b 1

:end
if not defined AUTO_MODE pause
exit /b 0
