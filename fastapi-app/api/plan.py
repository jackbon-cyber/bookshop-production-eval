# -*- coding: utf-8 -*-
"""阅读计划：生成 / 列表 / 详情 / 打卡 / 删除"""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Query

import settings
from agent import prompts, llm, tools
from agent.parser import as_int, extract_json
from common.deps import require_reader
from common.exception import BizError
from common.response import ok, page
from common.utils import abs_url, clean_text, need_id, need_number, truncate
from models import Book, PlanTask, ReadingPlan

logger = logging.getLogger("bookshop.plan")

router = APIRouter(prefix="/plan", tags=["阅读计划"])


def _plan_dict(plan: ReadingPlan, tasks: list = None) -> dict:
    data = {
        "id": plan.id,
        "name": plan.name,
        "goal": plan.goal,
        "bookIds": [int(x) for x in str(plan.bookIds or "").split(",") if str(x).strip().isdigit()],
        "days": plan.days,
        "dailyMinutes": plan.dailyMinutes,
        "totalMinutes": plan.totalMinutes,
        "progress": plan.progress or 0,
        "status": plan.status or "running",
        "source": plan.source or "api",
        "createTime": plan.createTime.strftime("%Y-%m-%d %H:%M") if plan.createTime else None,
    }
    if tasks is not None:
        data["taskCount"] = len(tasks)
        data["checkedCount"] = sum(
            1 for t in tasks if (t.get("checked") if isinstance(t, dict) else getattr(t, "checked", 0))
        )
    return data


async def _books(plans: list) -> dict:
    ids = set()
    for plan in plans:
        ids.update(_plan_dict(plan)["bookIds"])
    if not ids:
        return {}
    rows = await Book.filter(id__in=list(ids))
    return {
        b.id: {"id": b.id, "title": b.title, "author": b.author, "pages": b.pages,
               "cover": abs_url(b.cover or f"/files/cover/{b.id}")}
        for b in rows
    }


@router.post("/generate")
async def generate(body: dict, me=Depends(require_reader)):
    """说一句「两周读完这 3 本书」→ 自动生成逐日计划"""
    goal = clean_text(body.get("goal") or body.get("query") or "", 200, "目标")
    book_ids = body.get("bookIds") or []
    if isinstance(book_ids, str):
        book_ids = [x for x in book_ids.replace("，", ",").split(",") if x.strip()]
    if not isinstance(book_ids, (list, tuple)):
        raise BizError("bookIds 格式不合法", "400")
    # 修复 DEF-008：非法 ID / 天数 / 分钟数统一给 400，不再漏出 int() 报错
    valid_ids = [need_id(x, "图书ID") for x in book_ids if str(x).strip()]
    books = []
    if valid_ids:
        for book in await Book.filter(id__in=valid_ids):
            books.append({"bookId": book.id, "title": book.title, "author": book.author,
                          "pages": book.pages or 200, "category": book.category})
    if not books and goal:
        hits = await tools.vector_search_books(goal, 3)
        books = [{"bookId": h["bookId"], "title": h["title"], "author": h["author"],
                  "pages": h.get("pages") or 200, "category": h.get("category")} for h in hits[:3]]
    if not books:
        raise BizError("请先选择要读的书，或描述得具体一点", "400")

    hints = await tools.parse_plan_request(goal)
    days = int(need_number(body.get("days") or hints["days"], "天数", ge=1, le=settings.PLAN_MAX_DAYS,
                           integer=True, default=hints["days"]))
    daily_minutes = int(need_number(body.get("dailyMinutes") or hints["dailyMinutes"], "每日分钟",
                                    ge=5, le=600, integer=True, default=hints["dailyMinutes"]))
    name = clean_text(body.get("name") or "", 40, "计划名称") or (
        f"{days} 天读完《{books[0]['title']}》" if len(books) == 1 else f"{days} 天共读 {len(books)} 本"
    )

    tasks = await tools.build_daily_tasks(books, days, daily_minutes)
    engine = "rule"
    if llm.llm_enabled():
        try:
            template = await prompts.get_prompt("plan_generate")
            system = prompts.render(
                template, query=goal or name, books=str(books), hints=str(hints),
                max_books=len(books), min_days=1, max_days=60,
            )
            data = extract_json(await llm.aask(system, "输出 JSON。", json_mode=True) or "")
            if isinstance(data, dict) and data.get("tasks"):
                date_by_day = {t["dayIndex"]: t.get("date") for t in tasks}
                llm_tasks, index = [], {b["bookId"]: b for b in books}
                for task in data["tasks"][: days * len(books) * 2]:
                    book = index.get(task.get("bookId")) or books[0]
                    day = max(1, min(days, as_int(task.get("dayIndex"), 1)))
                    llm_tasks.append({
                        "dayIndex": day,
                        "date": date_by_day.get(day) or datetime.now().strftime("%Y-%m-%d"),
                        "bookId": book["bookId"], "bookTitle": book["title"],
                        "pages": as_int(task.get("pages"), 25),
                        "minutes": as_int(task.get("minutes"), daily_minutes),
                        "task": truncate(str(task.get("task") or f"读《{book['title']}》"), 100),
                    })
                if llm_tasks:
                    name, engine = str(data.get("name") or name)[:40], "llm"
                    tasks = llm_tasks
        except Exception as exc:
            logger.info("llm generate plan failed: %s", exc)

    saved = await tools.save_reading_plan(
        me["id"], name, ",".join(str(b["bookId"]) for b in books), days, daily_minutes,
        tasks, goal=goal or name, source="api" if engine == "rule" else "llm",
    )
    plan = await ReadingPlan.filter(id=saved["planId"]).first()
    return ok({"plan": _plan_dict(plan), "tasks": tasks, "books": books, "engine": engine}, "阅读计划已生成")


@router.get("/list")
async def plan_list(pageNum: int = Query(1, ge=1), pageSize: int = Query(10, ge=1, le=50),
                    me=Depends(require_reader)):
    query = ReadingPlan.filter(userId=me["id"])
    total = await query.count()
    rows = await query.order_by("-createTime").offset((pageNum - 1) * pageSize).limit(pageSize)
    book_map = await _books(rows)
    items = []
    for plan in rows:
        tasks = await PlanTask.filter(planId=plan.id).order_by("dayIndex").limit(200)
        data = _plan_dict(plan, list(tasks))
        data["books"] = [book_map.get(bid) for bid in data["bookIds"] if book_map.get(bid)]
        data["today"] = datetime.now().strftime("%Y-%m-%d")
        items.append(data)
    return ok(page(items, total, pageNum, pageSize))


@router.get("/detail/{plan_id}")
async def detail(plan_id: int, me=Depends(require_reader)):
    plan = await ReadingPlan.filter(id=plan_id, userId=me["id"]).first()
    if not plan:
        raise BizError("计划不存在", "404")
    tasks = await PlanTask.filter(planId=plan_id).order_by("dayIndex", "id")
    book_map = await _books([plan])
    grouped = {}
    for task in tasks:
        day = grouped.setdefault(task.dayIndex, {"dayIndex": task.dayIndex, "date": str(task.date or ""),
                                                 "tasks": [], "checked": 0})
        day["tasks"].append(
            {"id": task.id, "bookId": task.bookId, "bookTitle": task.bookTitle, "pages": task.pages,
             "minutes": task.minutes, "task": task.task, "checked": task.checked or 0,
             "checkTime": task.checkTime.strftime("%Y-%m-%d %H:%M") if task.checkTime else None}
        )
        if task.checked:
            day["checked"] += 1
    return ok({
        "plan": {**_plan_dict(plan, list(tasks)),
                 "books": [book_map.get(bid) for bid in _plan_dict(plan)["bookIds"] if book_map.get(bid)]},
        "days": [grouped[key] for key in sorted(grouped)],
        "today": datetime.now().strftime("%Y-%m-%d"),
    })


@router.put("/checkin/{task_id}")
async def checkin(task_id: int, body: dict = None, me=Depends(require_reader)):
    task = await PlanTask.filter(id=task_id, userId=me["id"]).first()
    if not task:
        raise BizError("任务不存在", "404")
    raw = (body or {}).get("checked")
    if raw is None:
        checked = 0 if task.checked else 1          # 不传则切换
    elif raw in (1, "1", True, "true"):
        checked = 1
    elif raw in (0, "0", False, "false", ""):
        checked = 0
    else:
        raise BizError("打卡状态只能是 0/1", "400")
    task.checked = checked
    task.checkTime = datetime.now() if checked else None
    await task.save()
    plan = await ReadingPlan.filter(id=task.planId).first()
    total = await PlanTask.filter(planId=task.planId).count()
    done = await PlanTask.filter(planId=task.planId, checked=1).count()
    progress = int(done * 100 / total) if total else 0
    if plan:
        plan.progress = progress
        plan.status = "finished" if progress >= 100 else "running"
        plan.updateTime = datetime.now()
        await plan.save()
    return ok({"checked": checked, "progress": progress, "done": done, "total": total},
              "打卡成功" if checked else "已取消打卡")


@router.delete("/delete/{plan_id}")
async def delete(plan_id: int, me=Depends(require_reader)):
    plan = await ReadingPlan.filter(id=plan_id, userId=me["id"]).first()
    if not plan:
        raise BizError("计划不存在", "404")
    await PlanTask.filter(planId=plan_id).delete()
    await plan.delete()
    return ok(None, "计划已删除")
