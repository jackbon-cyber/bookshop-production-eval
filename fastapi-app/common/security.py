# -*- coding: utf-8 -*-
"""密码摘要（pbkdf2）与 HMAC Token（Header: token）"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import time

import settings

_TOKEN_SEP = "."
_LEGACY_PLAIN = "plain:"


def hash_password(raw: str) -> str:
    """pbkdf2_sha256$iterations$salt$hash"""
    if not raw:
        return ""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", raw.encode(), salt.encode(), settings.PBKDF2_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${settings.PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(raw: str, stored: str) -> bool:
    if not stored:
        return False
    if stored.startswith(_LEGACY_PLAIN):
        return hmac.compare_digest(raw or "", stored[len(_LEGACY_PLAIN):])
    if not stored.startswith("pbkdf2_sha256$"):
        # 安全修复 DEF-002：未加前缀的明文不再参与比对（由 bootstrap 启动时迁移为 pbkdf2）。
        # 仅当显式打开 ALLOW_LEGACY_PLAINTEXT_LOGIN 时才兼容，用于迁移失败时应急回滚。
        if not settings.ALLOW_LEGACY_PLAINTEXT_LOGIN:
            return False
        return hmac.compare_digest(raw or "", stored)
    try:
        _, iters, salt, digest = stored.split("$")
        calc = hashlib.pbkdf2_hmac(
            "sha256", (raw or "").encode(), salt.encode(), int(iters)
        ).hex()
        return hmac.compare_digest(calc, digest)
    except Exception:
        return False


def needs_hash_upgrade(stored: str) -> bool:
    """存量口令是否需要重算为 pbkdf2（明文或 plain: 前缀）"""
    stored = stored or ""
    return bool(stored) and not stored.startswith("pbkdf2_sha256$")


def unwrap_plain(stored: str) -> str:
    """取 plain: 前缀里的原文；非 plain: 前缀返回原值"""
    stored = stored or ""
    return stored[len(_LEGACY_PLAIN):] if stored.startswith(_LEGACY_PLAIN) else stored


def check_password_policy(raw: str, field: str = "密码") -> str:
    """安全修复 DEF-029：全站统一的口令强度校验（注册/改密/管理员重置均走这里）"""
    from common.exception import BizError

    value = raw or ""
    if len(value) < settings.MIN_PASSWORD_LEN:
        raise BizError(f"{field}至少 {settings.MIN_PASSWORD_LEN} 位", "400")
    if len(value) > 64:
        raise BizError(f"{field}过长", "400")
    return value


def wrap_plain(raw: str) -> str:
    """种子数据里的明文口令，首次登录成功后自动升级为 pbkdf2"""
    return f"{_LEGACY_PLAIN}{raw}"


def create_token(user_id: int, role: str = "reader", days: int = None) -> str:
    """签发 token。安全修复 DEF-010：role 直接进入签名载荷，下游不得只用 userId 定位记录。"""
    days = days or settings.TOKEN_TTL_DAYS
    exp = int(time.time()) + days * 86400
    payload = f"{user_id}{_TOKEN_SEP}{role}{_TOKEN_SEP}{exp}{_TOKEN_SEP}{secrets.token_hex(4)}{_TOKEN_SEP}{int(time.time())}"
    body = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    sig = _sign(body)
    return f"{body}{_TOKEN_SEP}{sig}"


def parse_token(token: str):
    """返回 dict(userId, role, exp)；非法或过期返回 None"""
    if not token:
        return None
    token = token.replace("Bearer ", "").strip()
    if _TOKEN_SEP not in token:
        return None
    body, _, sig = token.rpartition(_TOKEN_SEP)
    if not body or not hmac.compare_digest(sig, _sign(body)):
        return None
    try:
        pad = "=" * (-len(body) % 4)
        payload = base64.urlsafe_b64decode(body + pad).decode()
        user_id, role, exp, _nonce, iat = payload.split(_TOKEN_SEP)
        if int(exp) < time.time():
            return None
        return {"userId": int(user_id), "role": role, "exp": int(exp), "_nonce": _nonce, "iat": int(iat)}
    except Exception:
        return None


def _sign(body: str) -> str:
    return hmac.new(
        settings.APP_SECRET_KEY.encode(), body.encode(), hashlib.sha256
    ).hexdigest()[:43]


def safe_filename(name: str) -> str:
    name = os.path.basename(name or "file")
    name = re.sub(r"[^\w.\-]+", "_", name, flags=re.UNICODE)
    return name[-120:] or "file"


# ---------------------------------------------------------------- 媒体签名链接
# 安全修复 DEF-012：<img> 无法带 Authorization/Header，因此用短期 HMAC 签名代替鉴权，
# 上传者以外的人无法枚举或长久转发图片链接。
def media_sign(rel: str, ttl: int = None) -> tuple:
    rel = (rel or "").replace("\\", "/").lstrip("/")
    exp = int(time.time()) + (ttl or settings.MEDIA_URL_TTL_SEC)
    return exp, _sign(f"media.{rel}.{exp}")


def media_ok(rel: str, exp, sig) -> bool:
    rel = (rel or "").replace("\\", "/").lstrip("/")
    try:
        exp_i = int(exp)
    except (TypeError, ValueError):
        return False
    if exp_i < time.time() or not sig:
        return False
    return hmac.compare_digest(_sign(f"media.{rel}.{exp_i}"), str(sig)[:43])
