# -*- coding: utf-8 -*-
"""AI 对话助手：多轮会话，一次提问触发一次完整 Agent 协作"""
import logging

from fastapi import APIRouter, Depends, Query

from agent import llm, memory
from agent.graph import run_agent
from agent.nodes.supervisor import INTENT_LABEL
from common.deps import current_user, require_admin, visitor_id
from common.exception import BizError
from common.response import ok
from common.utils import abs_url, clean_text, json_loads, truncate
from models import ChatMessage

logger = logging.getLogger("bookshop.chat")

router = APIRouter(prefix="/chat", tags=["对话"])


def _scope(me: dict, visitor: str, session_id: str):
    """会话归属隔离（安全修复 DEF-003 / DEF-010）。

    sys_admin 与 app_user 共用自增 ID 空间，非读者一律不占用 userId 维度，
    改为把身份写进 sessionId 前缀，避免管理员/游客之间串号。
    返回 (user_id, effective_session_id)；effective_session_id 为 None 表示无法归属，不落盘。
    """
    prefix = _prefix_of(me, visitor)
    if prefix is None and (me or {}).get("role") == "reader":
        return (me or {}).get("id"), session_id
    if prefix is None:
        return None, None
    return None, f"{prefix}{session_id}"[:64]


def _prefix_of(me: dict, visitor: str):
    role = (me or {}).get("role")
    if role == "admin":
        return f"adm-{(me or {}).get('id')}-"
    if role != "reader" and visitor:
        return f"vis-{visitor}-"
    return None


def _cards(items: list) -> list:
    return [
        {
            "bookId": b.get("bookId"), "title": b.get("title"), "author": b.get("author"),
            "category": b.get("category"), "rating": b.get("rating"),
            "cover": abs_url(b.get("cover") or f"/files/cover/{b.get('bookId') or 0}"),
            "reason": b.get("reason"), "score": b.get("score"), "external": b.get("external"),
        }
        for b in items
    ]


def _ref_cards(items: list) -> list:
    """修复 DEF-018：落盘只存相对路径与精简字段，读取时再拼外链（避免地址写死）"""
    return [
        {
            "bookId": b.get("bookId"), "title": b.get("title"), "author": b.get("author"),
            "category": b.get("category"), "rating": b.get("rating"),
            "cover": b.get("cover") or f"/files/cover/{b.get('bookId') or 0}",
            "reason": truncate(b.get("reason") or "", 120), "score": b.get("score"),
            "external": bool(b.get("external")),
        }
        for b in (items or [])[:8]
    ]


def _ref_plan(plan: dict) -> dict:
    if not plan:
        return {}
    tasks = plan.get("tasks") or []
    return {
        "planId": plan.get("planId"), "name": plan.get("name"), "days": plan.get("days"),
        "dailyMinutes": plan.get("dailyMinutes"), "totalMinutes": plan.get("totalMinutes"),
        "taskCount": len(tasks),
        "tasks": [{k: t.get(k) for k in ("dayIndex", "date", "bookTitle", "pages", "minutes")}
                  for t in tasks[:6]],
    }


def _ref_image(info: dict) -> dict:
    if not info:
        return {}
    return {k: info.get(k) for k in ("title", "author", "engine", "category") if info.get(k)}


def _hydrate(refs: dict) -> dict:
    """历史回显：把存库的相对路径还原为可访问链接"""
    for card in refs.get("cards") or []:
        card["cover"] = abs_url(card.get("cover") or "")
    if refs.get("image"):
        refs["imageUrl"] = abs_url(refs["image"])
    return refs


@router.post("/ask")
async def ask(body: dict, me=Depends(current_user), visitor: str = Depends(visitor_id)):
    # 安全修复 DEF-008/DEF-030 同类项：提问去标签并限长，避免超长文本直接进提示词与记忆表
    question = clean_text(body.get("question") or body.get("query") or "", 500, "提问")
    image = body.get("image") or ""
    if not question and not image:
        raise BizError("请输入问题或上传图片", "400")
    session_id = (body.get("sessionId") or "default").strip()[:32] or "default"
    user_id, sid = _scope(me, visitor, session_id)

    result = await run_agent(question or "帮我识别这张封面", user_id, sid or session_id, image)
    if sid is not None and (question or result.get("answer")):
        await memory.save_turn(
            user_id, sid, question or "（图片提问）", result["answer"], result["intent"],
            refs={"books": [b.get("bookId") for b in result["recommendations"]],
                  "cards": _ref_cards(result["recommendations"]),
                  "plan": _ref_plan(result.get("plan")),
                  "planId": (result.get("plan") or {}).get("planId"),
                  "image": image,
                  "imageInfo": _ref_image(result.get("imageInfo")),
                  "engine": "llm" if llm.llm_enabled() else "rule",
                  "costMs": result.get("costMs"), "nodes": len(result.get("trace") or [])},
            has_image=1 if image else 0,
        )
    return ok({
        "answer": result["answer"],
        "recommendations": _cards(result["recommendations"]),
        "plan": {k: (result.get("plan") or {}).get(k)
                 for k in ("planId", "name", "days", "dailyMinutes", "totalMinutes", "tasks", "books")}
        if result.get("plan") else {},
        "profile": result.get("profile") or {},
        "imageInfo": result.get("imageInfo") or {},
        "trace": result["trace"],
        "intent": result["intent"],
        "intentLabel": INTENT_LABEL.get(result["intent"], result["intent"]),
        "sessionId": session_id,
        "threadId": result["threadId"],
        "runId": result["runId"],
        "engine": "llm" if llm.llm_enabled() else "rule",
        "costMs": result["costMs"],
        "errors": result["errors"],
        "persisted": sid is not None,
    })


@router.get("/history")
async def history(sessionId: str = Query("default"), limit: int = Query(50, ge=1, le=200),
                  me=Depends(current_user), visitor: str = Depends(visitor_id)):
    user_id, sid = _scope(me, visitor, (sessionId or "default").strip()[:32] or "default")
    if sid is None:
        return ok({"sessionId": sessionId, "list": [], "total": 0})
    rows = await ChatMessage.filter(userId=user_id or 0, sessionId=sid).order_by("-createTime").limit(limit)
    items = []
    for row in reversed(rows):
        refs = _hydrate(json_loads(row.refs, {}) or {})
        items.append(
            {
                "id": row.id, "role": row.role, "content": row.content, "intent": row.intent,
                "hasImage": row.hasImage or 0, "refs": refs,
                "createTime": row.createTime.strftime("%Y-%m-%d %H:%M:%S") if row.createTime else None,
            }
        )
    return ok({"sessionId": sessionId, "list": items, "total": len(items)})


@router.get("/sessions")
async def sessions(limit: int = Query(20, ge=1, le=50),
                   me=Depends(current_user), visitor: str = Depends(visitor_id)):
    user_id, sid = _scope(me, visitor, "default")
    if sid is None:
        return ok([])
    prefix = None if user_id is not None else _prefix_of(me, visitor)
    rows = await memory.list_sessions(user_id, limit, prefix=prefix)
    # 回给前端的 sessionId 去掉内部前缀，保证它能原样传回 /history
    for item in rows:
        item["sessionId"] = _strip_prefix(item.get("sessionId") or "", prefix)
    return ok(rows)


def _strip_prefix(sid: str, prefix: str) -> str:
    if prefix and sid.startswith(prefix):
        return sid[len(prefix):] or "default"
    return sid


@router.delete("/clear")
async def clear(sessionId: str = Query(""), me=Depends(current_user),
                visitor: str = Depends(visitor_id)):
    user_id, sid = _scope(me, visitor, (sessionId or "default").strip()[:32] or "default")
    if sid is None:
        return ok({"deleted": 0}, "本次会话未保存，无需清理")
    prefix = None if user_id is not None else _prefix_of(me, visitor)
    deleted = await memory.clear_session(user_id, sid if sessionId else None, prefix=prefix)
    return ok({"deleted": deleted}, "会话已清空" if sessionId else "全部会话已清空")


@router.get("/trend")
async def trend(days: int = Query(7, ge=1, le=30), _: dict = Depends(require_admin)):
    """近 N 天对话趋势（仅管理端，安全修复 DEF-039：同时把 N 次查询台并成 1 次）"""
    from collections import defaultdict
    from datetime import datetime, timedelta

    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    rows = await ChatMessage.filter(role="user", createTime__gte=start).values("userId", "createTime")
    counts, users = defaultdict(int), defaultdict(set)
    for row in rows:
        created = row["createTime"]
        if not created:
            continue
        day = created.strftime("%Y-%m-%d")
        counts[day] += 1
        users[day].add(row["userId"])
    out = []
    for offset in range(days - 1, -1, -1):
        day = (start + timedelta(days=offset)).strftime("%Y-%m-%d")
        out.append({"date": day, "count": counts.get(day, 0), "users": len(users.get(day, set()))})
    return ok(out)
