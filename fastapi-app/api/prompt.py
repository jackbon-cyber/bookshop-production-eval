# -*- coding: utf-8 -*-
"""Prompt 模块在线编辑"""
import logging

from fastapi import APIRouter, Depends

from agent import prompts
from common.deps import require_admin
from common.exception import BizError
from common.response import ok

logger = logging.getLogger("bookshop.prompt_api")

router = APIRouter(prefix="/prompt", tags=["Prompt"])


@router.get("/list")
async def list_prompts(_: dict = Depends(require_admin)):
    return ok(await prompts.list_prompts())


@router.post("/save")
async def save(body: dict, _: dict = Depends(require_admin)):
    try:
        return ok(await prompts.save_prompt(body or {}), "模板已保存，立即生效")
    except ValueError as exc:
        raise BizError(str(exc), "400")


@router.put("/toggle")
async def toggle(body: dict, _: dict = Depends(require_admin)):
    try:
        return ok(await prompts.toggle_prompt(int(body.get("id") or 0), body.get("enabled")), "状态已更新")
    except ValueError as exc:
        raise BizError(str(exc), "400")


@router.get("/defaults")
async def defaults(_: dict = Depends(require_admin)):
    return ok({key: value for key, value in prompts.DEFAULTS.items()})
