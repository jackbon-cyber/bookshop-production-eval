# -*- coding: utf-8 -*-
"""认证：POST /login、POST /register、PUT /updatePassword"""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Request

import settings
from common import ratelimit
from common.deps import current_user, require_login, resolve_token
from common.exception import AuthError, BizError
from common.response import ok
from common.revocation import revoke_principal, revoke_token
from common.security import (
    check_password_policy, create_token, hash_password, needs_hash_upgrade, verify_password,
)
from models import Admin, User
from common.validation import LoginBody, PasswordBody, RegisterBody

logger = logging.getLogger("bookshop.auth")

router = APIRouter(tags=["认证"])


def _throttle_guard(key: str):
    """安全修复 DEF-028：失败达阈后锁定，避免脚本化口令爆破"""
    left = ratelimit.blocked_seconds(key)
    if left:
        tip = f"{left} 秒" if left < 120 else f"{round(left / 60)} 分钟"
        raise BizError(f"失败次数过多，请 {tip} 后重试", "429")


def _throttle_fail(key: str, username: str, ip: str):
    left = ratelimit.record_failure(key)
    logger.warning("login failed: username=%s ip=%s remain=%s", username, ip, left)


async def _login_admin(username: str, password: str):
    admin = await Admin.filter(username=username).first()
    if not admin:
        return None
    if not verify_password(password, admin.password or ""):
        return None
    if (admin.status or 1) != 1:
        raise BizError("管理员账号已停用", "403")
    # 安全修复 DEF-002：管理员口令不再明文存储，旧摘要在此一次性升级
    if needs_hash_upgrade(admin.password):
        admin.password = hash_password(password)
        admin.updateTime = datetime.now()
        await admin.save()
    token = create_token(admin.id, "admin")
    return {
        "token": token,
        "role": "admin",
        "user": {
            "id": admin.id, "username": admin.username, "nickname": admin.nickname or admin.username,
            "avatar": admin.avatar, "role": "admin",
        },
    }


async def _login_reader(username: str, password: str):
    user = await User.filter(username=username).first()
    if not user:
        return None
    if not verify_password(password, user.password or ""):
        return None
    if (user.status or 1) != 1:
        raise BizError("账号已被停用，请联系管理员", "403")
    # 明文种子口令自动升级为 pbkdf2
    if needs_hash_upgrade(user.password):
        user.password = hash_password(password)
        user.updateTime = datetime.now()
        await user.save()
    token = create_token(user.id, "reader")
    return {
        "token": token,
        "role": "reader",
        "user": {
            "id": user.id, "username": user.username, "nickname": user.nickname or user.username,
            "avatar": user.avatar, "role": "reader",
        },
    }


async def perform_login(username: str, password: str, role: str = "", key: str = None) -> dict:
    """统一登录编排：/login 与 /user/login 共用，保证两者角色优先级与限流一致"""
    if key:
        _throttle_guard(key)
    result = None
    if role in ("", "admin"):
        result = await _login_admin(username, password)
    if result is None and role in ("", "reader"):
        result = await _login_reader(username, password)
    if result is None:
        if key:
            _throttle_fail(key, username, key.split("|")[0])
        raise AuthError("账号或密码错误")
    if key:
        ratelimit.reset(key)
    logger.info("login ok: username=%s role=%s", username, result["role"])
    return result


@router.post("/login")
async def login(body: LoginBody, request: Request):
    """管理员 / 读者统一登录，按 role 前端自行跳转"""
    username, password = (body.username or "").strip()[:64], body.password or ""
    if not username or not password:
        raise BizError("账号和密码不能为空", "400")
    ip = ratelimit.client_ip(request)
    result = await perform_login(username, password, body.role or "", f"{ip}|{username.lower()}")
    return ok(result, "登录成功")


@router.post("/register")
async def register(body: RegisterBody):
    return ok(await _register_reader(body), "注册成功")


async def _register_reader(body: RegisterBody) -> dict:
    username = (body.username or "").strip()
    if len(username) < settings.MIN_USERNAME_LEN:
        raise BizError(f"用户名至少 {settings.MIN_USERNAME_LEN} 位", "400")
    check_password_policy(body.password, "密码")
    if await User.filter(username=username).exists():
        raise BizError("该用户名已被注册", "409")
    now = datetime.now()
    user = await User.create(
        username=username, password=hash_password(body.password),
        nickname=(body.nickname or username)[:32], phone=body.phone or "",
        role="reader", status=1, profileVersion=0, signature="", avatar="",
        createTime=now, updateTime=now,
    )
    return {
        "token": create_token(user.id, "reader"),
        "role": "reader",
        "user": {"id": user.id, "username": user.username, "nickname": user.nickname, "role": "reader"},
    }


@router.post("/logout")
async def logout(me: dict = Depends(require_login), payload=Depends(resolve_token)):
    """吊销当前 token；只能吊销调用者自己的凭证"""
    await revoke_token(payload)
    return ok({"revoked": True}, "已退出登录")


@router.put("/updatePassword")
async def update_password(body: PasswordBody, me=Depends(current_user), payload=Depends(resolve_token)):
    if not me:
        raise AuthError()
    check_password_policy(body.newPassword, "新密码")
    if body.newPassword == body.oldPassword:
        raise BizError("新密码不能与原密码相同", "400")
    if me["role"] == "admin":
        admin = await Admin.filter(id=me["id"]).first()
        if not admin or not verify_password(body.oldPassword, admin.password or ""):
            raise BizError("原密码不正确", "400")
        # 安全修复 DEF-002：管理员改密同样写 pbkdf2 摘要
        admin.password = hash_password(body.newPassword)
        admin.updateTime = datetime.now()
        await admin.save()
        await revoke_principal("admin", admin.id)
        return ok(None, "密码已更新")
    user = await User.filter(id=me["id"]).first()
    if not user or not verify_password(body.oldPassword, user.password or ""):
        raise BizError("原密码不正确", "400")
    user.password = hash_password(body.newPassword)
    user.updateTime = datetime.now()
    await user.save()
    await revoke_principal("reader", user.id)
    return ok(None, "密码已更新")
