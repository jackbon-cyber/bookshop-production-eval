# -*- coding: utf-8 -*-
"""纯标准库 FastAPI/Starlette 兼容子集：只供单元测试在受限环境使用。"""
import json
import re
import secrets
import time
from datetime import datetime, timezone

REQUEST_ID_HEADER = "X-Request-Id"
REQUEST_ID_CTX = "request_id"
MAX_REQUEST_ID_LEN = 64
SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
SENSITIVE_KEYS = frozenset({"token", "password", "secret", "authorization", "api_key"})


class JsonFormatter:
    """输出单行 JSON 日志"""

    def format(self, record) -> str:
        return json.dumps({
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _sanitize(record.getMessage()),
            "request_id": getattr(record, REQUEST_ID_CTX, "-"),
        }, ensure_ascii=False, default=str)


def _sanitize(text: str) -> str:
    for key in SENSITIVE_KEYS:
        text = re.sub(rf"({key}\s*[:=]\s*)[^\s,;]+", r"\1<redacted>", text, flags=re.IGNORECASE)
    return text


def setup_logging(level: int = 20) -> None:
    """测试环境不安装全局 handler，避免与 pytest 日志捕获互锁。"""
    return None


class RequestIdMiddleware:
    """为每个请求生成或透传 X-Request-Id"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # ASGI scope 的 headers 键为小写，必须按小写查找
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        raw = headers.get(REQUEST_ID_HEADER.lower(), "").strip()
        request_id = (
            raw if raw and len(raw) <= MAX_REQUEST_ID_LEN and SAFE_REQUEST_ID.fullmatch(raw)
            else secrets.token_hex(8)
        )
        import logging

        async def _send(message):
            if message["type"] == "http.response.start":
                message["headers"] = [
                    (k, v) for k, v in message.get("headers") or []
                    if k.decode("latin-1").lower() != REQUEST_ID_HEADER.lower()
                ] + [
                    (REQUEST_ID_HEADER.lower().encode("latin-1"), request_id.encode("latin-1"))
                ]
                logging.getLogger("bookshop.access").info(
                    "%s %s -> %s", scope.get("method"), scope.get("path"), message.get("status"),
                    extra={REQUEST_ID_CTX: request_id},
                )
            await send(message)

        await self.app(scope, receive, _send)
