# syntax=docker/dockerfile:1

# ---------- 阶段 1：构建前端 ----------
FROM node:20-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 阶段 2：后端运行 ----------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app/backend

# 后端依赖
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# 后端代码
COPY backend/app ./app

# 构建好的前端静态资源（app/main.py 约定路径：/app/frontend/dist）
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist

# SQLite 默认数据目录：生产建议挂载数据卷，或通过 DATABASE_URL 使用 MySQL
RUN mkdir -p /app/backend/data
VOLUME ["/app/backend/data"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

# 环境变量（按需通过 docker run -e 或 docker compose 注入）：
#   DATABASE_URL、APP_TZ、LOG_LEVEL、LOG_FILE、LLM_*、OSS_* 等，详见 backend/.env.example
# --proxy-headers / --forwarded-allow-ips=*：在 Nginx 等反向代理后正确记录客户端真实 IP（审计日志 / 请求日志）
# 注意：容器 8000 端口不要直接暴露到公网，仅由反向代理访问（详见 docs/DEPLOYMENT.md）
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
