# -*- coding: utf-8 -*-
"""拍照搜书：上传 → 识图 → 回查书库并推荐"""
import logging
import os
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, UploadFile

import settings
from agent import llm, memory, multimodal
from agent.graph import run_agent
from api.chat import _scope
from common.deps import current_user, visitor_id
from common.exception import BizError
from common.response import ok
from common.utils import abs_url, clean_text
from models import Book

logger = logging.getLogger("bookshop.multimodal_api")

router = APIRouter(prefix="/multimodal", tags=["多模态"])

IMAGE_SUFFIX = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
CHUNK = 1024 * 256


def _save_dir() -> str:
    path = os.path.join(settings.IMAGE_DIR, datetime.now().strftime("%Y%m%d"))
    os.makedirs(path, exist_ok=True)
    return path


def public_view(saved: dict) -> dict:
    """安全修复 DEF-027：对外只给相对路径与可访问 URL，绝不返回服务器绝对路径"""
    return {k: v for k, v in saved.items() if k != "absPath"}


def resolve_image(path: str) -> tuple:
    """只允许读上传目录内的图片，拦住 ../ 与绝对路径；返回 (相对路径, 磁盘绝对路径)"""
    raw = str(path or "").strip().replace("\\", "/")
    if not raw:
        raise BizError("请先上传图片", "400")
    if raw.startswith(("http://", "https://")):
        parsed = raw.split(settings.SERVER_HOST.rstrip("/"), 1)
        raw = parsed[-1].lstrip("/") if len(parsed) > 1 else ""
    if os.path.isabs(raw) or ".." in raw.split("/"):
        raise BizError("图片路径不合法", "400")
    candidate = os.path.join(settings.BASE_DIR, raw)
    if not os.path.exists(candidate):
        candidate = os.path.join(settings.UPLOAD_DIR, raw.lstrip("/"))
    real = os.path.realpath(candidate)
    roots = [os.path.realpath(settings.UPLOAD_DIR), os.path.realpath(settings.IMAGE_DIR),
             os.path.realpath(settings.COVER_DIR)]
    if not any(real == root or real.startswith(root + os.sep) for root in roots):
        raise BizError("图片路径不合法", "400")
    if os.path.splitext(real)[1].lower() not in IMAGE_SUFFIX:
        raise BizError("仅支持图片文件", "400")
    rel = os.path.relpath(real, settings.BASE_DIR).replace("\\", "/")
    return rel, real


async def save_upload(file: UploadFile) -> dict:
    if not file or not file.filename:
        raise BizError("请选择图片", "400")
    suffix = (os.path.splitext(file.filename)[1] or ".jpg").lower()
    if suffix not in IMAGE_SUFFIX:
        raise BizError("仅支持 jpg/png/webp/gif/bmp 图片", "400")
    content_type = (file.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        raise BizError("上传内容不是图片", "400")
    name = f"{datetime.now().strftime('%H%M%S')}_{uuid.uuid4().hex[:8]}{suffix}"
    abs_path = os.path.join(_save_dir(), name)
    limit = settings.MAX_IMAGE_MB * 1024 * 1024
    size = 0
    # 修复 DEF-033 背后的资源问题：边读边写 + 超限即断，不再先把任意大小的体读进内存
    with open(abs_path, "wb") as f:
        while True:
            chunk = await file.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                f.close()
                os.remove(abs_path)
                raise BizError(f"图片不能超过 {settings.MAX_IMAGE_MB}MB", "400")
            f.write(chunk)
    if size <= 0:
        os.remove(abs_path)
        raise BizError("图片内容为空", "400")
    rel = os.path.relpath(abs_path, settings.BASE_DIR).replace("\\", "/")
    return {"path": rel, "absPath": abs_path, "url": abs_url(rel), "size": size}


@router.post("/upload")
async def upload(file: UploadFile = File(...), _: dict = Depends(current_user)):
    return ok(public_view(await save_upload(file)), "上传成功")


@router.post("/recognize")
async def recognize(body: dict, _: dict = Depends(current_user)):
    """对已上传的图片做识别（视觉模型 → PIL 降级）"""
    rel, abs_path = resolve_image(body.get("image") or "")
    info = await multimodal.analyze(abs_path)
    info["query"] = multimodal.build_query(info, "")
    engine = "vision" if info.get("engine") == "vision" else "rule"
    return ok({
        "image": rel, "url": abs_url(rel), "recognized": info, "engine": engine,
        "llmEnabled": llm.llm_enabled(),
        "hint": "视觉模型识别" if engine == "vision" else "未配置视觉模型，已降级为本地图像特征分析",
    })


@router.post("/search")
async def search(file: UploadFile = File(default=None), image: str = Form(default=""),
                 question: str = Form(default=""), sessionId: str = Form(default="camera"),
                 me=Depends(current_user), visitor: str = Depends(visitor_id)):
    """拍照搜书：识图 → 检索 → 推荐（一次完整 Agent 协作）"""
    if file is not None and getattr(file, "filename", ""):
        saved = await save_upload(file)
        image = saved["path"]
    if not image:
        raise BizError("请上传封面照片", "400")
    image = str(image)[:180]
    user_id, sid = _scope(me, visitor, (sessionId or "camera").strip()[:32] or "camera")
    query = clean_text(question, 200, "问题") or "帮我识别这张封面并找书"
    result = await run_agent(query, user_id, sid or "camera", image)
    if sid is not None:
        await memory.save_turn(
            user_id, sid, f"[拍照] {query}", result["answer"], result["intent"],
            refs={"image": image, "books": [b.get("bookId") for b in result["recommendations"]]},
            has_image=1,
        )
    matched = []
    title = (result.get("imageInfo") or {}).get("title") or ""
    if title:
        for book in await Book.filter(title__contains=title[:12]).limit(5):
            matched.append({"id": book.id, "title": book.title, "author": book.author,
                            "cover": abs_url(book.cover or f"/files/cover/{book.id}")})
    return ok({
        "image": image, "imageUrl": abs_url(image),
        "recognized": result.get("imageInfo") or {},
        "answer": result["answer"],
        "recommendations": result["recommendations"],
        "matched": matched,
        "trace": result["trace"],
        "intent": result["intent"],
        "engine": "llm" if llm.llm_enabled() else "rule",
        "costMs": result["costMs"],
    }, "识别完成")
