# -*- coding: utf-8 -*-
"""SQLite 演示库自动初始化（MySQL 场景请手工导入两个 SQL 文件）。"""
import logging
from datetime import datetime, timedelta

from common.security import hash_password, needs_hash_upgrade, unwrap_plain
from models import (Admin, Book, ChatMessage, LlmConfig, MemoryRecord, Notice, PlanTask,
                    PromptTemplate, ReadingPlan, Shelf, User)
from seed_data import ADMIN, LLM_CONFIGS, NOTICES, READERS, book_rows, shelf_rows

logger = logging.getLogger("bookshop.bootstrap")


async def seed_all(force: bool = False) -> dict:
    """灌入种子数据：图书 + 读者 + 书架 + 公告 + 模型配置 + Prompt 模板"""
    from agent import prompts as prompt_center

    stats = {}
    now = datetime.now()
    if force or await Book.all().count() == 0:
        for row in book_rows():
            await Book.create(**row, createTime=now, updateTime=now)
    stats["books"] = await Book.all().count()

    if force or await Admin.all().count() == 0:
        # 安全修复 DEF-002：不再直接把明文写进 sys_admin.password
        await Admin.create(**{**ADMIN, "password": hash_password(ADMIN["password"])},
                           avatar="", createTime=now, updateTime=now)
    stats["admins"] = await Admin.all().count()

    if force or await User.all().count() == 0:
        for reader in READERS:
            await User.create(
                username=reader["username"], password=hash_password(reader["password"]),
                nickname=reader["nickname"], phone=reader["phone"], signature=reader["signature"],
                avatar="", role="reader", status=1, profileVersion=0, profileText="",
                createTime=now, updateTime=now,
            )
    stats["readers"] = await User.all().count()

    if force or await Shelf.all().count() == 0:
        for row in shelf_rows():
            offset = row.pop("daysAgo")
            stamp = now - timedelta(days=offset)
            await Shelf.create(**row, createTime=stamp, updateTime=stamp)
    stats["shelves"] = await Shelf.all().count()

    if force or await Notice.all().count() == 0:
        for title, content, type_, top, days in NOTICES:
            stamp = now - timedelta(days=days)
            await Notice.create(
                title=title, content=content, type=type_, top=top, status=1,
                views=days * 7, publisher="admin", createTime=stamp, updateTime=stamp,
            )
    stats["notices"] = await Notice.all().count()

    if force or await LlmConfig.all().count() == 0:
        for key, value, remark, secret in LLM_CONFIGS:
            await LlmConfig.create(key=key, value=value, remark=remark, secret=secret, editable=1,
                                   createTime=now, updateTime=now)
    stats["llmConfigs"] = await LlmConfig.all().count()

    stats["prompts"] = await prompt_center.seed_prompts()
    logger.info("seed done: %s", stats)
    return stats


async def demo_chat(seed_user_id: int = 1) -> int:
    """给演示读者补几条历史对话，方便大屏趋势有数据"""
    if await ChatMessage.all().count():
        return 0
    samples = [
        ("推荐几本类似三体的硬科幻", "recommend"),
        ("我想两周读完《人类简史》和《万历十五年》，帮我安排", "plan"),
    ]
    created = 0
    for offset, (content, intent) in enumerate(samples, start=1):
        stamp = datetime.now() - timedelta(days=offset)
        await ChatMessage.create(userId=seed_user_id, sessionId="default", role="user",
                                 content=content, intent=intent, hasImage=0, createTime=stamp)
        await ChatMessage.create(userId=seed_user_id, sessionId="default", role="assistant",
                                 content="（历史演示记录）已记录你的偏好，可在门户端继续追问。",
                                 intent=intent, hasImage=0, createTime=stamp + timedelta(seconds=5))
        created += 2
    return created


async def migrate_plaintext_passwords() -> dict:
    """安全修复 DEF-002：把存量明文口令（sys_admin）与 plain: 前缀（app_user）统一升级为 pbkdf2。

    库里存的本来就是原文，因此重算摘要是无损的；已是 pbkdf2 的记录会被跳过，可重复执行。
    MySQL 场景（DB_AUTO_INIT=0）也会在主进程 _warmup 里调用一次。
    """
    result = {"admins": 0, "readers": 0}
    now = datetime.now()
    for admin in await Admin.all():
        stored = admin.password or ""
        if needs_hash_upgrade(stored):
            admin.password = hash_password(unwrap_plain(stored))
            admin.updateTime = now
            await admin.save()
            result["admins"] += 1
    for user in await User.all():
        stored = user.password or ""
        if needs_hash_upgrade(stored):
            user.password = hash_password(unwrap_plain(stored))
            user.updateTime = now
            await user.save()
            result["readers"] += 1
    if result["admins"] or result["readers"]:
        logger.info("已将明文/plain 口令升级为 pbkdf2：%s", result)
    return result


async def ensure_schema_and_seed():
    """SQLite 演示场景：建表 + 种子 + 演示会话"""
    from tortoise import Tortoise

    conn = Tortoise.get_connection("default")
    exists = await conn.execute_query_dict(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='book'"
    )
    if not exists:
        await Tortoise.generate_schemas(safe=True)
        logger.info("sqlite schemas generated")
    stats = await seed_all()
    await demo_chat()
    return stats
