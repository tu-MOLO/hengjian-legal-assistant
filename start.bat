@echo off
chcp 65001 >nul
cd /d %~dp0
echo ============================================
echo  轻量化合同审查与法律咨询辅助系统
echo  启动后端（同时托管已构建前端）
echo  访问地址: http://127.0.0.1:8000
echo ============================================
if not exist ".venv\Scripts\python.exe" (
  echo [错误] 未找到 .venv，请先执行：
  echo   python -m venv .venv
  echo   .venv\Scripts\activate
  echo   pip install -r backend\requirements.txt
  pause
  exit /b 1
)
if not exist "frontend\dist\index.html" (
  echo [提示] 未检测到前端构建产物，将只提供后端 API。
  echo        如需完整界面，请先在 frontend 目录执行：npm install ^&^& npm run build
)
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause