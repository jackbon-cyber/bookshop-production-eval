# -*- coding: utf-8 -*-
"""鉴权依赖：Header 里的 token 解析出当前用户，游客时 user_id 为空。"""
import re
from typing import Optional

from fastapi import Depends, Header, Query

from common.exception import AuthError
from common.revocation import is_revoked
from common.security import parse_token
from models import Admin, User


async def resolve_token(token: Optional[str] = Header(default=None, alias="token")):
    """解析 token 并检查吊销状态，不抛异常；返回 payload 或 None"""
    if not token:
        return None
    payload = parse_token(token)
    if not payload or await is_revoked(payload):
        return None
    return payload


async def current_user(payload=Depends(resolve_token)) -> Optional[dict]:
    """当前登录者（读者或管理员），未登录返回 None（游客）"""
    if not payload:
        return None
    role = payload.get("role") or "reader"
    uid = payload.get("userId")
    if role == "admin":
        admin = await Admin.filter(id=uid).first()
        if not admin:
            return None
        return {
            "id": admin.id,
            "username": admin.username,
            "nickname": admin.nickname or admin.username,
            "avatar": admin.avatar,
            "role": "admin",
        }
    user = await User.filter(id=uid).first()
    if not user:
        return None
    if (user.status or 1) != 1:
        raise AuthError("账号已被停用")
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname or user.username,
        "avatar": user.avatar,
        "role": "reader",
    }


async def require_reader(user: Optional[dict] = Depends(current_user)) -> dict:
    """需要读者身份。

    安全修复 DEF-010：不再“管理员也可代查”。sys_admin.id 与 app_user.id 是两套自增序列，
    一旦放行 admin，userId=1 的管理员会命中 id=1 的读者的书架/画像/会话，读写全部串号。
    需要管理员查看读者数据的场景，请走 require_admin 下的 /user/selectPage。
    """
    if not user:
        raise AuthError("请先登录")
    if user.get("role") != "reader":
        raise AuthError("该功能需要读者账号，管理员账号为只读预览")
    return user


async def require_login(user: Optional[dict] = Depends(current_user)) -> dict:
    """只要求已登录（读者或管理员均可）"""
    if not user:
        raise AuthError("请先登录")
    return user


async def require_admin(user: Optional[dict] = Depends(current_user)) -> dict:
    if not user or user.get("role") != "admin":
        raise AuthError("需要管理员权限")
    return user


async def optional_user_id(user: Optional[dict] = Depends(current_user)) -> Optional[int]:
    """只取 user_id：游客与管理员均为 None"""
    if not user or user.get("role") != "reader":
        return None
    return user.get("id")


async def visitor_id(
    x_visitor_id: Optional[str] = Header(default=None, alias="X-Visitor-Id"),
    visitorId: Optional[str] = Query(default=None),
) -> str:
    """安全修复 DEF-003：游客隔离键。

    前端首次加载时在 localStorage 生成一个随机 uuid 并随请求带上，后端用它把不同访客
    的会话分流到不同 bucket，避免所有游客共用 userId=0 + sessionId=default。
    只接受长度 8~64 的 [A-Za-z0-9_-]，防止伪造路径。
    """
    raw = (x_visitor_id or visitorId or "").strip()
    if len(raw) < 8 or len(raw) > 64 or not re.fullmatch(r"[A-Za-z0-9_-]+", raw):
        return ""
    return raw
