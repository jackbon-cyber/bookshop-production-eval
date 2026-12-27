# -*- coding: utf-8 -*-
"""文件：上传 / 下载 / 封面占位图（Pillow 实时生成）"""
import logging
import os

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response

import settings
from common.cover import generate_cover
from common.deps import require_admin, require_login
from common.exception import BizError
from common.response import ok
from common.security import media_ok, safe_filename
from models import Book
from api.multimodal import public_view, save_upload

logger = logging.getLogger("bookshop.files")

router = APIRouter(prefix="/files", tags=["文件"])


@router.get("/image/{tail:path}")
async def image_file(tail: str, e: str = Query(""), s: str = Query("")):
    """安全修复 DEF-012：上传图片不再静态公开，只接受 abs_url 签发的临时签名链接"""
    rel = f"files/image/{tail}"
    if not media_ok(rel, e, s):
        raise BizError("图片链接无效或已过期，请重新打开页面", "403")
    root = os.path.realpath(settings.IMAGE_DIR)
    real = os.path.realpath(os.path.join(settings.IMAGE_DIR, tail.replace("\\", "/")))
    if not real.startswith(root + os.sep) or not os.path.isfile(real):
        raise BizError("文件不存在", "404")
    return FileResponse(real)


@router.post("/upload")
async def upload(file: UploadFile = File(...), _: dict = Depends(require_login)):
    """安全修复 DEF-012：上传不再对匿名开放"""
    return ok(public_view(await save_upload(file)), "上传成功")


@router.get("/download/{filename}")
async def download(filename: str, _: dict = Depends(require_admin)):
    # 安全修复 DEF-012：原图下载收敛为管理员专用，并拦住 ../ 穿越
    name = safe_filename(filename)
    if not name:
        raise BizError("文件名不合法", "400")
    for root in (settings.UPLOAD_DIR, settings.IMAGE_DIR, settings.COVER_DIR):
        for dirpath, _dirs, files in os.walk(root):
            if name in files:
                return FileResponse(os.path.join(dirpath, name), filename=name)
    raise BizError("文件不存在", "404")


@router.get("/cover/{book_id}")
async def cover(book_id: str, refresh: int = 0):
    """封面占位图：库里有真实封面直接 302，否则 Pillow 生成；非数字 id 当作静态封面名"""
    if not book_id.isdigit():
        name = safe_filename(book_id)
        for dirpath, _dirs, names in os.walk(settings.COVER_DIR):
            if name in names:
                return FileResponse(os.path.join(dirpath, name))
        raise BizError("封面不存在", "404")
    book = await Book.filter(id=int(book_id)).first()
    if not book:
        raise BizError("图书不存在", "404")
    if book.cover and not refresh:
        if book.cover.startswith("http"):
            return RedirectResponse(book.cover)
        path = os.path.join(settings.BASE_DIR, book.cover)
        if os.path.exists(path):
            return FileResponse(path)
    rel = generate_cover(book.title, book.author or "", book.category or "", book.id)
    book.cover = rel
    book.coverSource = "generated"
    await book.save()
    return FileResponse(os.path.join(settings.BASE_DIR, rel))


@router.get("/dirs")
async def dirs(_: dict = Depends(require_admin)):
    """安全修复 DEF-012：目录统计仅管理员可见，且不再外泼绝对路径与部署主机"""
    def _stat(root):
        if not os.path.isdir(root):
            return {"path": "", "files": 0, "sizeKb": 0}
        count, size = 0, 0
        for dirpath, _d, files in os.walk(root):
            for name in files:
                count += 1
                try:
                    size += os.path.getsize(os.path.join(dirpath, name))
                except OSError:
                    pass
        return {"path": os.path.relpath(root, settings.BASE_DIR).replace("\\", "/"),
                "files": count, "sizeKb": round(size / 1024, 1)}

    return ok({
        "upload": _stat(settings.UPLOAD_DIR),
        "image": _stat(settings.IMAGE_DIR),
        "cover": _stat(settings.COVER_DIR),
        "maxImageMb": settings.MAX_IMAGE_MB,
    })
