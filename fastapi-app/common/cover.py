# -*- coding: utf-8 -*-
"""封面：本地 Pillow 生成 + 网络真实封面抓取（douban / openlibrary / google）"""
import asyncio
import hashlib
import io
import json
import logging
import os
import random
from datetime import datetime

import httpx
from PIL import Image, ImageDraw, ImageFont

import settings
from common.security import safe_filename
from common.utils import truncate

logger = logging.getLogger("bookshop.cover")

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
_FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]

# 批量抓取进度（内存态，管理端 /book/cover/status 读取）
# 修复 DEF-034：失败原因需要可反馈，因此额外记录 errors / failedBooks / durationSec
COVER_JOB = {
    "running": False,
    "total": 0,
    "done": 0,
    "success": 0,
    "failed": 0,
    "skip": 0,
    "current": "",
    "startedAt": None,
    "finishedAt": None,
    "durationSec": 0,
    "errors": {},
    "failedBooks": [],
    "logs": [],
}


def _font(size: int):
    for path in _FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _palette(seed: str):
    digest = hashlib.md5(seed.encode()).digest()
    h = random.Random(digest).randint(0, 360)
    return [
        ((h + step * 24) % 360) for step in range(3)
    ], h


def _hsv2rgb(h: float, s: float, v: float):
    import colorsys

    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb(h / 360.0, s, v))


def generate_cover(title: str, author: str = "", category: str = "", book_id: int = 0) -> str:
    """生成一张渐变底 + 竖排书名的封面，返回站内相对路径"""
    width, height = 420, 600
    _, hue = _palette(f"{title}{book_id}")
    top = _hsv2rgb(hue, 0.55, 0.92)
    bottom = _hsv2rgb((hue + 40) % 360, 0.7, 0.42)
    img = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / height
        color = tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3))
        draw.line([(0, y), (width, y)], fill=color)
    draw.rectangle([18, 18, width - 18, height - 18], outline=(255, 255, 255, 180), width=2)

    title_font = _font(52)
    sub_font = _font(24)
    label_font = _font(20)

    # 书名竖排（中文排版更像一个书封）
    chars = [c for c in (title or "未命名") if c.strip()][:10]
    x = width // 2 - 26
    y = 70
    for ch in chars:
        bbox = draw.textbbox((0, 0), ch, font=title_font)
        draw.text((x, y), ch, font=title_font, fill=(255, 255, 255))
        y += (bbox[3] - bbox[1]) + 12
    if not chars:
        y = 120

    draw.text(
        (40, height - 150),
        truncate(author or "佚名", 18),
        font=sub_font,
        fill=(255, 255, 255),
    )
    draw.text(
        (40, height - 105),
        truncate(category or "图书", 18),
        font=label_font,
        fill=(235, 235, 235),
    )
    draw.text((40, 40), "BOOKSHOP", font=label_font, fill=(255, 255, 255))

    os.makedirs(settings.COVER_DIR, exist_ok=True)
    name = f"gen_{book_id or hashlib.md5(title.encode()).hexdigest()[:10]}.jpg"
    path = os.path.join(settings.COVER_DIR, name)
    img.save(path, "JPEG", quality=86)
    return f"files/cover/{name}"


# ------------------------------------------------------------------ 网络抓取
async def _get_json(client: httpx.AsyncClient, url: str, **kw):
    resp = await client.get(url, headers={"User-Agent": _UA, **kw.get("headers", {})}, timeout=12)
    resp.raise_for_status()
    return resp.json()


async def _search_douban(client: httpx.AsyncClient, title: str, author: str) -> str:
    data = await _get_json(
        client,
        "https://book.douban.com/j/subject_suggest",
        params={"q": title},
        headers={"Referer": "https://book.douban.com/"},
    )
    items = data if isinstance(data, list) else []
    for item in items:
        pic = item.get("pic") or ""
        if pic:
            if author and author not in (item.get("author") or ""):
                continue
            return pic.replace(r"\/s\/", "/l/").replace("/s/", "/l/")
    return ""


async def _search_openlibrary(client: httpx.AsyncClient, title, author, isbn) -> str:
    if isbn:
        url = f"https://covers.openlibrary.org/b/isbn/{str(isbn).strip()}-M.jpg"
        try:
            resp = await client.get(url, timeout=12)
            if resp.status_code == 200 and len(resp.content) > 1024:
                return url
        except Exception:
            pass
    query = title if not author else f"title:{title} author:{author}"
    data = await _get_json(
        client, "https://openlibrary.org/search.json", params={"q": query, "limit": 5, "fields": "cover_i,title,author_name"}
    )
    for doc in data.get("docs", []):
        cover_id = doc.get("cover_i")
        if cover_id:
            return f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
    return ""


async def _search_google(client: httpx.AsyncClient, title: str, author: str) -> str:
    q = f'intitle:"{title}"' + (f' inauthor:"{author}"' if author else "")
    data = await _get_json(
        client, "https://www.googleapis.com/books/v1/volumes", params={"q": q, "maxResults": 3}
    )
    for item in data.get("items", []):
        links = (item.get("volumeInfo") or {}).get("imageLinks") or {}
        pic = links.get("thumbnail") or links.get("smallThumbnail")
        if pic:
            return pic.replace("http://", "https://")
    return ""


async def _download(client: httpx.AsyncClient, url: str, book_id: int) -> str:
    headers = {"User-Agent": _UA}
    if "douban" in url:
        headers["Referer"] = "https://book.douban.com/"
    resp = await client.get(url, headers=headers, timeout=15, follow_redirects=True)
    resp.raise_for_status()
    content = resp.content
    if len(content) < 1024:
        raise ValueError("封面内容过小")
    os.makedirs(settings.COVER_DIR, exist_ok=True)
    name = f"net_{book_id}_{safe_filename(hashlib.md5(url.encode()).hexdigest()[:8])}.jpg"
    path = os.path.join(settings.COVER_DIR, name)
    try:
        img = Image.open(io.BytesIO(content)).convert("RGB")
        img.thumbnail((640, 900))
        img.save(path, "JPEG", quality=88)
    except Exception:
        with open(path, "wb") as f:
            f.write(content)
    return f"files/cover/{name}"


def _err_kind(exc: Exception) -> str:
    """把异常归一成可聚合的原因标签（修复 DEF-034：失败原因不再只进 debug 日志）"""
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return f"http_{code // 100}xx"
    if isinstance(exc, httpx.HTTPError):
        return "network"
    if isinstance(exc, ValueError):
        return str(exc)[:40] or "invalid"
    return type(exc).__name__


async def fetch_real_cover(title: str, author: str = "", isbn: str = "", book_id: int = 0,
                           retry: int = 1, errors: list = None) -> dict:
    """按 COVER_SOURCES 顺序找真实封面，失败重试一次；全部失败返回 {}

    errors 传入列表时，会把每个失败原因（如 douban:timeout）追加进去，供调用方聚合展示。
    """
    searchers = {
        "douban": _search_douban,
        "openlibrary-isbn": lambda c, t, a, i: _search_openlibrary(c, t, a, i or ""),
        "openlibrary-search": lambda c, t, a, i: _search_openlibrary(c, t, a, ""),
        "google": _search_google,
    }
    attempts = max(1, retry + 1)
    for attempt in range(attempts):
        try:
            async with httpx.AsyncClient() as client:
                for source in settings.COVER_SOURCES:
                    fn = searchers.get(source)
                    if not fn:
                        continue
                    try:
                        url = await fn(client, title, author, isbn)
                    except Exception as exc:
                        logger.debug("cover search %s failed: %s", source, exc)
                        if errors is not None:
                            errors.append(f"{source}:{_err_kind(exc)}")
                        url = ""
                    if not url:
                        if errors is not None:
                            errors.append(f"{source}:not_found")
                        continue
                    local = await _download(client, url, book_id or 1)
                    return {"cover": local, "source": source, "remote": url}
        except Exception as exc:
            logger.debug("fetch cover attempt %s failed: %s", attempt, exc)
            if errors is not None:
                errors.append(f"attempt{attempt + 1}:{_err_kind(exc)}")
            await asyncio.sleep(0.4)
    return {}


def _load_cache() -> dict:
    try:
        with open(settings.COVER_CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cache(cache: dict):
    os.makedirs(os.path.dirname(settings.COVER_CACHE_PATH), exist_ok=True)
    with open(settings.COVER_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


async def fetch_covers_for(books: list, persist=None) -> dict:
    """批量抓取封面，并发 COVER_FETCH_CONCURRENCY、每本间隔 COVER_FETCH_INTERVAL"""
    from models import Book

    sem = asyncio.Semaphore(settings.COVER_FETCH_CONCURRENCY)
    cache = _load_cache()
    stats = {"success": 0, "failed": 0, "skip": 0}
    reasons: dict = {}
    failed_books: list = []

    def _tally(items):
        for item in items or []:
            reasons[item] = reasons.get(item, 0) + 1

    async def one(book):
        async with sem:
            hit = cache.get(str(book.id))
            if hit and hit.get("cover") and os.path.exists(
                os.path.join(settings.BASE_DIR, hit["cover"])
            ):
                book.cover, book.coverSource = hit["cover"], hit.get("source", "cache")
                if persist:
                    await Book.filter(id=book.id).update(cover=book.cover, coverSource=book.coverSource)
                stats["skip"] += 1
                return
            errors: list = []
            result = await fetch_real_cover(book.title, book.author or "", book.isbn or "", book.id,
                                            errors=errors)
            if result.get("cover"):
                book.cover, book.coverSource = result["cover"], result["source"]
                cache[str(book.id)] = {"cover": book.cover, "source": result["source"]}
                if persist:
                    await Book.filter(id=book.id).update(cover=book.cover, coverSource=book.coverSource)
                stats["success"] += 1
            else:
                stats["failed"] += 1
                _tally(errors)
                if len(failed_books) < 20:
                    tail = ",".join(sorted({e.split(":", 1)[-1] for e in errors})[:3]) or "no_result"
                    failed_books.append({"bookId": book.id, "title": truncate(book.title, 24), "reason": tail})
            await asyncio.sleep(settings.COVER_FETCH_INTERVAL)
            _save_cache(cache)

    total = len(books)
    started = datetime.now()
    COVER_JOB.update(
        {"running": True, "total": total, "done": 0, "success": 0, "failed": 0, "skip": 0,
         "current": "", "startedAt": started.strftime("%Y-%m-%d %H:%M:%S"),
         "finishedAt": None, "durationSec": 0, "errors": {}, "failedBooks": [], "logs": []}
    )
    step = settings.COVER_FETCH_CONCURRENCY
    try:
        for i in range(0, total, step):
            batch = books[i: i + step]
            before = {key: stats[key] for key in stats}
            await asyncio.gather(*[one(b) for b in batch])
            COVER_JOB["done"] = min(total, i + step)
            COVER_JOB["current"] = ", ".join(b.title for b in batch)[:60]
            COVER_JOB["success"], COVER_JOB["failed"], COVER_JOB["skip"] = \
                stats["success"], stats["failed"], stats["skip"]
            COVER_JOB["durationSec"] = int((datetime.now() - started).total_seconds())
            COVER_JOB["errors"] = dict(sorted(reasons.items(), key=lambda x: -x[1]))
            COVER_JOB["failedBooks"] = list(failed_books)
            # 修复 DEF-034：批内日志用增量而非累计值，避免“fail 永远在涨”的误读
            delta = {key: stats[key] - before[key] for key in stats}
            COVER_JOB["logs"].append(
                f"batch {i // step + 1}: ok+{delta['success']} fail+{delta['failed']} "
                f"skip+{delta['skip']} (累计 ok={stats['success']} fail={stats['failed']})"
            )
            COVER_JOB["logs"] = COVER_JOB["logs"][-30:]
    finally:
        _save_cache(cache)
        COVER_JOB.update(
            {"running": False,
             "done": total,
             "durationSec": int((datetime.now() - started).total_seconds()),
             "finishedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        )
    return {**stats, "total": total, "errors": COVER_JOB["errors"]}
