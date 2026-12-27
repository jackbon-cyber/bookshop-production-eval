# -*- coding: utf-8 -*-
"""AI 运维：Agent 状态、运行日志、节点统计"""
import logging
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query

import settings
from agent import embedding, graph, llm, memory, tools, vectorstore
from common.deps import require_admin
from common.exception import BizError
from common.response import ok, page
from common.utils import json_loads, truncate
from models import AgentRunLog

logger = logging.getLogger("bookshop.agentops")

router = APIRouter(prefix="/agent", tags=["AI运维"])


@router.get("/status")
async def status(_: dict = Depends(require_admin)):
    config = await llm.load_config()
    embed = embedding.engine_info()
    return ok({
        "llmEnabled": llm.llm_enabled(config),
        "chatModel": config.get("chatModel") if llm.llm_enabled(config) else "本地规则引擎",
        "visionModel": config.get("visionModel") or "PIL 本地分析",
        "embedEngine": embed["display"],
        "embedInfo": embed,
        "vector": vectorstore.get_store().stats(),
        "nodes": ["supervisor", "profile", "retriever", "planner", "multimodal", "reviewer"],
        "tools": tools.tool_names(),
        "toolGroups": tools.TOOL_GROUPS,
        "compiled": graph.build_graph() is not None,
        "checkpointer": type(memory.get_checkpointer()).__name__,
        "maxRounds": settings.AGENT_MAX_ROUNDS,
        "degrade": {
            "route": "LLM 结构化输出" if llm.llm_enabled(config) else "关键词规则路由",
            "recommend": "LLM 二次重排 + 四路混合打分" if llm.llm_enabled(config) else "四路混合打分",
            "plan": "LLM 规划 + 规则排期" if llm.llm_enabled(config) else "规则排期（1 页/分钟，≤3 本）",
            "vision": "视觉大模型" if config.get("visionModel") else "PIL 尺寸/主色弱标签",
            "embedding": embed["display"],
        },
    })


@router.get("/logs")
async def logs(sessionId: str = Query(""), node: str = Query(""), runId: str = Query(""),
               pageNum: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
               me=Depends(require_admin)):
    query = AgentRunLog.all()
    if sessionId:
        query = query.filter(sessionId=sessionId)
    if node:
        query = query.filter(node=node)
    if runId:
        query = query.filter(runId=runId)
    total = await query.count()
    rows = await query.order_by("-createTime").offset((pageNum - 1) * pageSize).limit(pageSize)
    return ok(page([_row(r) for r in rows], total, pageNum, pageSize))


def _row(row: AgentRunLog) -> dict:
    return {
        "id": row.id, "runId": row.runId, "userId": row.userId, "sessionId": row.sessionId,
        "node": row.node, "intent": row.intent, "engine": row.engine, "costMs": row.costMs,
        "status": row.status, "error": row.error,
        "inputs": json_loads(row.inputs, {}), "outputs": json_loads(row.outputs, {}),
        "toolCalls": json_loads(row.toolCalls, []),
        "createTime": row.createTime.strftime("%Y-%m-%d %H:%M:%S") if row.createTime else None,
    }


@router.get("/logs/all")
async def logs_all(runId: str = Query(..., description="一次运行的 runId"),
                   _: dict = Depends(require_admin)):
    # 安全修复 DEF-004：运行日志含提示词与用户输入，必须管理员才能按 runId 拉全量
    rows = await AgentRunLog.filter(runId=runId).order_by("id")
    if not rows:
        raise BizError("未找到该运行记录", "404")
    steps = [_row(r) for r in rows]
    first = rows[0]
    return ok({
        "runId": runId, "userId": first.userId, "sessionId": first.sessionId,
        "intent": first.intent, "totalMs": sum(s["costMs"] or 0 for s in steps),
        "steps": steps,
        "nodes": [s["node"] for s in steps],
    })


@router.get("/stats")
async def stats(days: int = Query(7, ge=1, le=60), _: dict = Depends(require_admin)):
    since = datetime.now() - timedelta(days=days)
    rows = await AgentRunLog.filter(createTime__gte=since)
    node_counter = Counter(r.node for r in rows)
    engine_counter = Counter(r.engine or "rule" for r in rows)
    intent_counter = Counter(r.intent or "chat" for r in rows)
    cost = {}
    for row in rows:
        cost.setdefault(row.node, []).append(row.costMs or 0)
    errors = [r for r in rows if (r.status or "ok") != "ok"]
    return ok({
        "days": days,
        "total": len(rows),
        "runs": len({r.runId for r in rows}),
        "nodes": [{"node": name, "count": node_counter.get(name, 0),
                   "avgMs": round(sum(cost.get(name, [])) / len(cost[name]), 1) if cost.get(name) else 0,
                   "totalMs": sum(cost.get(name, []))}
                  for name in ["supervisor", "profile", "retriever", "planner", "multimodal", "reviewer"]],
        "engines": [{"name": k, "value": v} for k, v in engine_counter.items()],
        "intents": [{"name": k, "value": v} for k, v in intent_counter.items()],
        "errorCount": len(errors),
        "errorRate": round(len(errors) * 100 / len(rows), 2) if rows else 0,
        "recentErrors": [
            {"id": r.id, "node": r.node, "error": truncate(r.error or "", 120),
             "createTime": r.createTime.strftime("%m-%d %H:%M") if r.createTime else ""}
            for r in sorted(errors, key=lambda x: x.id, reverse=True)[:10]
        ],
    })
