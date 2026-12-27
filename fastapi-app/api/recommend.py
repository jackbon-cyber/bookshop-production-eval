# -*- coding: utf-8 -*-
"""推荐：/recommend/ask（一次性，不落会话）、/recommend/personal（结合书架）"""
import logging

from fastapi import APIRouter, Depends, Query

from agent import tools
from agent.graph import run_agent
from common.deps import current_user
from common.response import ok
from common.utils import abs_url, clean_text, truncate

logger = logging.getLogger("bookshop.recommend")

router = APIRouter(prefix="/recommend", tags=["推荐"])


def _cards(items: list) -> list:
    out = []
    for item in items:
        out.append(
            {
                "bookId": item.get("bookId"),
                "title": item.get("title"),
                "author": item.get("author"),
                "category": item.get("category"),
                "rating": item.get("rating"),
                "pages": item.get("pages"),
                "cover": abs_url(item.get("cover") or f"/files/cover/{item.get('bookId') or 0}"),
                "reason": item.get("reason") or "",
                "score": item.get("finalScore") or item.get("score"),
                "recall": item.get("recall"),
                "external": bool(item.get("external")),
            }
        )
    return out


@router.post("/ask")
async def ask(body: dict, me=Depends(current_user)):
    """一次性提问：跑一遍完整 Agent 协作，不写 chat_message"""
    from agent import llm

    query = clean_text(body.get("query") or body.get("question") or "", 300, "提问")
    user_id = (me or {}).get("id") if (me or {}).get("role") == "reader" else None
    session_id = str(body.get("sessionId") or "recommend-once").strip()[:64] or "recommend-once"
    result = await run_agent(query, user_id, session_id, body.get("image"))
    recommendations = _cards(result["recommendations"])
    summary = truncate(result["answer"], 600)
    return ok({
        "query": query,
        "intent": result["intent"],
        "answer": summary,
        "recommendations": recommendations,
        "plan": {k: result["plan"].get(k) for k in ("planId", "name", "days", "dailyMinutes", "tasks", "totalMinutes")}
        if result.get("plan") else {},
        "profile": result.get("profile") or {},
        "trace": result["trace"],
        "engine": "llm" if llm.llm_enabled() else "rule",
        "costMs": result["costMs"],
    })


@router.get("/personal")
async def personal(limit: int = Query(6, ge=1, le=20), me=Depends(current_user)):
    """个性化推荐：画像加权 + 语义 + 协同过滤"""
    user_id = (me or {}).get("id") if (me or {}).get("role") == "reader" else None
    profile = await tools.query_user_preferences(user_id) if user_id else {
        "topCategories": [], "topTags": [], "avgRating": 0, "readCount": 0,
        "style": "游客：按语义相关度与评分推荐", "categoryWeights": {},
    }
    query = " ".join((profile.get("topCategories") or []) + (profile.get("topTags") or [])[:3]) or "高分好书"
    vector_hits = await tools.vector_search_books(query, limit * 2)
    cf_hits = await tools.collaborative_filter(user_id, limit) if user_id else []
    from agent.nodes.retriever import merge_candidates, rule_reason, score

    pool = merge_candidates(("vector", vector_hits), ("cf", cf_hits))
    shelf_ids = set()
    if user_id:
        shelf_ids = {i["bookId"] for i in (await tools.query_user_shelf(user_id))["items"]}

    ranked = []
    for book in pool.values():
        value = score(book, profile, "recommend")
        if book.get("bookId") in shelf_ids:
            value *= 0.4
        book["finalScore"] = round(value, 4)
        ranked.append(book)
    ranked.sort(key=lambda b: -b["finalScore"])
    top = ranked[:limit]
    for book in top:
        book["reason"] = await rule_reason(book, profile)
    return ok({"profile": profile, "query": query, "list": _cards(top), "shelfHit": len(shelf_ids)})
