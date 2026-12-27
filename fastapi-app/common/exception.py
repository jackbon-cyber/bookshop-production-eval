# -*- coding: utf-8 -*-
"""业务异常：无论成功失败，HTTP 状态码恒为 200，由 body 里的 code 判断。"""
import logging
import secrets
import traceback

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from common.response import FAIL, NOT_FOUND, PARAM_ERROR, UNAUTHORIZED, fail

logger = logging.getLogger("bookshop")


class BizError(Exception):
    """业务异常"""

    def __init__(self, msg: str = "操作失败", code: str = FAIL):
        self.msg = msg
        self.code = code
        super().__init__(msg)


class AuthError(BizError):
    def __init__(self, msg: str = "登录已失效，请重新登录"):
        super().__init__(msg, UNAUTHORIZED)


def register_exception_handlers(app: FastAPI):
    @app.exception_handler(BizError)
    async def _biz_error(_: Request, exc: BizError):
        return JSONResponse(status_code=200, content=fail(exc.msg, exc.code))

    @app.exception_handler(RequestValidationError)
    async def _valid_error(_: Request, exc: RequestValidationError):
        # 契约收口：把 Pydantic 英文报错统一翻译成业务 400 中文提示，
        # 保持既有 {"code","msg","data"} 响应体不变。
        try:
            first = exc.errors()[0]
            loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
            detail = "字段缺失或类型错误" if first.get("type") == "missing" else "字段值不合法"
            msg = f"参数校验失败: {loc} {detail}" if loc else "参数校验失败"
        except Exception:
            msg = "参数校验失败"
        return JSONResponse(status_code=200, content=fail(msg, PARAM_ERROR))

    @app.exception_handler(Exception)
    async def _unknown_error(request: Request, exc: Exception):
        # 安全修复 DEF-008：不把 Python 异常原文（invalid literal for int() 等）透出给客户端，
        # 只在服务端日志里留完整堆栈，响应里给一个可关联的 traceId。
        trace_id = secrets.token_hex(6)
        logger.error(
            "unhandled error [%s] on %s %s: %s\n%s",
            trace_id, request.method, request.url.path, exc, traceback.format_exc(),
        )
        return JSONResponse(
            status_code=200,
            content=fail(f"服务器处理失败，请稍后重试（排查码 {trace_id}）", FAIL),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        # 安全修复 DEF-026：未命中路由 / 方法不允许 / 静态文件缺失，也返回统一响应体，
        # 不再透 FastAPI 原生的 {"detail": "Not Found"}（前端拦截器无 code 时会静默失败）。
        code = NOT_FOUND if exc.status_code in (404, 405) else str(exc.status_code)
        msg = "接口不存在" if exc.status_code == 404 else (
            "请求方法不允许" if exc.status_code == 405 else (str(exc.detail) or "请求失败")
        )
        return JSONResponse(status_code=exc.status_code, content=fail(msg, code))
