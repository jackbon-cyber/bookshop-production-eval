# -*- coding: utf-8 -*-
"""RetrieverAgent：语义召回 + 协同过滤 + 联网兜底 + 个性化加权重排。"""
import logging

import settings
from agent import llm, prompts, tools
from agent.parser import as_list, extract_json
from agent.tracing import traced
from common.utils import abs_url, truncate

logger = logging.getLogger("bookshop.retriever")

MAX_WEIGHT = 1.5  # 个性化加权上限，避免画像把结果压死


def merge_candidates(*groups) -> dict:
    """多路召回合并：key = book:<id> 或 ext:<title>"""
    pool = {}
    for name, items in groups:
        for item in items or []:
            key = f"book:{item.get('bookId')}" if item.get("bookId") else f"ext:{item.get('title')}"
            if key not in pool:
                book = dict(item)
                book["recall"] = {}
                pool[key] = book
            pool[key]["recall"][name] = round(float(item.get("score") or 0), 4)
    return pool


def score(book: dict, profile: dict, intent: str = "") -> float:
    """四路混合打分 + 画像加权（权重上限 1.5）"""
    recall = book.get("recall") or {}
    base = (
        0.5 * recall.get("vector", 0)
        + 0.15 * recall.get("keyword", 0)
        + 0.22 * recall.get("cf", 0)
        + 0.08 * recall.get("web", 0)
    )
    weight = 1.0
    cats = profile.get("topCategories") or []
    if cats and book.get("category") in cats:
        weight += 0.3
    tags = set(profile.get("topTags") or [])
    book_tags = set((book.get("tags") or "").replace("，", ",").split(","))
    if tags & book_tags:
        weight += 0.12 * len(tags & book_tags)
    rating = float(book.get("rating") or 0)
    if rating:
        weight += (rating - 4.0) * 0.2 if rating >= 4 else (rating - 4.0) * 0.06
    avg = profile.get("avgRating") or 0
    if avg and rating and abs(rating - avg) < 0.4:
        weight += 0.05
    difficulty = book.get("difficulty") or 0
    read = profile.get("readCount") or 0
    if difficulty and read == 0 and difficulty >= 4:
        weight -= 0.15  # 新读者降权硬核书
    if intent == "image_search" and recall.get("vector", 0) > 0.55:
        weight += 0.25  # 拍照搜书强依赖标题相似度
    weight = max(0.2, min(MAX_WEIGHT, weight))
    heat = float(book.get("heat") or 0)
    return round(base * weight + min(0.06, heat / 20000.0) + rating * 0.006, 4)


async def rule_reason(book: dict, profile: dict) -> str:
    recall = book.get("recall") or {}
    bits = []
    if recall.get("vector", 0) > 0.45:
        bits.append("与你的问题高度相关")
    if profile.get("topCategories") and book.get("category") in profile["topCategories"]:
        bits.append(f"命中你常读的「{book.get('category')}」")
    elif book.get("category"):
        bits.append(f"「{book.get('category')}」经典书目")
    if recall.get("cf", 0) > 0:
        bits.append("相似读者高分好评")
    if float(book.get("rating") or 0) >= 4.5:
        bits.append(f"评分 {book.get('rating')}")
    if not bits:
        bits.append(truncate(book.get("description") or "", 28) or "综合评分靠前")
    return "；".join(bits[:3])


@traced("retriever")
async def node_retriever(state: dict) -> dict:
    query = state.get("query") or ""
    profile = state.get("profile") or {}
    intent = state.get("intent") or "recommend"
    tool_calls = []

    search_query = query
    if intent == "image_search":
        from agent import multimodal

        search_query = multimodal.build_query(state.get("imageInfo") or {}, query)
        tool_calls.append({"tool": "build_query", "args": {"from": "imageInfo"}, "result": search_query})

    vector_hits = await tools.vector_search_books(search_query, settings.RETRIEVE_TOP_K + 4)
    tool_calls.append({"tool": "vector_search_books", "args": {"query": search_query},
                       "result": f"{len(vector_hits)} 本"})
    keyword = search_query.strip()
    keyword_hits = await tools.db_search_books(keyword) if keyword else []
    tool_calls.append({"tool": "db_search_books", "args": {"keyword": keyword}, "result": f"{len(keyword_hits)} 本"})
    cf_hits = await tools.collaborative_filter(state.get("userId")) if state.get("userId") else []
    tool_calls.append({"tool": "collaborative_filter", "args": {"user_id": state.get("userId")},
                       "result": f"{len(cf_hits)} 本"})

    pool = merge_candidates(("vector", vector_hits), ("keyword", keyword_hits), ("cf", cf_hits))
    if len(pool) < settings.RECOMMEND_MIN_LOCAL:
        web_hits = await tools.web_search_books(search_query)
        tool_calls.append({"tool": "web_search_books", "args": {"query": search_query},
                           "result": f"{len(web_hits)} 本"})
        pool.update(merge_candidates(("web", web_hits)))

    # 已在书架的书降权（避免重复推荐）
    shelf_ids = set()
    if state.get("userId"):
        shelf_ids = {i["bookId"] for i in (await tools.query_user_shelf(state["userId"]))["items"]}
    ranked = []
    for book in pool.values():
        value = score(book, profile, intent)
        if book.get("bookId") in shelf_ids:
            value *= 0.45
            book["onShelf"] = True
        book["finalScore"] = round(value, 4)
        ranked.append(book)
    ranked.sort(key=lambda b: -b["finalScore"])

    top_k = settings.RETRIEVE_TOP_K
    # 修复 DEF-035 根因：用户说「推荐 2 本」时不再固定吐 RETRIEVE_TOP_K 本，
    # 连大模型重排也按这个数量选，卡片与正文才能真一致
    want = tools.wanted_book_count(query)
    if want:
        top_k = min(top_k, want)
        tool_calls.append({"tool": "wanted_book_count", "args": {"query": query}, "result": f"{want} 本"})
    candidates = ranked[: max(top_k * 2, 8)]
    engine = "rule"
    reasons = {}
    if (
        settings.AGENT_ENABLE_LLM_RERANK
        and llm.llm_enabled()
        and candidates
    ):
        template = await prompts.get_prompt("recommend_rank")
        brief = [
            {"bookId": b.get("bookId"), "title": b.get("title"), "author": b.get("author"),
             "category": b.get("category"), "rating": b.get("rating"), "score": b.get("finalScore"),
             "desc": truncate(b.get("description"), 60)}
            for b in candidates
        ]
        system = prompts.render(
            template, candidates=str(brief), profile=str(profile), query=query, top_k=top_k
        )
        raw = await llm.aask(system, "输出 JSON。", json_mode=True)
        data = extract_json(raw) if raw else None
        picked = as_list(data.get("books") if isinstance(data, dict) else data)
        if picked:
            index = {b.get("bookId"): b for b in candidates if b.get("bookId")}
            reranked = []
            for item in picked:
                if not isinstance(item, dict):
                    continue
                book = index.get(item.get("bookId"))
                if book:
                    reasons[_reason_key(book)] = truncate(str(item.get("reason") or ""), 60)
                    reranked.append(book)
            for book in candidates:
                if book not in reranked:
                    reranked.append(book)
            if reranked:
                candidates, engine = reranked, "llm"
                tool_calls.append({"tool": "llm_rerank", "args": {"top_k": top_k}, "result": f"{len(reranked)} 本"})

    for book in candidates:
        key = _reason_key(book)
        if not reasons.get(key):
            reasons[key] = await rule_reason(book, profile)

    return {
        "candidates": candidates,
        "recommendations": build(candidates[:top_k], profile, reasons),
        "engine": engine,
        "done": (state.get("done") or []) + ["retriever"],
        "toolCalls": tool_calls,
    }


def _reason_key(book: dict):
    return book.get("bookId") or f"ext:{book.get('title')}"


def build(items: list, profile: dict, reasons: dict) -> list:
    out = []
    for book in items:
        out.append(
            {
                "bookId": book.get("bookId"),
                "title": book.get("title"),
                "author": book.get("author"),
                "category": book.get("category"),
                "rating": book.get("rating"),
                "pages": book.get("pages"),
                "cover": abs_url(book.get("cover") or f"/files/cover/{book.get('bookId') or 0}"),
                "score": book.get("finalScore"),
                "recall": book.get("recall"),
                "external": bool(book.get("external")),
                "reason": reasons.get(_reason_key(book)) or book.get("reason") or "",
            }
        )
    return out
