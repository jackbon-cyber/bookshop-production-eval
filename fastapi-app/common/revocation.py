# -*- coding: utf-8 -*-
"""Token 吊销控制：按单次签发 nonce 或按主体批量吊销。

**为什么按 nonce 而不是整串 token**：HMAC Token 载荷自带随机 nonce，
记录 nonce 即可唯一标识一次签发，避免把完整凭证明文落库。
**为什么同时存 role + user_id**：sys_admin 与 app_user 是两套自增序列，
必须按 (role, user_id) 组合定位，防止 admin.id=1 误吊销 reader.id=1。
"""
import logging
import time
from datetime import datetime

from models import TokenRevocation

logger = logging.getLogger("bookshop.revocation")

ROLE_ADMIN = "admin"
ROLE_READER = "reader"
# 主体级吊销锚点前缀，避免为单个需求额外增加表结构
PRINCIPAL_ANCHOR_PREFIX = "principal:revoked:"
EXPIRY_BUFFER_SEC = 86400 * 365


async def is_revoked(payload: dict | None) -> bool:
    """判断该 token 是否已被单次吊销或主体级吊销"""
    if not payload:
        return False
    nonce = str(payload.get("_nonce") or "")
    if not nonce:
        return True
    if await TokenRevocation.filter(token_nonce=nonce).exists():
        return True
    role = str(payload.get("role") or ROLE_READER)
    user_id = int(payload.get("userId") or 0)
    issued_at = int(payload.get("iat") or 0)
    anchors = await TokenRevocation.filter(role=role, user_id=user_id)
    for row in anchors:
        if not row.token_nonce.startswith(PRINCIPAL_ANCHOR_PREFIX):
            continue
        if int(row.created_at.timestamp()) >= issued_at:
            return True
    return False


async def revoke_token(payload: dict | None) -> bool:
    """吊销当前单枚 token；返回是否成功写入"""
    if not payload:
        return False
    nonce = str(payload.get("_nonce") or "")
    if not nonce:
        return False
    await TokenRevocation.get_or_create(
        token_nonce=nonce,
        defaults={
            "role": str(payload.get("role") or ROLE_READER),
            "user_id": int(payload.get("userId") or 0),
            "expires_at": int(payload.get("exp") or (int(time.time()) + 86400)),
        },
    )
    return True


async def revoke_principal(role: str, user_id: int) -> int:
    """吊销指定主体在该时刻及之前签发的全部 token（改密/停用调用）。

    **为什么用 >=**：token 的 iat 只精确到秒，若改密与签发发生在同一秒，
    严格大于会漏掉旧 token；改为 >= 并在同秒锚点后附加序列计数，保证同秒多次吊销各自独立。
    """
    now = int(time.time())
    prefix = f"{PRINCIPAL_ANCHOR_PREFIX}{role}:{user_id}:{now}"[:30]
    same_second = await TokenRevocation.filter(token_nonce__startswith=prefix).count()
    anchor = f"{prefix}:{same_second}"[:32]
    await TokenRevocation.get_or_create(
        token_nonce=anchor,
        defaults={
            "role": role,
            "user_id": user_id,
            "expires_at": now + EXPIRY_BUFFER_SEC,
            "created_at": datetime.now(),
        },
    )
    return 1


async def purge_expired() -> int:
    """清理已过期吊销记录，防止表无限增长"""
    removed = await TokenRevocation.filter(expires_at__lt=int(time.time())).delete()
    logger.info("清理过期 token 吊销记录: %s", removed)
    return removed
