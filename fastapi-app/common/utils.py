# -*- coding: utf-8 -*-
"""通用小工具"""
import json
import re
from datetime import date, datetime, timedelta
from typing import Any

import settings


def now() -> datetime:
    return datetime.now()


def today() -> date:
    return datetime.now().date()


def day_after(days: int) -> date:
    return (datetime.now() + timedelta(days=int(days))).date()


def json_dumps(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        return str(value)


def json_loads(value: Any, default: Any = None):
    if value is None or value == "":
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return default


def abs_url(path: str) -> str:
    """把站内相对路径拼成外链，封面 / 上传图统一走这里"""
    if not path:
        return path
    if path.startswith("http://") or path.startswith("https://"):
        return path
    base = settings.SERVER_HOST.rstrip("/")
    rel = path.lstrip("/")
    url = f"{base}/{rel}"
    # 安全修复 DEF-012：用户上传的图片走带签名的临时链接，封面等公开资源仍为直链
    if rel.replace("\\", "/").startswith("files/image/"):
        from common.security import media_sign

        exp, sig = media_sign(rel)
        return f"{url}?e={exp}&s={sig}"
    return url


def split_tags(value: str) -> list:
    if not value:
        return []
    for sep in (",", "，", "|", " "):
        if sep in value:
            return [t.strip() for t in value.split(sep) if t.strip()]
    return [value.strip()]


def truncate(text: str, size: int = 200) -> str:
    text = text or ""
    return text if len(text) <= size else text[: size - 1] + "…"


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def clamp_float(value: Any, ge: float, le: float, default: float = 0.0) -> float:
    """安全修复 DEF-006：读数出口把历史脏值夹回合法区间（写入口仍靠 need_number 直接 400 拒收）"""
    number = to_float(value, default)
    return min(max(number, ge), le)


# ---------------------------------------------------------------- 入参校验
# 安全修复 DEF-006 / DEF-008：接口层的类型转换一律走这里，非法值抛 BizError(400)，
# 不再把 int('abc') 的 ValueError 漏到全局 handler 变成 500。
_NUMBER_RE = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)$")


def need_number(value: Any, field: str, ge: float = None, le: float = None,
                integer: bool = False, default: float = None):
    """把 body 里的值转为数字并校验区间；None/空串返回 default"""
    from common.exception import BizError

    if value is None or (isinstance(value, str) and not value.strip()):
        if default is None:
            raise BizError(f"{field}不能为空", "400")
        return default
    if isinstance(value, bool) or not _NUMBER_RE.match(str(value).strip()):
        raise BizError(f"{field}必须是数字", "400")
    num = float(value)
    if integer:
        if not float(num).is_integer():
            raise BizError(f"{field}必须是整数", "400")
        num = int(num)
    if ge is not None and num < ge:
        raise BizError(f"{field}不能小于 {ge}", "400")
    if le is not None and num > le:
        raise BizError(f"{field}不能大于 {le}", "400")
    return num


def need_id(value: Any, field: str = "ID") -> int:
    """安全修复 DEF-008：bookId / planId 一类的标识转换，非法值给 400 而不是 500"""
    from common.exception import BizError

    text = str(value if value is not None else "").strip()
    if not text.isdigit() or int(text) <= 0:
        raise BizError(f"{field}不合法", "400")
    return int(text)


# 安全修复 DEF-030：入库前洗掉 HTML 标签与残留控制字符（与前端 MarkdownView 清洗形成纵深）
_TAG_RE = re.compile(r"<[^>]*>")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(value: Any, limit: int = 200, field: str = "内容") -> str:
    """去掉 HTML 标签/控制字符并限定长度"""
    text = _CTRL_RE.sub("", str(value if value is not None else ""))
    text = _TAG_RE.sub("", text).strip()
    if len(text) > limit:
        text = text[:limit]
    return text


def html_field(value: Any) -> bool:
    """是否含有 HTML 标签（用于拒收而非静默括掉）"""
    return bool(_TAG_RE.search(str(value or "")))
