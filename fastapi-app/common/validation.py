# -*- coding: utf-8 -*-
"""核心写接口 Pydantic 请求模型。

**为什么 extra="ignore"**：兼容前端历史请求里的冗余字段，
避免新增强校验后把合法老客户端挡在门外；必填与类型仍严格校验。
"""
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

MAX_USERNAME = 64
MAX_PASSWORD = 64
MAX_NICKNAME = 32
MAX_PHONE = 32
MAX_TITLE = 128
MAX_CONTENT = 4000
MAX_TYPE = 16
MAX_AUTHOR = 64
MAX_ISBN = 32
MAX_CATEGORY = 64
MAX_COVER = 255


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class LoginBody(StrictModel):
    username: str = Field(default="", max_length=MAX_USERNAME)
    password: str = Field(default="", max_length=MAX_PASSWORD)
    role: str = Field(default="", max_length=MAX_TYPE)


class RegisterBody(StrictModel):
    username: str = Field(min_length=1, max_length=MAX_USERNAME)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)
    nickname: str = Field(default="", max_length=MAX_NICKNAME)
    phone: str = Field(default="", max_length=MAX_PHONE)


class PasswordBody(StrictModel):
    oldPassword: str = Field(default="", max_length=MAX_PASSWORD)
    newPassword: str = Field(default="", max_length=MAX_PASSWORD)


class NoticeBody(StrictModel):
    """公告写入契约：新增要求标题与类型，更新允许部分字段。"""
    model_config = ConfigDict(extra="allow")

    id: Optional[int] = None
    title: Optional[str] = Field(default=None, max_length=MAX_TITLE)
    content: Optional[str] = Field(default=None, max_length=MAX_CONTENT)
    type: Optional[str] = Field(default=None, max_length=MAX_TYPE)
    top: Optional[int] = None
    status: Optional[int] = None


class BookWriteBody(StrictModel):
    """图书写接口模型：extra=allow 保留全部既有字段，更新时允许部分字段。"""
    model_config = ConfigDict(extra="allow")

    id: Optional[int] = None
    title: Optional[str] = Field(default=None, max_length=MAX_TITLE)
    author: Optional[str] = Field(default=None, max_length=MAX_AUTHOR)
    publisher: Optional[str] = Field(default=None, max_length=MAX_AUTHOR)
    category: Optional[str] = Field(default=None, max_length=MAX_CATEGORY)
    tags: Optional[str] = Field(default=None, max_length=MAX_COVER)
    isbn: Optional[str] = Field(default=None, max_length=MAX_ISBN)
    description: Optional[str] = Field(default=None, max_length=MAX_CONTENT)
    pages: Optional[int] = Field(default=None, ge=1, le=100000)
    price: Optional[float] = Field(default=None, ge=0)
    rating: Optional[float] = Field(default=None, ge=0, le=5)
    ratingCount: Optional[int] = Field(default=None, ge=0)
    status: Optional[int] = Field(default=None, ge=0, le=2)
