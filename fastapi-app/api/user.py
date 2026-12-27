# -*- coding: utf-8 -*-
"""读者 / 管理员管理 + 画像、记忆、统计"""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from tortoise.expressions import Q

import settings
from common import ratelimit
from agent import memory
from common.deps import current_user, require_admin, require_reader
from common.exception import AuthError, BizError
from common.response import ok, page
from common.revocation import revoke_principal
from common.security import check_password_policy, hash_password, verify_password
from common.utils import abs_url, clean_text, need_number
from models import Book, ChatMessage, MemoryRecord, PlanTask, ReadingPlan, Shelf, User

logger = logging.getLogger("bookshop.user")

router = APIRouter(prefix="/user", tags=["用户"])

ADMIN_ROLES = ("admin", "super", "operator")
USER_FIELDS = ("nickname", "phone", "signature", "avatar")
FIELD_LIMIT = {"nickname": 32, "phone": 32, "signature": 60, "avatar": 255}


class UserBody(BaseModel):
    username: str = ""
    password: str = ""
    nickname: str = ""
    phone: str = ""
    signature: str = ""
    avatar: str = ""
    status: int = 1


class IdsBody(BaseModel):
    ids: list


class PasswordBody(BaseModel):
    oldPassword: str = ""
    newPassword: str = ""


def _brief(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname or user.username,
        "avatar": abs_url(user.avatar or ""),
        "phone": user.phone,
        "signature": user.signature,
        "role": user.role or "reader",
        "status": user.status if user.status is not None else 1,
        "profileVersion": user.profileVersion or 0,
        "profileText": user.profileText or "",
        "createTime": user.createTime.strftime("%Y-%m-%d %H:%M:%S") if user.createTime else None,
    }


@router.post("/register")
async def register(body: UserBody):
    from api.auth import RegisterBody, _register_reader

    return ok(await _register_reader(RegisterBody(**body.model_dump())), "注册成功")


@router.post("/login")
async def login(body: dict, request: Request):
    from api.auth import perform_login

    # 修复登录入口不一致：与 /login 同一套顺序与限流
    username = str(body.get("username") or "").strip()[:64]
    password = str(body.get("password") or "")
    if not username or not password:
        raise BizError("账号和密码不能为空", "400")
    ip = ratelimit.client_ip(request)
    result = await perform_login(username, password, str(body.get("role") or ""), f"{ip}|{username.lower()}")
    return ok(result, "登录成功")


@router.get("/info")
async def info(me=Depends(current_user)):
    if not me:
        raise AuthError()
    if me["role"] == "admin":
        return ok({**me, "avatar": abs_url(me.get("avatar") or "")})
    user = await User.filter(id=me["id"]).first()
    return ok(_brief(user) if user else me)


@router.get("/profile")
async def profile(me=Depends(require_reader)):
    """我的画像：偏好 + 记忆 + 统计"""
    user = await User.filter(id=me["id"]).first()
    if not user:
        raise AuthError("账号不存在或已被删除")
    stored = await memory.load_profile(me["id"])
    stats = await memory.user_stats(me["id"])
    shelves = await Shelf.filter(userId=me["id"]).order_by("-updateTime").limit(50)
    book_ids = [s.bookId for s in shelves]
    books = {b.id: b for b in await Book.filter(id__in=book_ids)} if book_ids else {}
    records = []
    for row in shelves:
        book = books.get(row.bookId)
        records.append(
            {
                "shelfId": row.id, "bookId": row.bookId,
                "title": getattr(book, "title", "未知"), "category": getattr(book, "category", ""),
                "status": row.status, "rating": row.rating, "progress": row.progress,
                "comment": row.comment,
                "updateTime": row.updateTime.strftime("%Y-%m-%d %H:%M") if row.updateTime else None,
            }
        )
    return ok({
        "profile": stored,
        "stats": stats,
        "memories": await memory.recall(me["id"], limit=30),
        "records": records,
        "profileVersion": user.profileVersion or 0,
    })


@router.put("/password")
async def change_password(body: PasswordBody, me=Depends(require_reader)):
    user = await User.filter(id=me["id"]).first()
    if not user:
        raise AuthError()
    if not verify_password(body.oldPassword, user.password or ""):
        raise BizError("原密码不正确", "400")
    check_password_policy(body.newPassword, "新密码")
    if body.newPassword == body.oldPassword:
        raise BizError("新密码不能与原密码相同", "400")
    user.password = hash_password(body.newPassword)
    user.updateTime = datetime.now()
    await user.save()
    await revoke_principal("reader", user.id)
    return ok(None, "密码已更新")


@router.get("/selectPage")
async def select_page(
    keyword: str = Query("", description="用户名/昵称"),
    status: int = Query(0, description="0全部 1启用 2停用"),
    pageNum: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=100),
    _: dict = Depends(require_admin),
):
    query = User.all()
    if keyword:
        query = query.filter(Q(username__contains=keyword) | Q(nickname__contains=keyword))
    if status in (1, 2):
        query = query.filter(status=status)
    total = await query.count()
    rows = await query.order_by("-createTime").offset((pageNum - 1) * pageSize).limit(pageSize)
    items = []
    for user in rows:
        item = _brief(user)
        item["shelfCount"] = await Shelf.filter(userId=user.id).count()
        item["chatCount"] = await ChatMessage.filter(userId=user.id, role="user").count()
        items.append(item)
    return ok(page(items, total, pageNum, pageSize))


@router.post("/add")
async def add_user(body: UserBody, _: dict = Depends(require_admin)):
    username = (body.username or "").strip()
    if len(username) < settings.MIN_USERNAME_LEN:
        raise BizError(f"用户名至少 {settings.MIN_USERNAME_LEN} 位", "400")
    # 安全修复 DEF-029：不再默认 123456，新增读者必须显式给出合规口令
    check_password_policy(body.password, "密码")
    if await User.filter(username=username).exists():
        raise BizError("用户名已存在", "409")
    now = datetime.now()
    user = await User.create(
        username=username, password=hash_password(body.password),
        nickname=clean_text(body.nickname or username, FIELD_LIMIT["nickname"], "昵称"),
        phone=clean_text(body.phone, FIELD_LIMIT["phone"], "手机号"),
        signature=clean_text(body.signature, FIELD_LIMIT["signature"], "签名"),
        avatar=str(body.avatar or "")[:FIELD_LIMIT["avatar"]], role="reader",
        status=1 if (body.status or 1) == 1 else 2, profileVersion=0,
        createTime=now, updateTime=now,
    )
    return ok(_brief(user), "已新增读者")


@router.put("/update")
async def update_user(body: dict, _: dict = Depends(require_admin)):
    user = await User.filter(id=need_number(body.get("id") or 0, "用户ID", integer=True, default=0)).first()
    if not user:
        raise BizError("用户不存在", "404")
    for field in USER_FIELDS:
        if field in body and body[field] is not None:
            setattr(user, field, clean_text(body[field], FIELD_LIMIT[field], field))
    if body.get("status") is not None:
        user.status = 1 if int(need_number(body["status"], "状态", integer=True, default=1)) == 1 else 2
    if body.get("password"):
        # 安全修复 DEF-029：管理员重置口令同样走长度策略
        check_password_policy(body["password"], "新口令")
        user.password = hash_password(body["password"])
    user.updateTime = datetime.now()
    await user.save()
    if body.get("password") or (body.get("status") is not None and user.status != 1):
        await revoke_principal("reader", user.id)
    return ok(_brief(user), "已更新")


@router.put("/status/{user_id}")
async def toggle_status(user_id: int, status: int = Query(1, ge=0, le=2), _: dict = Depends(require_admin)):
    user = await User.filter(id=user_id).first()
    if not user:
        raise BizError("用户不存在", "404")
    user.status = 1 if status == 1 else 2
    user.updateTime = datetime.now()
    await user.save()
    if user.status != 1:
        await revoke_principal("reader", user.id)
    return ok(None, "已启用" if user.status == 1 else "已停用")


async def _cascade_delete(user_id: int):
    await Shelf.filter(userId=user_id).delete()
    plan_ids = [p.id for p in await ReadingPlan.filter(userId=user_id)]
    if plan_ids:
        await PlanTask.filter(planId__in=plan_ids).delete()
    await ReadingPlan.filter(userId=user_id).delete()
    await ChatMessage.filter(userId=user_id).delete()
    await MemoryRecord.filter(userId=user_id).delete()


@router.delete("/delete/{user_id}")
async def delete_user(user_id: int, _: dict = Depends(require_admin)):
    user = await User.filter(id=user_id).first()
    if not user:
        raise BizError("用户不存在", "404")
    await _cascade_delete(user_id)
    await user.delete()
    return ok(None, "已删除（含书架/计划/会话/记忆）")


@router.delete("/deleteBatch")
async def delete_batch(body: IdsBody, _: dict = Depends(require_admin)):
    ids = [int(i) for i in body.ids if str(i).isdigit()]
    if not ids:
        raise BizError("请选择要删除的用户", "400")
    for user_id in ids:
        await _cascade_delete(user_id)
    deleted = await User.filter(id__in=ids).delete()
    return ok({"deleted": deleted}, f"已批量删除 {deleted} 位读者")


@router.get("/memory")
async def my_memory(limit: int = Query(30, ge=1, le=100), me=Depends(require_reader)):
    return ok(await memory.recall(me["id"], limit=limit))


@router.delete("/memory/{memory_id}")
async def forget(memory_id: int, me=Depends(require_reader)):
    return ok({"deleted": await memory.forget(me["id"], memory_id)}, "已删除该条记忆")


@router.get("/stat")
async def my_stat(me=Depends(require_reader)):
    stats = await memory.user_stats(me["id"])
    stats["memories"] = await MemoryRecord.filter(userId=me["id"]).count()
    return ok(stats)


# ---------------------------------------------------------------- 管理员维护
@router.get("/admin/selectPage")
async def admin_page(keyword: str = Query(""), pageNum: int = Query(1, ge=1),
                     pageSize: int = Query(10, ge=1, le=100), _: dict = Depends(require_admin)):
    from models import Admin

    query = Admin.all()
    if keyword:
        query = query.filter(username__contains=keyword)
    total = await query.count()
    rows = await query.order_by("id").offset((pageNum - 1) * pageSize).limit(pageSize)
    items = [
        {
            "id": a.id, "username": a.username, "nickname": a.nickname or a.username,
            "role": a.role or "admin", "phone": a.phone, "avatar": abs_url(a.avatar or ""),
            "status": a.status if a.status is not None else 1,
            "createTime": a.createTime.strftime("%Y-%m-%d %H:%M:%S") if a.createTime else None,
        }
        for a in rows
    ]
    return ok(page(items, total, pageNum, pageSize))


@router.post("/admin/add")
async def admin_add(body: dict, _: dict = Depends(require_admin)):
    from models import Admin

    username = str(body.get("username") or "").strip()[:64]
    if len(username) < settings.MIN_USERNAME_LEN:
        raise BizError(f"管理员账号至少 {settings.MIN_USERNAME_LEN} 位", "400")
    # 安全修复 DEF-002：不再默认 admin 口令，必须显式设置且过策略
    check_password_policy(body.get("password"), "管理员密码")
    role = str(body.get("role") or "admin").strip()[:16]
    if role not in ADMIN_ROLES:
        raise BizError("管理员角色不合法", "400")
    if await Admin.filter(username=username).exists():
        raise BizError("管理员账号已存在", "409")
    now = datetime.now()
    admin = await Admin.create(
        username=username, password=hash_password(body["password"]),
        nickname=clean_text(body.get("nickname") or username, 64, "昵称"),
        role=role, phone=clean_text(body.get("phone"), 32, "手机号"),
        avatar=str(body.get("avatar") or "")[:255], status=1,
        createTime=now, updateTime=now,
    )
    logger.info("admin created: %s by admin#%s", username, _.get("id"))
    return ok({"id": admin.id}, "已新增管理员")


@router.put("/admin/update")
async def admin_update(body: dict, me=Depends(require_admin)):
    from models import Admin

    admin = await Admin.filter(id=need_number(body.get("id") or 0, "管理员ID", integer=True, default=0)).first()
    if not admin:
        raise BizError("管理员不存在", "404")
    for field in ("nickname", "phone", "avatar"):
        if body.get(field) is not None and body[field] != "":
            setattr(admin, field, clean_text(body[field], 64 if field == "nickname" else 255, field))
    if body.get("status") is not None and body["status"] != "":
        admin.status = 1 if int(need_number(body["status"], "状态", integer=True, default=1)) == 1 else 2
        if admin.id == me["id"] and admin.status != 1:
            raise BizError("不能停用当前登录账号", "400")
    if body.get("role"):
        role = str(body["role"]).strip()[:16]
        if role not in ADMIN_ROLES:
            raise BizError("管理员角色不合法", "400")
        admin.role = role
    if body.get("password"):
        # 安全修复 DEF-002：管理员改口令写摘要，不再是明文
        check_password_policy(body["password"], "管理员密码")
        admin.password = hash_password(body["password"])
    admin.updateTime = datetime.now()
    await admin.save()
    if body.get("password") or (body.get("status") is not None and admin.status != 1):
        await revoke_principal("admin", admin.id)
    return ok(None, "已更新管理员")


@router.delete("/admin/delete/{admin_id}")
async def admin_delete(admin_id: int, me=Depends(require_admin)):
    from models import Admin

    if admin_id == me["id"]:
        raise BizError("不能删除当前登录账号", "400")
    target = await Admin.filter(id=admin_id).first()
    if not target:
        raise BizError("管理员不存在", "404")
    if await Admin.filter(status=1).count() <= 1:
        raise BizError("至少保留一个启用的管理员", "400")
    await target.delete()
    logger.info("admin deleted: id=%s by admin#%s", admin_id, me["id"])
    return ok({"deleted": 1}, "已删除管理员")
