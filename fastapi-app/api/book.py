# -*- coding: utf-8 -*-
"""图书管理 + 图书大厅"""
import asyncio
import logging
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from tortoise.expressions import Q

from agent import vectorstore
from common.deps import current_user, require_admin
from common.exception import BizError
from common.response import ok, page
from common.cover import COVER_JOB, fetch_covers_for, fetch_real_cover, generate_cover
from common.utils import abs_url, clean_text, clamp_float, need_number, split_tags
from common.validation import BookWriteBody
from models import Book, Shelf

logger = logging.getLogger("bookshop.book")

router = APIRouter(prefix="/book", tags=["图书"])

TEXT_FIELDS = {"title": 120, "author": 60, "publisher": 60, "category": 30,
               "tags": 120, "isbn": 32, "description": 1000, "cover": 255}


def _clean_book(book: dict, fields: tuple = None) -> dict:
    """安全修复 DEF-007/008：图书文本字段入库前去标签，数值字段走区间校验"""
    data = {}
    for field, limit in TEXT_FIELDS.items():
        if fields and field not in fields:
            continue
        if book.get(field) is not None:
            data[field] = clean_text(book[field], limit, field)
    numbers = {
        "pages": (1, 20000, True), "price": (0, 100000, False), "rating": (0, 5, False),
        "ratingCount": (0, 1000000, True), "heat": (0, 1000000, True),
        "difficulty": (1, 5, True), "status": (0, 1, True),
    }
    for field, (ge, le, is_int) in numbers.items():
        if fields and field not in fields:
            continue
        if book.get(field) is not None and book.get(field) != "":
            value = need_number(book[field], field, ge=ge, le=le, integer=is_int)
            data[field] = int(value) if is_int else round(float(value), 2)
    return data


def _detail(book: Book, with_desc: bool = False) -> dict:
    cover = book.cover or f"/files/cover/{book.id}"
    return {
        "id": book.id,
        "title": book.title,
        "author": book.author,
        "publisher": book.publisher,
        "category": book.category,
        "tags": book.tags,
        "tagList": split_tags(book.tags or ""),
        "isbn": book.isbn,
        "pages": book.pages,
        "price": book.price,
        # 安全修复 DEF-006：出口再夹一次，旧版本滚动平均写出的 51.75 一类脏值不会再外泄
        "rating": clamp_float(book.rating, 0, 5, 0.0),
        "ratingCount": max(int(book.ratingCount or 0), 0),
        "heat": book.heat or 0,
        "difficulty": book.difficulty or 1,
        "cover": abs_url(cover),
        "coverRaw": book.cover,
        "coverSource": book.coverSource or "local",
        "status": book.status if book.status is not None else 1,
        "description": (book.description or "") if with_desc else (book.description or "")[:120],
        "createTime": book.createTime.strftime("%Y-%m-%d %H:%M:%S") if book.createTime else None,
    }


def apply_rating(data: dict, agg: tuple = None) -> dict:
    """安全修复 DEF-006：图书均分不再回写 book.rating，而是读时把「编辑基线 + 读者评分」
    按人数加权合成。不做滚动平均，因此一次脏值不会越滚越大，也不会把没有读者评分的
    书刷成 0。返回额外给出 userRating / userRatingCount，前端能区分“官方分”与“本站读者分”。
    """
    base = clamp_float(data.get("rating"), 0, 5, 0.0)
    base_count = max(int(data.get("ratingCount") or 0), 0)
    user_avg, user_count = agg or (0, 0)
    total = base_count + user_count
    data["rating"] = round((base * base_count + user_avg * user_count) / total, 2) if total else base
    data["ratingCount"] = total
    data["userRating"] = user_avg
    data["userRatingCount"] = user_count
    return data


@router.get("/selectPage")
async def select_page(
    keyword: str = Query(""),
    category: str = Query(""),
    sortBy: str = Query("rating", description="rating|heat|new"),
    pageNum: int = Query(1, ge=1),
    pageSize: int = Query(12, ge=1, le=100),
):
    query = Book.all()
    if keyword:
        query = query.filter(Q(title__contains=keyword) | Q(author__contains=keyword))
    if category:
        query = query.filter(category=category)
    total = await query.count()
    order = {"rating": "-rating", "heat": "-heat", "new": "-createTime"}.get(sortBy, "-rating")
    rows = await query.order_by(order, "-id").offset((pageNum - 1) * pageSize).limit(pageSize)
    aggs = await reader_rating_map([b.id for b in rows])
    return ok(page([apply_rating(_detail(b), aggs.get(b.id)) for b in rows], total, pageNum, pageSize))


async def reader_rating_map(book_ids: list) -> dict:
    """一次分组查询把本页图书的读者评分算完（避免逐本查的 N+1）；只统计合法的 0~5 分"""
    ids = [i for i in (book_ids or []) if i]
    if not ids:
        return {}
    buckets = {}
    for row in await Shelf.filter(bookId__in=ids, rating__gt=0).values("bookId", "rating"):
        value = float(row.get("rating") or 0)
        if 0 < value <= 5:
            buckets.setdefault(row["bookId"], []).append(value)
    return {bid: (round(sum(v) / len(v), 2), len(v)) for bid, v in buckets.items()}


@router.get("/hot")
async def hot(limit: int = Query(8, ge=1, le=30)):
    rows = await Book.filter(status=1).order_by("-heat", "-rating").limit(limit)
    aggs = await reader_rating_map([b.id for b in rows])
    return ok([apply_rating(_detail(b), aggs.get(b.id)) for b in rows])


@router.get("/categories")
async def categories():
    rows = await Book.all()
    counter = {}
    for book in rows:
        key = book.category or "未分类"
        counter[key] = counter.get(key, 0) + 1
    return ok([{"name": k, "count": v} for k, v in sorted(counter.items(), key=lambda x: -x[1])])


@router.get("/selectById/{book_id}")
async def detail(book_id: int, me=Depends(current_user)):
    book = await Book.filter(id=book_id).first()
    if not book:
        raise BizError("图书不存在", "404")
    data = _detail(book, with_desc=True)
    aggs = await reader_rating_map([book_id])
    apply_rating(data, aggs.get(book_id))
    data["heat"] = (book.heat or 0) + 1
    await Book.filter(id=book_id).update(heat=data["heat"])
    shelf = await Shelf.filter(bookId=book_id).order_by("-updateTime").limit(12)
    data["comments"] = [
        {"id": s.id, "rating": s.rating, "comment": s.comment, "status": s.status,
         "updateTime": s.updateTime.strftime("%Y-%m-%d") if s.updateTime else ""}
        for s in shelf if s.comment
    ]
    mine = None
    # 修复 DEF-010：仅读者才查自己的书架状态，admin 的 id 不再当成 reader id 使用
    if me and me.get("role") == "reader":
        mine = await Shelf.filter(userId=me["id"], bookId=book_id).first()
    data["mine"] = None if not mine else {
        "shelfId": mine.id, "status": mine.status, "rating": mine.rating,
        "progress": mine.progress, "comment": mine.comment,
    }
    similar = await vectorstore.search_books(vectorstore.book_doc(book), 5)
    data["similar"] = [
        {"bookId": h["meta"].get("bookId"), "title": h["meta"].get("title"),
         "author": h["meta"].get("author"), "score": round(h["score"], 3),
         "cover": abs_url(f"/files/cover/{h['meta'].get('bookId')}")}
        for h in similar if h["meta"].get("bookId") != book_id
    ]
    return ok(data)


@router.post("/add")
async def add(book: BookWriteBody, _: dict = Depends(require_admin)):
    cleaned = _clean_book(book.model_dump())
    title = cleaned.get("title") or ""
    if not title.strip():
        raise BizError("书名不能为空", "400")
    now = datetime.now()
    row = await Book.create(
        title=title, author=cleaned.get("author", ""), publisher=cleaned.get("publisher", ""),
        category=cleaned.get("category") or "其他", tags=cleaned.get("tags", ""),
        isbn=cleaned.get("isbn", ""), description=cleaned.get("description", ""),
        pages=cleaned.get("pages", 200), price=cleaned.get("price", 0),
        rating=cleaned.get("rating", 4.0), ratingCount=cleaned.get("ratingCount", 0),
        heat=cleaned.get("heat", 0), difficulty=cleaned.get("difficulty", 3),
        cover=cleaned.get("cover", ""),
        coverSource="local", status=cleaned.get("status", 1), createTime=now, updateTime=now,
    )
    await vectorstore.index_book(row)
    return ok(_detail(row), "已新增图书")


@router.put("/update")
async def update(book: BookWriteBody, _: dict = Depends(require_admin)):
    row = await Book.filter(id=need_number(book.id or 0, "图书ID", integer=True, default=0)).first()
    if not row:
        raise BizError("图书不存在", "404")
    for field, value in _clean_book(book.model_dump(exclude_unset=True)).items():
        setattr(row, field, value)
    row.updateTime = datetime.now()
    await row.save()
    await vectorstore.index_book(row)
    return ok(_detail(row), "已更新")


@router.delete("/delete/{book_id}")
async def delete(book_id: int, _: dict = Depends(require_admin)):
    row = await Book.filter(id=book_id).first()
    if not row:
        raise BizError("图书不存在", "404")
    await row.delete()
    await Shelf.filter(bookId=book_id).delete()
    await vectorstore.remove_book(book_id)
    return ok(None, "已删除")


@router.post("/reindex")
async def reindex(_: dict = Depends(require_admin)):
    stats = await vectorstore.reindex_all()
    return ok(stats, f"已重建索引，共 {stats['indexed']} 本")


@router.get("/vector/stats")
async def vector_stats(_: dict = Depends(require_admin)):
    """安全修复 DEF-012 同类项：索引规模属于运维信息，不再匿名可见"""
    return ok(vectorstore.get_store().stats())


@router.post("/cover/fetch/{book_id}")
async def fetch_cover(book_id: int, _: dict = Depends(require_admin)):
    book = await Book.filter(id=book_id).first()
    if not book:
        raise BizError("图书不存在", "404")
    errors: list = []
    result = await fetch_real_cover(book.title, book.author or "", book.isbn or "", book.id, errors=errors)
    if result.get("cover"):
        await Book.filter(id=book_id).update(cover=result["cover"], coverSource=result.get("source", "net"))
        return ok({"cover": abs_url(result["cover"]), "source": result.get("source")}, "封面已更新")
    local = generate_cover(book.title, book.author or "", book.category or "", book.id)
    await Book.filter(id=book_id).update(cover=local, coverSource="generated")
    # 修复 DEF-034：把联网失败原因透传给管理端，而不是只说“未找到”
    reason = ",".join(sorted({item.split(":", 1)[-1] for item in errors})[:3]) or "no_result"
    return ok({"cover": abs_url(local), "source": "generated", "reason": reason,
               "attempts": errors[:12]}, f"联网未找到（{reason}），已生成本地封面")


async def _fetch_all_task(limit: int):
    rows = await Book.filter(status=1).order_by("-heat").limit(limit)
    missing = [b for b in rows if not (b.cover or "").startswith("files/cover/net_")]
    if not missing:
        COVER_JOB.update({"running": False, "total": 0, "done": 0, "success": 0, "failed": 0,
                          "finishedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                          "logs": [f"top {len(rows)} 本均已有网络封面，无需抓取"]})
        return
    try:
        await fetch_covers_for(missing, persist=True)
    except Exception as exc:
        logger.warning("background cover fetch failed: %s", exc)
        COVER_JOB["running"] = False
        COVER_JOB["logs"].append(f"error: {exc}")


@router.post("/cover/fetchAll")
async def fetch_all_covers(background: BackgroundTasks, limit: int = Query(50, ge=1, le=500),
                           sync: int = Query(0, ge=0, le=1), _: dict = Depends(require_admin)):
    if COVER_JOB["running"]:
        return ok({**COVER_JOB}, "封面抓取任务进行中")
    if sync:
        await _fetch_all_task(limit)
        return ok({**COVER_JOB}, "封面抓取完成")
    background.add_task(_fetch_all_task, limit)
    return ok({"running": True, "total": 0, "done": 0}, "已提交后台抓取任务")


@router.get("/cover/status")
async def cover_status(_: dict = Depends(require_admin)):
    return ok(COVER_JOB)
