# -*- coding: utf-8 -*-
"""12 个数据模型。"""
from datetime import datetime

from tortoise import fields
from tortoise.models import Model


def dt_str(value, fmt: str = "%Y-%m-%d %H:%M:%S"):
    if isinstance(value, datetime):
        return value.strftime(fmt)
    return value


def to_dict(obj, mapping: dict = None):
    """模型转 dict：mapping = {输出字段: 源字段}，未提供时取全部普通字段。"""
    if obj is None:
        return {}
    if not mapping:
        mapping = {k: k for k in obj._meta.fields_map.keys() if k != "id"}
        mapping["id"] = "id"
    out = {}
    for key, src in mapping.items():
        val = getattr(obj, src, None)
        if isinstance(val, datetime):
            val = dt_str(val)
        out[key] = val
    return out


class Admin(Model):
    """管理员（表在仓库根 recommendation_system.sql）"""

    id = fields.IntField(pk=True)
    username = fields.CharField(max_length=64, unique=True)
    password = fields.CharField(max_length=128, null=True)
    nickname = fields.CharField(max_length=64, null=True)
    role = fields.CharField(max_length=16, null=True)
    avatar = fields.CharField(max_length=255, null=True)
    phone = fields.CharField(max_length=32, null=True)
    status = fields.IntField(null=True)
    createTime = fields.DatetimeField(null=True)
    updateTime = fields.DatetimeField(null=True)

    class Meta:
        table = "sys_admin"


class User(Model):
    """读者用户"""

    id = fields.IntField(pk=True)
    username = fields.CharField(max_length=64, unique=True)
    password = fields.CharField(max_length=255, null=True)
    nickname = fields.CharField(max_length=64, null=True)
    avatar = fields.CharField(max_length=255, null=True)
    phone = fields.CharField(max_length=32, null=True)
    signature = fields.CharField(max_length=255, null=True)
    role = fields.CharField(max_length=16, null=True)
    status = fields.IntField(null=True)
    profileVersion = fields.IntField(null=True)
    profileText = fields.TextField(null=True)
    createTime = fields.DatetimeField(null=True)
    updateTime = fields.DatetimeField(null=True)

    class Meta:
        table = "app_user"


class Book(Model):
    """图书"""

    id = fields.IntField(pk=True)
    title = fields.CharField(max_length=128)
    author = fields.CharField(max_length=128, null=True)
    publisher = fields.CharField(max_length=128, null=True)
    category = fields.CharField(max_length=64, null=True)
    tags = fields.CharField(max_length=255, null=True)
    isbn = fields.CharField(max_length=32, null=True)
    description = fields.TextField(null=True)
    pages = fields.IntField(null=True)
    price = fields.FloatField(null=True)
    rating = fields.FloatField(null=True)
    ratingCount = fields.IntField(null=True)
    heat = fields.IntField(null=True)
    difficulty = fields.IntField(null=True)
    cover = fields.CharField(max_length=255, null=True)
    coverSource = fields.CharField(max_length=32, null=True)
    status = fields.IntField(null=True)
    createTime = fields.DatetimeField(null=True)
    updateTime = fields.DatetimeField(null=True)

    class Meta:
        table = "book"


class Shelf(Model):
    """书架：想读 want / 在读 reading / 已读 read"""

    id = fields.IntField(pk=True)
    userId = fields.IntField()
    bookId = fields.IntField()
    status = fields.CharField(max_length=16, null=True)
    rating = fields.FloatField(null=True)
    progress = fields.IntField(null=True)
    comment = fields.TextField(null=True)
    createTime = fields.DatetimeField(null=True)
    updateTime = fields.DatetimeField(null=True)

    class Meta:
        table = "book_shelf"


class ReadingPlan(Model):
    id = fields.IntField(pk=True)
    userId = fields.IntField()
    name = fields.CharField(max_length=128, null=True)
    goal = fields.TextField(null=True)
    bookIds = fields.CharField(max_length=255, null=True)
    days = fields.IntField(null=True)
    dailyMinutes = fields.IntField(null=True)
    totalMinutes = fields.IntField(null=True)
    progress = fields.IntField(null=True)
    status = fields.CharField(max_length=16, null=True)
    source = fields.CharField(max_length=16, null=True)
    createTime = fields.DatetimeField(null=True)
    updateTime = fields.DatetimeField(null=True)

    class Meta:
        table = "reading_plan"


class PlanTask(Model):
    """计划逐日任务，支持打卡"""

    id = fields.IntField(pk=True)
    planId = fields.IntField()
    userId = fields.IntField()
    dayIndex = fields.IntField(null=True)
    date = fields.CharField(max_length=16, null=True)
    bookId = fields.IntField(null=True)
    bookTitle = fields.CharField(max_length=128, null=True)
    pages = fields.IntField(null=True)
    minutes = fields.IntField(null=True)
    task = fields.CharField(max_length=255, null=True)
    checked = fields.IntField(null=True)
    checkTime = fields.DatetimeField(null=True)
    createTime = fields.DatetimeField(null=True)

    class Meta:
        table = "plan_task"


class ChatMessage(Model):
    id = fields.IntField(pk=True)
    userId = fields.IntField(null=True)
    sessionId = fields.CharField(max_length=64)
    role = fields.CharField(max_length=16)
    content = fields.TextField(null=True)
    intent = fields.CharField(max_length=32, null=True)
    refs = fields.TextField(null=True)
    hasImage = fields.IntField(null=True)
    tokens = fields.IntField(null=True)
    createTime = fields.DatetimeField(null=True)

    class Meta:
        table = "chat_message"


class AgentRunLog(Model):
    id = fields.IntField(pk=True)
    runId = fields.CharField(max_length=64, null=True)
    userId = fields.IntField(null=True)
    sessionId = fields.CharField(max_length=64, null=True)
    node = fields.CharField(max_length=32)
    intent = fields.CharField(max_length=32, null=True)
    engine = fields.CharField(max_length=16, null=True)
    inputs = fields.TextField(null=True)
    outputs = fields.TextField(null=True)
    toolCalls = fields.TextField(null=True)
    costMs = fields.IntField(null=True)
    status = fields.CharField(max_length=16, null=True)
    error = fields.TextField(null=True)
    createTime = fields.DatetimeField(null=True)

    class Meta:
        table = "agent_run_log"


class MemoryRecord(Model):
    """跨会话长期记忆"""

    id = fields.IntField(pk=True)
    userId = fields.IntField()
    type = fields.CharField(max_length=16, null=True)
    content = fields.TextField(null=True)
    tags = fields.CharField(max_length=255, null=True)
    weight = fields.IntField(null=True)
    source = fields.CharField(max_length=16, null=True)
    sessionId = fields.CharField(max_length=64, null=True)
    createTime = fields.DatetimeField(null=True)
    updateTime = fields.DatetimeField(null=True)

    class Meta:
        table = "memory_record"


class Notice(Model):
    id = fields.IntField(pk=True)
    title = fields.CharField(max_length=128)
    content = fields.TextField(null=True)
    type = fields.CharField(max_length=16, null=True)
    top = fields.IntField(null=True)
    status = fields.IntField(null=True)
    views = fields.IntField(null=True)
    publisher = fields.CharField(max_length=64, null=True)
    createTime = fields.DatetimeField(null=True)
    updateTime = fields.DatetimeField(null=True)

    class Meta:
        table = "sys_notice"


class LlmConfig(Model):
    id = fields.IntField(pk=True)
    key = fields.CharField(max_length=64, unique=True)
    value = fields.CharField(max_length=255, null=True)
    remark = fields.CharField(max_length=255, null=True)
    secret = fields.IntField(null=True)
    editable = fields.IntField(null=True)
    updateTime = fields.DatetimeField(null=True)
    createTime = fields.DatetimeField(null=True)

    class Meta:
        table = "llm_config"


class PromptTemplate(Model):
    id = fields.IntField(pk=True)
    pkey = fields.CharField(max_length=64, unique=True)
    name = fields.CharField(max_length=128, null=True)
    node = fields.CharField(max_length=32, null=True)
    content = fields.TextField(null=True)
    enabled = fields.IntField(null=True)
    remark = fields.CharField(max_length=255, null=True)
    updateTime = fields.DatetimeField(null=True)
    createTime = fields.DatetimeField(null=True)

    class Meta:
        table = "prompt_template"


class TokenRevocation(Model):
    """已吊销 token 的 nonce 记录，按 (role, user_id) 支持批量吊销。"""

    id = fields.IntField(pk=True)
    token_nonce = fields.CharField(max_length=32, unique=True)
    role = fields.CharField(max_length=16)
    user_id = fields.IntField()
    expires_at = fields.IntField()
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "token_revocation"
        indexes = ("role", "user_id")
