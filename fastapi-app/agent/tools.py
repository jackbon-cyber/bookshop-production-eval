# -*- coding: utf-8 -*-
"""9 个 LangChain Tools，按 Agent 分组。

每个能力都是一个纯 async 函数（规则路径直接 await），再用 @tool 包装暴露给大模型。
"""
import json
import logging
from collections import Counter
from datetime import datetime, timedelta

import settings
from agent.parser import as_int
from common.utils import json_dumps, split_tags, truncate
from models import Book, PlanTask, ReadingPlan, Shelf, User

logger = logging.getLogger("bookshop.tools")


def _book_dict(book: Book) -> dict:
    return {
        "bookId": book.id,
        "title": book.title,
        "author": book.author,
        "category": book.category,
        "tags": book.tags,
        "rating": book.rating,
        "pages": book.pages,
        "difficulty": book.difficulty,
        "description": truncate(book.description, 120),
        "cover": book.cover,
    }


# ============================================================ ProfileAgent
async def query_user_shelf(user_id: int, status: str = "") -> dict:
    """读取读者书架（想读/在读/已读）"""
    if not user_id:
        return {"items": [], "total": 0, "byStatus": {}, "note": "游客无书架数据"}
    query = Shelf.filter(userId=user_id)
    if status:
        query = query.filter(status=status)
    rows = await query.order_by("-updateTime").limit(60)
    book_ids = [r.bookId for r in rows]
    books = {b.id: b for b in await Book.filter(id__in=book_ids)} if book_ids else {}
    items = []
    for row in rows:
        book = books.get(row.bookId)
        items.append(
            {
                "shelfId": row.id,
                "bookId": row.bookId,
                "title": book.title if book else "未知",
                "author": book.author if book else "",
                "category": book.category if book else "",
                "status": row.status,
                "rating": row.rating,
                "progress": row.progress,
                "comment": row.comment,
            }
        )
    by_status = Counter(r.status or "want" for r in rows)
    return {"items": items, "total": len(items), "byStatus": dict(by_status)}


async def query_user_preferences(user_id: int) -> dict:
    """统计书架推断偏好分类/标签/均分"""
    shelf = await query_user_shelf(user_id)
    items = shelf["items"]
    cats = Counter(i["category"] for i in items if i["category"])
    read_ids = [i["bookId"] for i in items]
    tags = Counter()
    for book in await Book.filter(id__in=read_ids) if read_ids else []:
        for tag in split_tags(book.tags or ""):
            tags[tag] += 1
    rated = [i["rating"] for i in items if i.get("rating")]
    profile = {
        "topCategories": [c for c, _ in cats.most_common(3)],
        "categoryWeights": dict(cats.most_common(6)),
        "topTags": [t for t, _ in tags.most_common(5)],
        "avgRating": round(sum(rated) / len(rated), 2) if rated else 0,
        "shelfSize": len(items),
        "readCount": sum(1 for i in items if i["status"] == "read"),
        "style": "",
    }
    profile["style"] = (
        f"偏好「{'、'.join(profile['topCategories']) or '综合阅读'}」，"
        f"常读书签 {'、'.join(profile['topTags'][:3]) or '暂无标签'}，"
        f"平均打分 {profile['avgRating'] or '—'}"
    )
    return profile


# ============================================================ RetrieverAgent
async def vector_search_books(query: str, top_k: int = settings.RETRIEVE_TOP_K) -> list:
    """RAG 语义召回（本地向量库）"""
    from agent import vectorstore

    hits = await vectorstore.search_books(query, top_k)
    out = []
    for hit in hits:
        book_id = hit.get("meta", {}).get("bookId")
        book = await Book.filter(id=book_id).first()
        if not book:
            continue
        item = _book_dict(book)
        item["score"] = round(hit["score"], 4)
        item["recall"] = "vector"
        out.append(item)
    return out


async def db_search_books(keyword: str = "", category: str = "", limit: int = 8) -> list:
    """关键词/分类精确检索（兜底召回）"""
    has_status = await Book.filter(status=1).count()
    query = Book.filter(status=1) if has_status else Book.all()
    if keyword:
        query = query.filter(title__contains=keyword) if not category else query.filter(
            title__contains=keyword, category=category
        )
    elif category:
        query = query.filter(category=category)
    rows = await query.order_by("-rating").limit(limit)
    out = []
    for book in rows:
        item = _book_dict(book)
        item["score"] = round(float(book.rating or 0) / 5, 4)
        item["recall"] = "keyword"
        out.append(item)
    return out


async def collaborative_filter(user_id: int, limit: int = 6) -> list:
    """User-Based 协同过滤：杰卡德相似度，取相似用户 ≥4 分且本人未读的书"""
    if not user_id:
        return []
    mine = await Shelf.filter(userId=user_id).all()
    mine_books = {s.bookId for s in mine}
    highRated = {s.bookId for s in mine if (s.rating or 0) >= settings.CF_MIN_RATING}
    base = highRated or mine_books
    if not base:
        return []
    others = await Shelf.filter(bookId__in=list(base)).exclude(userId=user_id)
    counter = Counter(o.userId for o in others)
    scores = {}
    for other_id, overlap in counter.items():
        other_rows = await Shelf.filter(userId=other_id).all()
        other_books = {r.bookId for r in other_rows}
        union = len(base | other_books) or 1
        jaccard = len(base & other_books) / union
        if jaccard <= 0:
            continue
        for row in other_rows:
            if (row.rating or 0) < settings.CF_MIN_RATING or row.bookId in mine_books:
                continue
            scores[row.bookId] = scores.get(row.bookId, 0) + jaccard
    top = sorted(scores.items(), key=lambda x: -x[1])[:limit]
    out = []
    for book_id, score in top:
        book = await Book.filter(id=book_id).first()
        if not book:
            continue
        item = _book_dict(book)
        item["score"] = round(min(1.0, score), 4)
        item["recall"] = "cf"
        item["cfScore"] = round(score, 4)
        out.append(item)
    return out


async def web_search_books(query: str, limit: int = 5) -> list:
    """联网兜底：OpenLibrary 查询（离线/失败返回空，不影响主流程）"""
    try:
        import httpx

        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(
                "https://openlibrary.org/search.json",
                params={"q": query, "limit": max(3, limit), "fields": "title,author_name,first_publish_year,cover_i,subject"},
            )
            resp.raise_for_status()
            docs = resp.json().get("docs", [])
    except Exception as exc:
        logger.info("web search unavailable: %s", exc)
        return []
    out = []
    for doc in docs[:limit]:
        cover_id = doc.get("cover_i")
        out.append(
            {
                "bookId": None,
                "title": (doc.get("title") or "")[:80],
                "author": ", ".join((doc.get("author_name") or [])[:2]),
                "category": "外部书目",
                "tags": "、".join((doc.get("subject") or [])[:3]),
                "rating": 0,
                "pages": 0,
                "description": f"出版年：{doc.get('first_publish_year') or '—'}（OpenLibrary 联网兜底）",
                "cover": f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else "",
                "score": 0.3,
                "recall": "web",
                "external": True,
            }
        )
    return out


# ============================================================ PlannerAgent
_CN_NUM = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def wanted_book_count(query: str) -> int:
    """从「推荐 3 本 / 给我两本 / 选五部」里取用户要的本数，取不到返回 0。

    修复 DEF-035 的根因：召回环节不看用户要几本，永远吐 RETRIEVE_TOP_K 本，
    所以正文与卡片数量天然对不上。「几本/一些」视为未指定，返回 0。
    """
    import re

    match = re.search(r"([0-9]+|[一二两三四五六七八九十])\s*(?:本|部|册|种)", query or "")
    if not match:
        return 0
    raw = match.group(1)
    value = int(raw) if raw.isdigit() else _CN_NUM.get(raw, 0)
    return max(0, min(value, 20))


async def parse_plan_request(query: str) -> dict:
    """解析「N周/N天/N分钟/N本」"""
    import re

    text = query or ""
    cn_map = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
              "八": 8, "九": 9, "十": 10, "半": 0.5}

    def num(pattern: str, default=None):
        match = re.search(pattern, text)
        if not match:
            return default
        raw = match.group(1)
        if raw in cn_map:
            return cn_map[raw]
        try:
            return float(raw)
        except ValueError:
            return default

    weeks = num(r"(?:([0-9]+|[一二两三四五六七八九十半]))\s*(?:个)?周") or num(r"(?:([0-9]+|[一二两三四五六七八九十半]))\s*星期")
    days = num(r"(?:([0-9]+|[一二两三四五六七八九十半]))\s*天")
    hours = num(r"(?:([0-9]+|[一二两三四五六七八九十半]))\s*(?:个)?小时")
    minutes = num(r"(?:([0-9]+|[一二两三四五六七八九十半]))\s*分钟")
    count = num(r"(?:([0-9]+|[一二两三四五六七八九十]))\s*本")
    total_days = int(weeks * 7) if weeks else (int(days) if days else 14)
    daily_minutes = int(hours * 60) if hours else (int(minutes) if minutes else settings.PLAN_DEFAULT_DAILY_MINUTES)
    return {
        "weeks": int(weeks) if weeks else None,
        "days": total_days,
        "dailyMinutes": max(5, daily_minutes),
        "bookCount": int(count) if count else None,
    }


async def build_daily_tasks(books: list, days: int, daily_minutes: int, start: str = None) -> list:
    """按每日时间预算切分逐日任务（修复 DEF-013：页数不再无视 dailyMinutes）"""
    days = max(settings.PLAN_MIN_DAYS, min(settings.PLAN_MAX_DAYS, int(days or 14)))
    daily_minutes = max(5, int(daily_minutes or settings.PLAN_DEFAULT_DAILY_MINUTES))
    per_minute = max(0.2, settings.PLAN_PAGES_PER_MINUTE)
    book_count = max(1, len(books))
    total_pages = sum(int(b.get("pages") or 200) for b in books) or 200 * book_count
    # 两个约束取小：按时间预算能读多少 / 要按期读完每天得读多少
    budget_pages = int(daily_minutes * per_minute)
    need_pages = -(-total_pages // days)  # 向上取整
    pages_per_day = max(book_count, min(budget_pages or need_pages, need_pages))
    pages_per_book = max(1, pages_per_day // book_count)
    start_date = datetime.strptime(start, "%Y-%m-%d") if start else datetime.now()
    tasks = []
    for day in range(1, days + 1):
        date_str = (start_date + timedelta(days=day - 1)).strftime("%Y-%m-%d")
        for book in books:
            pages = pages_per_book
            minutes = max(5, round(pages / per_minute))
            tasks.append(
                {
                    "dayIndex": day,
                    "date": date_str,
                    "bookId": book.get("bookId") or book.get("id"),
                    "bookTitle": book.get("title"),
                    "pages": pages,
                    "minutes": minutes,
                    "task": f"读《{book.get('title')}》{pages} 页，做 3 条笔记",
                }
            )
    return tasks


def normalize_tasks(tasks: list, days: int, daily_minutes: int, start: str = None) -> tuple:
    """统一修正逐日任务：dayIndex 不得超出计划周期，date 按 dayIndex 重算。

    返回 (tasks, days, totalMinutes)。模型输出的日期/跳号在此被收敛。
    """
    days = max(settings.PLAN_MIN_DAYS, min(settings.PLAN_MAX_DAYS, int(days or 14)))
    start_date = datetime.strptime(start, "%Y-%m-%d") if start else datetime.now()
    per_minute = max(0.2, settings.PLAN_PAGES_PER_MINUTE)
    fixed, total = [], 0
    for task in tasks or []:
        day_index = min(days, max(1, as_int(task.get("dayIndex"), 1)))
        minutes = max(1, min(600, as_int(task.get("minutes"), max(5, int(daily_minutes or 40)))))
        pages = max(0, as_int(task.get("pages"), 0))
        item = {
            **task,
            "dayIndex": day_index,
            "date": (start_date + timedelta(days=day_index - 1)).strftime("%Y-%m-%d"),
            "minutes": minutes,
            "pages": pages,
            "task": truncate(str(task.get("task") or ""), 120),
        }
        total += minutes
        fixed.append(item)
    return fixed, days, total


async def save_reading_plan(user_id: int, name: str, book_ids: str, days: int,
                            daily_minutes: int, tasks: list = None, goal: str = "",
                            source: str = "agent") -> dict:
    """落库阅读计划 + 逐日任务（修复 DEF-013：totalMinutes = sum(plan_task.minutes)）"""
    ids = [int(x) for x in str(book_ids or "").replace("，", ",").split(",") if str(x).strip().isdigit()]
    daily_minutes = max(5, int(daily_minutes or settings.PLAN_DEFAULT_DAILY_MINUTES))
    tasks, days, total_minutes = normalize_tasks(tasks or [], days, daily_minutes)
    plan_tasks = tasks[: settings.PLAN_MAX_DAYS * max(1, len(ids))]
    if not total_minutes:
        total_minutes = days * daily_minutes
    plan = await ReadingPlan.create(
        userId=user_id or 0, name=name or "我的阅读计划", goal=goal,
        bookIds=",".join(map(str, ids)), days=days,
        dailyMinutes=daily_minutes, totalMinutes=total_minutes,
        progress=0, status="running", source=source,
        createTime=datetime.now(), updateTime=datetime.now(),
    )
    saved = 0
    for task in plan_tasks:
        await PlanTask.create(
            planId=plan.id, userId=user_id or 0, dayIndex=task.get("dayIndex"),
            date=str(task.get("date") or ""), bookId=task.get("bookId"),
            bookTitle=task.get("bookTitle") or "", pages=task.get("pages") or 0,
            minutes=task.get("minutes") or 0, task=task.get("task") or "",
            checked=0, createTime=datetime.now(),
        )
        saved += 1
    return {"planId": plan.id, "savedTasks": saved, "days": plan.days,
            "totalMinutes": plan.totalMinutes, "name": plan.name}


# ============================================================ MultimodalAgent
async def recognize_book_image(image_path: str) -> dict:
    """识别图书封面（视觉模型，失败降级 PIL 本地分析）"""
    from agent import multimodal

    return await multimodal.analyze(image_path)


# ============================================================ Tool 注册
_TOOL_FUNCS = [
    query_user_shelf,
    query_user_preferences,
    vector_search_books,
    db_search_books,
    collaborative_filter,
    web_search_books,
    build_daily_tasks,
    save_reading_plan,
    recognize_book_image,
]

DESCRIPTIONS = {
    "query_user_shelf": "读取读者书架（想读/在读/已读、评分、进度、短评）",
    "query_user_preferences": "统计读者阅读偏好：top 分类、top 标签、平均分",
    "vector_search_books": "在本地向量库做 RAG 语义召回图书",
    "db_search_books": "按关键词/分类精确检索图书表",
    "collaborative_filter": "User-Based 协同过滤，找相似读者高分未读书目",
    "web_search_books": "联网查 OpenLibrary 补充书目（本地不足时兜底）",
    "build_daily_tasks": "按约 1 页/分钟生成逐日阅读任务",
    "save_reading_plan": "保存阅读计划与逐日任务到数据库",
    "recognize_book_image": "识别图书封面照片，返回书名/作者/关键词",
}


def _build_tools():
    """把 async 函数包装成 LangChain Tool，供大模型 / ReAct 调用"""
    mapping = {}
    try:
        from langchain_core.tools import StructuredTool

        for func in _TOOL_FUNCS:
            try:
                mapping[func.__name__] = StructuredTool.from_function(
                    coroutine=func,
                    name=func.__name__,
                    description=DESCRIPTIONS.get(func.__name__, func.__doc__ or func.__name__),
                )
            except Exception as exc:
                logger.warning("build tool %s failed: %s", func.__name__, exc)
        if mapping:
            return mapping
    except Exception as exc:
        logger.debug("StructuredTool unavailable: %s", exc)
    try:
        from langchain_core.tools import tool

        for func in _TOOL_FUNCS:
            try:
                mapping[func.__name__] = tool(func)
            except Exception as exc:
                logger.warning("build tool %s failed: %s", func.__name__, exc)
    except Exception as exc:  # pragma: no cover
        logger.warning("langchain tools unavailable: %s", exc)
    return mapping


TOOLS = _build_tools()

TOOL_GROUPS = {
    "profile": ["query_user_shelf", "query_user_preferences"],
    "retriever": ["vector_search_books", "db_search_books", "collaborative_filter", "web_search_books"],
    "planner": ["build_daily_tasks", "save_reading_plan"],
    "multimodal": ["recognize_book_image"],
    "reviewer": [],
}


def tools_for(node: str) -> list:
    return [TOOLS[name] for name in TOOL_GROUPS.get(node, []) if name in TOOLS]


def tool_names(node: str = None) -> list:
    if node:
        return TOOL_GROUPS.get(node, [])
    return sorted(TOOLS.keys())


def dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str) if not isinstance(value, str) else value
