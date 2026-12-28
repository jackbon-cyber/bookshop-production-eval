# 多阶段构建：前端静态资源 + Python 运行镜像
# 生产约束：单 worker；APP_SECRET_KEY 由部署方显式注入，镜像内不含任何密钥。
FROM node:20-alpine AS frontend
WORKDIR /build/vue
COPY vue/package.json vue/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY vue/ ./
RUN npm run build

FROM python:3.12-slim AS backend
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl libmagic1 && rm -rf /var/lib/apt/lists/*
COPY fastapi-app/requirements.lock /app/requirements.lock
RUN pip install --no-cache-dir -r requirements.lock
COPY fastapi-app/ /app/
COPY --from=frontend /build/vue/dist /app/web/dist
COPY recommendation_system.sql /app/recommendation_system.sql
COPY fastapi-app/sql/book_system.sql /app/book_system.sql
RUN chmod +x /app/deploy/entrypoint.sh
EXPOSE 9090
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
