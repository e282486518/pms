#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if [ -x ".venv/bin/python" ]; then PY=".venv/bin/python"; fi
if [ -x "backend/.venv/bin/python" ]; then PY="backend/.venv/bin/python"; fi

if ! "$PY" -c "import fastapi, uvicorn, sqlalchemy" >/dev/null 2>&1; then
  echo "[轻舟 PMS] 尚未安装后端依赖，请先执行："
  echo "  python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt"
  exit 1
fi

if [ ! -f "frontend/dist/index.html" ]; then
  echo "[轻舟 PMS] 未找到前端构建产物，正在安装依赖并构建，请稍候..."
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi

echo "[轻舟 PMS] 正在启动：http://127.0.0.1:8000 （Ctrl+C 停止）"
cd backend
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
