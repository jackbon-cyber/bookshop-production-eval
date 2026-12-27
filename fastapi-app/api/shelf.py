# -*- coding: utf-8 -*-
"""我的书架：想读/在读/已读 + 评分 + 进度 + 短评"""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from common.deps import require_reader
from common.exception import BizError
from common.response import ok, page
from common.utils import abs_url, clean_text, need_id, need_number
from models import Book, Shelf

logger = logging.getLogger("bookshop.shelf")

router = APIRouter(prefix="/shelf", tags=["书架"])

STATUS_TEXT = {"want": "想读", "reading": "在读", "read": "已读"}
COMMENT_LIMIT = 120


def _read_rating(body: dict, default=None):
    """评分校验（安全修复 DEF-006）：0~5 分制，越界直接 400"""
    if body.get("rating") in (None, ""):
        return default
    return need_number(body.get("rating"), "评分", ge=0, le=5, default=0)


def _read_progress(body: dict, default=0):
    if body.get("progress") in (None, ""):
        return default
    return int(need_number(body.get("progress"), "进度", ge=0, le=100, integer=True, default=0))


@router.post("/save")
async def save(body: dict, me=Depends(require_reader)):
    book_id = need_id(body.get("bookId"), "图书ID")
    book = await Book.filter(id=book_id).first()
    if not book:
        raise BizError("图书不存在", "404")
    status = body.get("status") or "want"
    if status not in STATUS_TEXT:
        raise BizError("书架状态只能是 want/reading/read", "400")
    rating = _read_rating(body, default=None)
    progress = _read_progress(body, default=0)
    comment = clean_text(body.get("comment"), COMMENT_LIMIT, "短评") if body.get("comment") is not None else None
    now = datetime.now()
    row = await Shelf.filter(userId=me["id"], bookId=book_id).first()
    if row:
        row.status = status
        row.rating = rating if rating is not None else row.rating
        row.progress = progress
        if comment is not None:
            row.comment = comment
        row.updateTime = now
        await row.save()
    else:
        row = await Shelf.create(
            userId=me["id"], bookId=book_id, status=status,
            rating=rating or 0, progress=progress,
            comment=comment or "", createTime=now, updateTime=now,
        )
    # 安全修复 DEF-006：不再回写 book.rating，只把当前读者均分回给前端做即时反馈
    return ok({"shelfId": row.id, "status": row.status, "rating": row.rating,
               "progress": row.progress, "comment": row.comment,
               "userRating": await reader_rating(book_id)}, "已保存到书架")


async def reader_rating(book_id: int) -> float:
    """某本书的本站读者均分（只统计合法的 0~5 分）。

    DEF-006 的设计取舍：旧实现用滚动平均 avg=(rating*count+新值)/(count+1) 直接写回 book.rating，
    一次越界值会永久留在图书上（实测《流浪地球》被刷成 51.75）；中间版本改成“从 book_shelf
    重算”，又会在读者删除评分时把编辑基线刷成 0。现在 book.rating 只作为管理端维护的基线，
    对外展示的图书均分统一在读取时合成（见 api/book.py 的 reader_rating_map + apply_rating）。
    """
    values = [float(r["rating"]) for r in await Shelf.filter(bookId=book_id, rating__gt=0).values("rating")
              if r.get("rating") and 0 < float(r["rating"]) <= 5]
    return round(sum(values) / len(values), 2) if values else 0


@router.get("/list")
async def shelf_list(status: str = Query(""), keyword: str = Query(""),
                     pageNum: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
                     me=Depends(require_reader)):
    rows = await Shelf.filter(userId=me["id"]).order_by("-updateTime")
    books = {b.id: b for b in await Book.filter(id__in=[r.bookId for r in rows])} if rows else {}
    # 修复 DEF-005：关键词先过滤再分页，total / list / 页数三者一致
    kw = (keyword or "").strip().lower()
    matched = [
        row for row in rows
        if not status or row.status == status
    ]
    if kw:
        def hit(row):
            book = books.get(row.bookId)
            text = f"{getattr(book, 'title', '') or ''}{getattr(book, 'author', '') or ''}".lower()
            return kw in text
        matched = [row for row in matched if hit(row)]
    total = len(matched)
    page_rows = matched[(pageNum - 1) * pageSize: pageNum * pageSize]
    items = [_item(row, books.get(row.bookId)) for row in page_rows]
    counts = {key: len([r for r in rows if (r.status or "want") == key]) for key in STATUS_TEXT}
    # 修复 DEF-022：KPI 用全量口径单独返回，不再让前端拿当前页算均值
    ratings = [r.rating for r in rows if r.rating]
    progresses = [r.progress for r in rows if r.progress is not None]
    summary = {
        "total": len(rows),
        "avgRating": round(sum(ratings) / len(ratings), 2) if ratings else 0,
        "avgProgress": round(sum(progresses) / len(progresses)) if progresses else 0,
        "ratedCount": len(ratings),
    }
    return ok({"page": page(items, total, pageNum, pageSize), "counts": counts,
               "summary": summary, "statusText": STATUS_TEXT})


def _item(row: Shelf, book) -> dict:
    return {
        "shelfId": row.id, "bookId": row.bookId,
        "title": getattr(book, "title", "（图书已删除）"),
        "author": getattr(book, "author", ""), "category": getattr(book, "category", ""),
        "pages": getattr(book, "pages", 0),
        "cover": abs_url(getattr(book, "cover", "") or f"/files/cover/{row.bookId}"),
        "status": row.status, "statusText": STATUS_TEXT.get(row.status, row.status),
        "rating": row.rating, "progress": row.progress, "comment": row.comment,
        "updateTime": row.updateTime.strftime("%Y-%m-%d %H:%M") if row.updateTime else None,
    }


@router.delete("/delete/{shelf_id}")
async def delete(shelf_id: int, me=Depends(require_reader)):
    row = await Shelf.filter(id=shelf_id, userId=me["id"]).first()
    if not row:
        raise BizError("记录不存在", "404")
    await row.delete()
    # 安全修复 DEF-006：图书均分在读取时合成，删除书架记录不再需要回写 book.rating
    return ok(None, "已移出书架")
