#!/bin/sh
# 容器启动入口：先执行版本化迁移，再以单 worker 启动 API。
# APP_SECRET_KEY 的 fail-fast 由 settings.py 负责；此处只做显式提示。
set -eu

if [ -z "${APP_SECRET_KEY:-}" ]; then
    echo "FATAL: APP_SECRET_KEY is required (>=32 random chars)." >&2
    exit 1
fi

if [ "${UVICORN_WORKERS:-1}" != "1" ]; then
    echo "FATAL: single-instance architecture requires UVICORN_WORKERS=1." >&2
    exit 1
fi

echo "Applying Alembic migrations..."
alembic upgrade head

echo "Starting uvicorn with 1 worker..."
exec uvicorn main:app --host "${SERVER_HOST_BIND:-0.0.0.0}" --port "${SERVER_PORT:-9090}" --workers 1
