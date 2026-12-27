# -*- coding: utf-8 -*-
"""运营大屏"""
import logging
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends

from agent import llm, vectorstore
from common.deps import require_admin
from common.response import ok
from models import (AgentRunLog, Book, ChatMessage, MemoryRecord, Notice, PlanTask, ReadingPlan,
                    Shelf, User)

logger = logging.getLogger("bookshop.dashboard")

router = APIRouter(prefix="/dashboard", tags=["大屏"])


@router.get("/overview")
async def overview(_: dict = Depends(require_admin)):
    since = datetime.now() - timedelta(days=7)
    books = await Book.all()
    shelves = await Shelf.all()
    plans = await ReadingPlan.all()
    chats = await ChatMessage.filter(createTime__gte=since)
    config = await llm.load_config()

    category_counter = Counter(b.category or "未分类" for b in books)
    shelf_counter = Counter(s.status or "want" for s in shelves)
    plan_counter = Counter(p.status or "running" for p in plans)
    intent_counter = Counter(c.intent or "chat" for c in chats if c.role == "user")

    trend = []
    # 性能修复 DEF-039 同类项：7 次全表查询改为一次窗口查询 + 内存分组
    day_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6)
    recent = await ChatMessage.filter(role="user", createTime__gte=day_start).values("userId", "createTime")
    day_count, day_users = Counter(), {}
    for row in recent:
        created = row["createTime"]
        if not created:
            continue
        day = created.strftime("%Y-%m-%d")
        day_count[day] += 1
        day_users.setdefault(day, set()).add(row["userId"])
    for offset in range(6, -1, -1):
        day = (day_start + timedelta(days=offset)).strftime("%Y-%m-%d")
        trend.append({"date": day[5:], "count": day_count.get(day, 0),
                      "users": len(day_users.get(day, ()))})

    hot = sorted(books, key=lambda b: (-(b.heat or 0), -(b.rating or 0)))[:8]
    logs = await AgentRunLog.filter(createTime__gte=since)
    node_counter = Counter(r.node for r in logs)
    engine_counter = Counter(r.engine or "rule" for r in logs)
    node_cost = {}
    for row in logs:
        node_cost.setdefault(row.node, []).append(row.costMs or 0)

    return ok({
        "kpi": {
            "books": len(books),
            "readers": await User.all().count(),
            "shelfRecords": len(shelves),
            "plans": len(plans),
            "planTasks": await PlanTask.all().count(),
            "tasksChecked": await PlanTask.filter(checked=1).count(),
            "chats7d": len([c for c in chats if c.role == "user"]),
            "messages": await ChatMessage.all().count(),
            "memories": await MemoryRecord.all().count(),
            "notices": await Notice.all().count(),
            "avgRating": round(sum(b.rating or 0 for b in books) / len(books), 2) if books else 0,
            "agentRuns": len({r.runId for r in logs}),
            "llmEnabled": llm.llm_enabled(config),
            "engine": "大模型 + 本地兜底" if llm.llm_enabled(config) else "本地规则引擎",
            "vector": vectorstore.get_store().stats(),
        },
        "categories": [{"name": k, "value": v} for k, v in category_counter.most_common(12)],
        "shelf": [{"name": k, "value": v} for k, v in shelf_counter.items()],
        "plans": [{"name": k, "value": v} for k, v in plan_counter.items()],
        "intents": [{"name": k, "value": v} for k, v in intent_counter.most_common(8)],
        "trend": trend,
        "hot": [
            {"id": b.id, "title": b.title, "author": b.author, "category": b.category,
             "rating": b.rating, "heat": b.heat or 0, "cover": b.cover or f"/files/cover/{b.id}"}
            for b in hot
        ],
        "nodes": [
            {"node": name, "count": node_counter.get(name, 0),
             "avgMs": round(sum(node_cost[name]) / len(node_cost[name]), 1) if node_cost.get(name) else 0}
            for name in ["supervisor", "profile", "retriever", "planner", "multimodal", "reviewer"]
        ],
        "engines": [{"name": k, "value": v} for k, v in engine_counter.items()],
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
