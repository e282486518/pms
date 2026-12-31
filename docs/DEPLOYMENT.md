# 部署指南：HTTPS / Nginx 反向代理与日志采集

本文说明如何把飞舟 PMS 部署在 **Nginx + HTTPS** 之后，并采集服务端日志（请求日志、异常堆栈、操作审计）。

## 1. 总体拓扑

```text
浏览器 / Agent ──HTTPS(443)──▶ Nginx（TLS 终止 + 反向代理）
                                   │ HTTP（仅内网 / 本机）
                                   ▼
                         飞舟 PMS（uvicorn :8000）
                           ├─ SQLite / MySQL
                           └─ 日志：stdout + LOG_FILE + audit_logs
```

- 应用只监听内网或本机，公网仅开放 Nginx 的 443（80 重定向到 443）。
- 应用已支持 `X-Request-ID` 响应头；请求日志与审计日志都会记录客户端 IP。
- Docker 镜像默认带 `--proxy-headers --forwarded-allow-ips=*`，由 Nginx 传入的 `X-Forwarded-For` 解析真实客户端 IP。**请确保 8000 端口不直接暴露公网**；若采用宿主机原生部署，可改为 `--forwarded-allow-ips=127.0.0.1`。

## 2. Nginx HTTPS 反向代理示例

前提：已通过 Let's Encrypt（certbot）或云厂商证书得到 `fullchain.pem` / `privkey.pem`。

```nginx
upstream pms_backend {
    server 127.0.0.1:8000;   # Docker 部署可改为容器名/内网 IP，如 pms:8000
    keepalive 32;
}

# HTTP → HTTPS
server {
    listen 80;
    listen [::]:80;
    server_name pms.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name pms.example.com;

    ssl_certificate     /etc/letsencrypt/live/pms.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/pms.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_prefer_server_ciphers off;

    # 图片上传接口限制 10MB，预留一点余量
    client_max_body_size 12m;

    location / {
        proxy_pass http://pms_backend;
        proxy_http_version 1.1;

        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID      $request_id;

        # SSE（/api/ai/chat）流式响应：关闭缓冲、延长超时
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
        proxy_set_header Connection "";
    }
}
```

说明：

- SSE 接口 `/api/ai/chat` 依赖 `proxy_buffering off` 与较长的 `proxy_read_timeout`，否则流式输出会被缓冲到结束才返回。
- 若需限制 API 访问来源，可在 `location /api/` 中增加 `allow` / `deny`；`/docs` 与 `/openapi.json` 如不对外可在 Nginx 层屏蔽。
- 应用侧建议设置 `CORS_ORIGINS=https://pms.example.com`（同域部署时也可保持默认）。
- 校验配置并热加载：

```bash
sudo nginx -t && sudo systemctl reload nginx
curl -I https://pms.example.com/api/health
# HTTP/1.1 200 OK ... 响应体：{"ok":true,"database":"ok"}
```

### 健康检查

`GET /api/health` 会执行一次数据库 `SELECT 1` 探测：

- 正常：`200 {"ok": true, "database": "ok"}`
- 数据库不可用：`503 {"ok": false, "database": "error"}`

可用于 Docker `HEALTHCHECK`（镜像已内置）、Kubernetes `livenessProbe` / `readinessProbe`，或 Nginx 主动健康检查 / 负载均衡摘除。

## 3. 日志体系

应用有三类日志，职责不同：

| 类型 | 内容 | 位置 | 查看方式 |
| --- | --- | --- | --- |
| 请求与异常日志 | 每个 `/api/*` 请求的方法、路径、状态码、耗时、用户、IP、Request ID；未处理异常堆栈 | stdout（容器日志）+ 可选 `LOG_FILE` | `docker logs`、日志文件、集中日志平台 |
| 操作审计日志 | 登录、业务流程增删改、成员管理、模型配置、令牌、上传、外部 Agent 等（含操作人、动作、详情、IP、请求 ID） | 数据库表 `audit_logs` | 管理员页面「管理 → 操作日志」或 `GET /api/audit-logs` |
| 启动 / 业务提示 | 启动、健康检查失败、登录成功/失败等 | stdout + 可选 `LOG_FILE` | 同上 |

### 3.1 写入日志文件并挂载

`backend/.env` 或环境变量配置：

```env
LOG_LEVEL=INFO
LOG_FILE=/app/backend/logs/pms.log   # Docker 部署；相对路径基于 backend/ 目录
```

`docker-compose.yml` 已默认配置命名卷 `pms-logs:/app/backend/logs` 与 `LOG_FILE`。如需直接挂载宿主机目录：

```bash
docker run -d --name feizhou-pms \
  -p 127.0.0.1:8000:8000 \
  -v /var/lib/pms/data:/app/backend/data \
  -v /var/log/pms:/app/backend/logs \
  -e LOG_LEVEL=INFO \
  -e LOG_FILE=/app/backend/logs/pms.log \
  feizhou-pms
```

> `logging_setup.py` 会自动创建日志文件所在目录；按天切割当前未内置，可通过 logrotate / 日志平台侧配置或挂载到集中采集容器处理。

### 3.2 集中日志采集（示例：Promtail / Fluent Bit / Filebeat）

方式一：挂载日志目录到采集容器（推荐，文件式采集）。

```yaml
# docker-compose 片段
services:
  pms:
    volumes:
      - /var/log/pms:/app/backend/logs
    environment:
      LOG_FILE: /app/backend/logs/pms.log

  promtail:
    image: grafana/promtail:3.0.0
    volumes:
      - /var/log/pms:/var/log/pms:ro
      - ./promtail.yml:/etc/promtail/config.yml:ro
    command: -config.file=/etc/promtail/config.yml
```

```yaml
# promtail.yml
server:
  http_listen_port: 9080
  grpc_listen_port: 0
positions:
  filename: /tmp/positions.yaml
clients:
  - url: http://loki:3100/loki/api/v1/push
scrape_configs:
  - job_name: pms
    static_configs:
      - targets: [localhost]
        labels:
          job: pms
          __path__: /var/log/pms/*.log
```

方式二：直接采集 Docker stdout（json-file 日志驱动）。

- `docker-compose.yml` 已配置 `json-file` 日志轮转（单文件 20MB、保留 5 个）。
- 可直接用 Fluent Bit / Filebeat 采集 `/var/lib/docker/containers/*/*-json.log`，或改用 `fluentd` / `awslogs` 驱动。
- 请求日志行以 `GET /api/... -> 200 12ms user=1 ip=... request_id=...` 格式输出，可据此提取状态码、耗时、用户 ID 做告警与看板。

### 3.3 操作审计日志说明

- 业务操作经 `ops.log_activity` 自动写入 `audit_logs`；登录 / 成员管理 / 模型设置 / 令牌 / 图片上传 / AI 会话等显式写入；未被显式覆盖的写请求由中间件兜底记录，保证可审计。
- 仅管理员可访问「操作日志」页面与 `GET /api/audit-logs`；普通成员返回 403。
- 审计日志存储在数据库中，长期运行会持续增长；当前未内置自动清理，可按需定期归档/清理 `audit_logs` 旧数据（后续优化项与 Alembic 迁移一并处理）。
- 日志不会记录密码、API Key 明文；模型设置仅记录是否更新/清除 Key。
