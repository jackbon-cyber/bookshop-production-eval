# -*- coding: utf-8 -*-
"""登录失败限流（安全修复 DEF-028）。

进程内计数即可满足演示与单实例部署：多实例场景应换成 Redis。
键 = 客户端 IP + 账号，避免单一账号被当成全局开关。
"""
import threading
import time

import settings


class _Bucket:
    __slots__ = ("fails", "locked_until")

    def __init__(self):
        self.fails = []          # 失败时间戳（滑动窗口）
        self.locked_until = 0.0  # 锁定到期时间


_lock = threading.Lock()
_buckets = {}
_last_gc = 0.0


def _gc(now: float):
    """顺带清理过期键，防止长期运行内存膨胀"""
    global _last_gc
    if now - _last_gc < 300:
        return
    _last_gc = now
    horizon = now - max(settings.LOGIN_FAIL_WINDOW_SEC, settings.LOGIN_FAIL_LOCK_SEC) * 2
    for key in [k for k, b in _buckets.items() if not b.fails and b.locked_until < horizon]:
        _buckets.pop(key, None)


def blocked_seconds(key: str) -> int:
    """剩余锁定秒数，0 表示未锁定"""
    with _lock:
        bucket = _buckets.get(key)
        if not bucket:
            return 0
        left = bucket.locked_until - time.time()
        return int(left) + 1 if left > 0 else 0


def record_failure(key: str) -> int:
    """记一次失败，返回剩余可尝试次数"""
    now = time.time()
    with _lock:
        bucket = _buckets.setdefault(key, _Bucket())
        bucket.fails = [t for t in bucket.fails if now - t < settings.LOGIN_FAIL_WINDOW_SEC]
        bucket.fails.append(now)
        _gc(now)
        if len(bucket.fails) >= settings.LOGIN_FAIL_LIMIT:
            bucket.locked_until = now + settings.LOGIN_FAIL_LOCK_SEC
            bucket.fails = []
            return 0
        return max(0, settings.LOGIN_FAIL_LIMIT - len(bucket.fails))


def reset(key: str):
    with _lock:
        _buckets.pop(key, None)


def client_ip(request) -> str:
    """取客户端 IP：优先 X-Forwarded-For 首段（部署在反代后面）"""
    try:
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if fwd:
            return fwd[:64]
        return request.client.host if request.client else "unknown"
    except Exception:
        return "unknown"
