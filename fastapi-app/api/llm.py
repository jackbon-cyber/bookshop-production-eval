# -*- coding: utf-8 -*-
"""模型配置：查看 / 保存（热生效）/ 连接测试"""
import logging

from fastapi import APIRouter, Depends

from agent import llm
from common.deps import current_user, require_admin
from common.response import ok

logger = logging.getLogger("bookshop.llm_api")

router = APIRouter(prefix="/llm", tags=["模型配置"])


@router.get("/config")
async def get_config(_: dict = Depends(require_admin)):
    return ok(await llm.public_config())


@router.post("/config")
async def save_config(body: dict, _: dict = Depends(require_admin)):
    result = await llm.save_config(body or {})
    return ok({**result, "config": await llm.public_config()}, "配置已保存并热生效")


@router.post("/test")
async def test(body: dict = None, _: dict = Depends(require_admin)):
    return ok(await llm.test_connection(body or {}), "测试完成")


@router.get("/status")
async def status():
    """轻量状态：门户端也会用来显示当前引擎"""
    config = await llm.load_config()
    return ok({
        "llmEnabled": llm.llm_enabled(config),
        "chatModel": config.get("chatModel"),
        "visionModel": config.get("visionModel"),
        "embedModel": config.get("embedModel"),
        "baseUrl": config.get("baseUrl"),
    })


@router.post("/reload")
async def reload(_: dict = Depends(require_admin)):
    llm.reload_config()
    return ok(await llm.public_config(), "配置已重新加载")
