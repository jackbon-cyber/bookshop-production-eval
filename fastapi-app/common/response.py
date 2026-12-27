# -*- coding: utf-8 -*-
"""统一响应体：{"code": "200", "msg": "请求成功", "data": ...}"""
from typing import Any

OK = "200"
FAIL = "500"
UNAUTHORIZED = "401"
NOT_FOUND = "404"
PARAM_ERROR = "400"


def ok(data: Any = None, msg: str = "请求成功") -> dict:
    return {"code": OK, "msg": msg, "data": data}


def fail(msg: str = "操作失败", code: str = FAIL, data: Any = None) -> dict:
    return {"code": code, "msg": msg, "data": data}


def page(items: list, total: int, pageNum: int = 1, pageSize: int = 10) -> dict:
    return {
        "list": items,
        "total": total,
        "pageNum": pageNum,
        "pageSize": pageSize,
        "pages": (total + pageSize - 1) // pageSize if pageSize else 0,
    }
