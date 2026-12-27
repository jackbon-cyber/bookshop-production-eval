# -*- coding: utf-8 -*-
"""PlannerAgent：解析「N周/N天/N分钟/N本」，按 ~1 页/分钟切分逐日任务。"""
import logging

import settings
from agent import llm, prompts, tools
from agent.parser import as_int, extract_json
from agent.tracing import traced
from common.utils import truncate

logger = logging.getLogger("bookshop.planner")


async def resolve_books(state: dict) -> list:
    """计划聚焦 ≤3 本：优先本轮推荐结果 → 书架想读/在读 → 语义检索"""
    picked = []
    for item in state.get("recommendations") or []:
        if item.get("bookId") and not item.get("external"):
            picked.append(item)
        if len(picked) >= settings.PLAN_MAX_BOOKS:
            break
    if picked:
        return picked
    user_id = state.get("userId")
    if user_id:
        shelf = await tools.query_user_shelf(user_id)
        for status in ("reading", "want"):
            for item in shelf["items"]:
                if item["status"] == status and item.get("bookId"):
                    books = await tools.db_search_books(item["title"])
                    picked.append(books[0] if books else {"bookId": item["bookId"], "title": item["title"],
                                                          "author": item.get("author"), "pages": 0})
                if len(picked) >= settings.PLAN_MAX_BOOKS:
                    break
            if len(picked) >= settings.PLAN_MAX_BOOKS:
                break
    if picked:
        return picked
    hits = await tools.vector_search_books(state.get("query") or "好书", settings.PLAN_MAX_BOOKS)
    return hits[: settings.PLAN_MAX_BOOKS]


@traced("planner")
async def node_planner(state: dict) -> dict:
    query = state.get("query") or ""
    user_id = state.get("userId")
    tool_calls = []
    hints = await tools.parse_plan_request(query)
    tool_calls.append({"tool": "parse_plan_request", "args": {"query": truncate(query, 40)}, "result": hints})

    books = await resolve_books(state)
    books = books[: settings.PLAN_MAX_BOOKS]
    tool_calls.append({"tool": "resolve_books", "args": {}, "result": [b.get("title") for b in books]})
    if not books:
        return {
            "plan": {"error": "没有找到可用于规划的书目，请先说明想读的书名"},
            "engine": "rule",
            "done": (state.get("done") or []) + ["planner"],
            "toolCalls": tool_calls,
        }

    days = max(settings.PLAN_MIN_DAYS, min(settings.PLAN_MAX_DAYS, hints["days"]))
    daily_minutes = hints["dailyMinutes"]
    engine = "rule"

    if llm.llm_enabled():
        model = llm.get_chat_model()
        if model is not None:
            try:
                template = await prompts.get_prompt("plan_generate")
                brief = [{"bookId": b.get("bookId"), "title": b.get("title"), "pages": b.get("pages")} for b in books]
                system = prompts.render(
                    template, query=query, books=str(brief), hints=str(hints),
                    max_books=settings.PLAN_MAX_BOOKS, min_days=settings.PLAN_MIN_DAYS,
                    max_days=settings.PLAN_MAX_DAYS,
                )
                raw = await llm.aask(system, "输出 JSON。", json_mode=True)
                data = extract_json(raw) if raw else None
                if isinstance(data, dict) and data.get("tasks"):
                    raw_tasks = [
                        {
                            "dayIndex": as_int(task.get("dayIndex"), 1),
                            "date": str(task.get("date") or ""),
                            "bookId": task.get("bookId"),
                            "bookTitle": task.get("bookTitle") or "",
                            "pages": as_int(task.get("pages"), 20),
                            "minutes": as_int(task.get("minutes"), daily_minutes),
                            "task": truncate(str(task.get("task") or ""), 100),
                        }
                        for task in data["tasks"][: days * len(books) * 2]
                    ]
                    # 修复 DEF-013：dayIndex/date 统一收敛到计划周期内，总时长＝任务之和
                    tasks, days, total_minutes = tools.normalize_tasks(raw_tasks, days, daily_minutes)
                    plan = {
                        "name": str(data.get("name") or "我的阅读计划")[:40],
                        "days": days,
                        "dailyMinutes": daily_minutes,
                        "totalMinutes": total_minutes,
                        "tasks": tasks,
                        "books": books,
                    }
                    engine = "llm"
                    saved = await tools.save_reading_plan(
                        user_id, plan["name"], ",".join(str(b.get("bookId")) for b in books if b.get("bookId")),
                        plan["days"], plan["dailyMinutes"], tasks, goal=query, source="llm",
                    )
                    plan.update(saved)
                    tool_calls.append({"tool": "save_reading_plan", "args": {"planId": saved.get("planId")},
                                       "result": f"{saved.get('savedTasks')} 个任务"})
                    return {"plan": plan, "engine": engine, "done": (state.get("done") or []) + ["planner"],
                            "toolCalls": tool_calls}
            except Exception as exc:
                logger.info("llm plan failed, fallback rule: %s", exc)

    # 规则排期
    tasks = await tools.build_daily_tasks(books, days, daily_minutes)
    name = f"{days} 天读完《{books[0].get('title')}》" if len(books) == 1 else \
        f"{days} 天共读 {len(books)} 本"
    saved = await tools.save_reading_plan(
        user_id, name, ",".join(str(b.get("bookId")) for b in books if b.get("bookId")),
        days, daily_minutes, tasks, goal=query, source="rule",
    )
    tool_calls.append({"tool": "build_daily_tasks", "args": {"days": days, "dailyMinutes": daily_minutes},
                       "result": f"{len(tasks)} 个任务"})
    tool_calls.append({"tool": "save_reading_plan", "args": {"planId": saved.get("planId")},
                       "result": f"{saved.get('savedTasks')} 个任务"})
    plan = {
        "name": name,
        "days": days,
        "dailyMinutes": daily_minutes,
        "tasks": tasks,
        "books": books,
        **saved,
    }
    return {"plan": plan, "engine": engine, "done": (state.get("done") or []) + ["planner"],
            "toolCalls": tool_calls}