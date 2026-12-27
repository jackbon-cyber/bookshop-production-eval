# -*- coding: utf-8 -*-
"""存活与就绪探针，供容器编排/负载均衡判断实例状态。"""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from tortoise import connections

from common.response import ok

router = APIRouter(tags=["系统"])

DB_CHECK_SQL = "SELECT 1"


@router.get("/healthz/live", include_in_schema=False)
async def liveness():
    """进程存活：不检查外部依赖，避免级联重启"""
    return JSONResponse(status_code=200, content={"status": "ok"})


@router.get("/healthz/ready", include_in_schema=False)
async def readiness():
    """就绪：检查数据库连通性；不泄露 DSN、凭据或堆栈"""
    try:
        conn = connections.get("default")
        await conn.execute_query(DB_CHECK_SQL)
        return JSONResponse(status_code=200, content={"status": "ready"})
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "database_unavailable"})
