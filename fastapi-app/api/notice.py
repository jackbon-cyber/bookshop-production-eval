# -*- coding: utf-8 -*-
"""系统公告维护"""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from common.deps import require_admin
from common.exception import BizError
from common.response import ok, page
from common.utils import clean_text, need_id, need_number
from common.validation import NoticeBody
from models import Notice

logger = logging.getLogger("bookshop.notice")

router = APIRouter(prefix="/notice", tags=["公告"])

# 与 sql/book_system.sql 的初始数据保持一致，并通过 /notice/types 单一数据源暴露给前端，
# 避免“下拉选项与后端白名单各写一份”的口径分裂
NOTICE_TYPES = ("公告", "功能", "活动", "运维", "系统", "维护")


def _clean_text_fields(body: dict, fields: tuple = None) -> dict:
    """安全修复 DEF-008/DEF-030 同类项：公告文本去标签、枚举值白名单、数字区间校验"""
    data = {}
    for field, limit in (("title", 120), ("content", 2000), ("publisher", 60)):
        if fields and field not in fields:
            continue
        if body.get(field) is not None:
            data[field] = clean_text(body[field], limit, "公告" + field)
    if (not fields or "type" in fields) and body.get("type") is not None:
        notice_type = clean_text(body["type"], 20, "公告类型")
        if notice_type and notice_type not in NOTICE_TYPES:
            raise BizError(f"公告类型只能是 {'/'.join(NOTICE_TYPES)}", "400")
        data["type"] = notice_type
    for field, limit in (("top", 1), ("status", 1), ("views", 100000000)):
        if fields and field not in fields:
            continue
        if body.get(field) is not None and body.get(field) != "":
            data[field] = int(need_number(body[field], field, ge=0, le=limit, integer=True, default=0))
    return data


def _row(row: Notice) -> dict:
    return {
        "id": row.id, "title": row.title, "content": row.content, "type": row.type or NOTICE_TYPES[0],
        "top": row.top or 0, "status": row.status if row.status is not None else 1,
        "views": row.views or 0, "publisher": row.publisher or "admin",
        "createTime": row.createTime.strftime("%Y-%m-%d %H:%M") if row.createTime else None,
        "updateTime": row.updateTime.strftime("%Y-%m-%d %H:%M") if row.updateTime else None,
    }


@router.get("/types")
async def notice_types(_: dict = Depends(require_admin)):
    """公告类型枚举：管理端下拉直接取这里，不再自己拍一份"""
    return ok(list(NOTICE_TYPES))


@router.get("/selectAll")
async def select_all(limit: int = Query(10, ge=1, le=50)):
    rows = await Notice.filter(status=1).order_by("-top", "-createTime").limit(limit)
    return ok([_row(r) for r in rows])


@router.get("/selectPage")
async def select_page(keyword: str = Query(""), type_: str = Query("", alias="type"),
                      pageNum: int = Query(1, ge=1), pageSize: int = Query(10, ge=1, le=100),
                      _: dict = Depends(require_admin)):
    query = Notice.all()
    if keyword:
        query = query.filter(title__contains=keyword)
    if type_:
        query = query.filter(type=type_)
    total = await query.count()
    rows = await query.order_by("-top", "-createTime").offset((pageNum - 1) * pageSize).limit(pageSize)
    return ok(page([_row(r) for r in rows], total, pageNum, pageSize))


@router.get("/detail/{notice_id}")
async def detail(notice_id: int):
    row = await Notice.filter(id=notice_id).first()
    if not row:
        raise BizError("公告不存在", "404")
    await Notice.filter(id=notice_id).update(views=(row.views or 0) + 1)
    return ok(_row(row))


@router.post("/add")
async def add(body: NoticeBody, me=Depends(require_admin)):
    data = _clean_text_fields(body.model_dump())
    if not (data.get("title") or "").strip():
        raise BizError("标题不能为空", "400")
    now = datetime.now()
    row = await Notice.create(
        title=data["title"], content=data.get("content") or "",
        type=data.get("type") or NOTICE_TYPES[0], top=data.get("top") if data.get("top") is not None else 0,
        status=data.get("status") if data.get("status") is not None else 1, views=0,
        # 发布人不接受前端传值，避免伪造（安全修复 DEF-030 同类项）
        publisher=me["username"], createTime=now, updateTime=now,
    )
    return ok(_row(row), "公告已发布")


@router.put("/update")
async def update(body: NoticeBody, _: dict = Depends(require_admin)):
    payload = body.model_dump(exclude_unset=True)
    row = await Notice.filter(id=need_id(body.id or payload.get("id"), "公告ID")).first()
    if not row:
        raise BizError("公告不存在", "404")
    data = _clean_text_fields(payload)
    data.pop("publisher", None)
    if not (data.get("title") or row.title).strip():
        raise BizError("标题不能为空", "400")
    for field, value in data.items():
        setattr(row, field, value)
    row.updateTime = datetime.now()
    await row.save()
    return ok(_row(row), "公告已更新")


@router.delete("/delete/batch")
async def delete_batch(body: dict, _: dict = Depends(require_admin)):
    ids = [need_id(i, "公告ID") for i in (body.get("ids") or []) if str(i).strip().isdigit()]
    if not ids:
        raise BizError("请选择要删除的公告", "400")
    deleted = await Notice.filter(id__in=ids).delete()
    return ok({"deleted": deleted}, f"已删除 {deleted} 条公告")


@router.delete("/delete/{notice_id}")
async def delete(notice_id: int, _: dict = Depends(require_admin)):
    deleted = await Notice.filter(id=notice_id).delete()
    if not deleted:
        raise BizError("公告不存在", "404")
    return ok(None, "公告已删除")
