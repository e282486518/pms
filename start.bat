@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if exist "backend\.venv\Scripts\python.exe" set "PY=backend\.venv\Scripts\python.exe"

"%PY%" -c "import fastapi, uvicorn, sqlalchemy" >nul 2>nul
if errorlevel 1 (
  if exist "%USERPROFILE%\.local\python312\python.exe" (
    set "PY=%USERPROFILE%\.local\python312\python.exe"
  )
)
"%PY%" -c "import fastapi, uvicorn, sqlalchemy" >nul 2>nul
if errorlevel 1 (
  echo [轻舟 PMS] 尚未安装后端依赖。
  echo 请先执行：
  echo   python -m venv .venv
  echo   .venv\Scripts\python -m pip install -r backend\requirements.txt
  exit /b 1
)

if not exist "frontend\dist\index.html" (
  echo [轻舟 PMS] 未找到前端构建产物，正在安装依赖并构建，请稍候...
  pushd frontend
  call npm install --no-audit --no-fund || (popd & exit /b 1)
  call npm run build || (popd & exit /b 1)
  popd
)

echo [轻舟 PMS] 正在启动：http://127.0.0.1:8000
echo 按 Ctrl+C 停止服务。
cd backend
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
