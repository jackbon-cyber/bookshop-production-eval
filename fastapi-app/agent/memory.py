# -*- coding: utf-8 -*-
"""记忆体系。

短期：LangGraph InMemorySaver（thread_id 维度）+ chat_message 落盘
长期：memory_record 跨会话记忆（带 weight），LLM 把多轮对话压成 INSIGHT
"""
import logging
from collections import Counter
from datetime import datetime

from common.utils import json_dumps, json_loads, truncate
from models import ChatMessage, MemoryRecord, User

logger = logging.getLogger("bookshop.memory")

_checkpointer = None


def get_checkpointer():
    """短期记忆：进程内 thread checkpoint"""
    global _checkpointer
    if _checkpointer is None:
        try:
            from langgraph.checkpoint.memory import InMemorySaver

            _checkpointer = InMemorySaver()
        except Exception:
            try:
                from langgraph.checkpoint.memory import MemorySaver

                _checkpointer = MemorySaver()
            except Exception as exc:
                logger.warning("checkpointer unavailable: %s", exc)
                _checkpointer = None
    return _checkpointer


def thread_id(user_id, session_id: str) -> str:
    return f"user:{user_id or 'guest'}:{session_id}"


# ------------------------------------------------------------------ 短期记忆
async def load_history(user_id, session_id: str, limit: int = 6) -> list:
    rows = await ChatMessage.filter(userId=user_id or 0, sessionId=session_id).order_by("-createTime").limit(limit)
    rows = list(reversed(rows))
    return [{"role": row.role, "content": row.content or "", "createTime": row.createTime} for row in rows]


async def history_text(user_id, session_id: str, limit: int = 6) -> str:
    history = await load_history(user_id, session_id, limit)
    if not history:
        return "（无历史对话）"
    return "；".join(f"{m['role']}: {truncate(m['content'], 60)}" for m in history)


async def save_turn(user_id, session_id: str, question: str, answer: str,
                    intent: str = None, refs: dict = None, has_image: int = 0) -> dict:
    now = datetime.now()
    await ChatMessage.create(
        userId=user_id or 0, sessionId=session_id, role="user", content=question,
        intent=intent, hasImage=has_image, createTime=now,
    )
    await ChatMessage.create(
        userId=user_id or 0, sessionId=session_id, role="assistant", content=answer,
        intent=intent, refs=json_dumps(refs or {}), hasImage=has_image,
        tokens=estimate_tokens(question, answer), createTime=datetime.now(),
    )
    return {"sessionId": session_id}


def estimate_tokens(*texts) -> int:
    """修复 DEF-038：不再把字符数当 token 数，中英文分别估算（无分词依赖）"""
    cjk = ascii_count = 0
    for text in texts:
        for ch in str(text or ""):
            if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f":
                cjk += 1
            else:
                ascii_count += 1
    return cjk + max(0, ascii_count) // 4


async def list_sessions(user_id, limit: int = 20, prefix: str = None) -> list:
    query = ChatMessage.filter(userId=user_id or 0)
    if prefix:
        # 修复 DEF-003：游客/管理员会话按前缀隔离，列表不会看到别人的桶
        query = query.filter(sessionId__startswith=prefix)
    rows = await query.order_by("-createTime").limit(400)
    grouped = {}
    for row in rows:
        item = grouped.setdefault(
            row.sessionId,
            {"sessionId": row.sessionId, "lastTime": row.createTime, "count": 0, "title": ""},
        )
        item["count"] += 1
        if row.role == "user" and not item["title"]:
            item["title"] = truncate(row.content, 24)
    out = sorted(grouped.values(), key=lambda x: x["lastTime"] or datetime.min, reverse=True)[:limit]
    for item in out:
        item["lastTime"] = item["lastTime"].strftime("%Y-%m-%d %H:%M:%S") if item["lastTime"] else None
    return out


async def clear_session(user_id, session_id: str = None, prefix: str = None) -> int:
    """按会话清理；未传 session_id 时用 prefix 限定范围，避免误删同一 userId 下其他访客"""
    query = ChatMessage.filter(userId=user_id or 0)
    if session_id:
        query = query.filter(sessionId=session_id)
    elif prefix:
        query = query.filter(sessionId__startswith=prefix)
    return await query.delete()


# ------------------------------------------------------------------ 长期记忆
async def recall(user_id, limit: int = 8, type_: str = None) -> list:
    if not user_id:
        return []
    query = MemoryRecord.filter(userId=user_id)
    if type_:
        query = query.filter(type=type_)
    rows = await query.order_by("-weight", "-createTime").limit(limit)
    return [
        {
            "id": row.id, "type": row.type, "content": row.content, "tags": row.tags,
            "weight": row.weight, "source": row.source, "sessionId": row.sessionId,
            "createTime": row.createTime.strftime("%Y-%m-%d %H:%M:%S") if row.createTime else None,
        }
        for row in rows
    ]


async def remember(user_id, content: str, type_: str = "INSIGHT", tags: str = "",
                   weight: int = 3, source: str = "agent", session_id: str = None) -> dict:
    """写入记忆：同类内容做合并加权，避免爆炸"""
    if not user_id or not content:
        return {}
    content = truncate(content.strip(), 180)
    exists = await MemoryRecord.filter(userId=user_id, content=content).first()
    if exists:
        exists.weight = min(9, (exists.weight or 3) + 1)
        exists.updateTime = datetime.now()
        await exists.save()
        return {"id": exists.id, "merged": True}
    # 修复 DEF-031：先做近重复检测（字符二元组 Jaccard），命中则加权而不新增
    twin = await _find_similar(user_id, content, type_)
    if twin:
        twin.weight = min(9, (twin.weight or 3) + 1)
        twin.content = content if len(content) > len(twin.content or "") else twin.content
        twin.updateTime = datetime.now()
        await twin.save()
        return {"id": twin.id, "merged": True}
    row = await MemoryRecord.create(
        userId=user_id, type=type_, content=content, tags=tags, weight=weight,
        source=source, sessionId=session_id, createTime=datetime.now(), updateTime=datetime.now(),
    )
    total = await MemoryRecord.filter(userId=user_id).count()
    if total > 60:  # 淘汰低权重
        stale = await MemoryRecord.filter(userId=user_id).order_by("weight", "-createTime").limit(total - 60)
        if stale:
            await MemoryRecord.filter(id__in=[r.id for r in stale]).delete()
    return {"id": row.id, "merged": False}


SIMILAR_THRESHOLD = 0.55


async def _find_similar(user_id, content: str, type_: str):
    """无向量依赖的近重复判定：取同类型最近 40 条比字集重合度"""
    rows = await MemoryRecord.filter(userId=user_id, type=type_).order_by("-createTime").limit(40)
    mine = _bigrams(content)
    if not mine:
        return None
    best, score = None, 0.0
    for row in rows:
        other = _bigrams(row.content or "")
        if not other:
            continue
        ratio = len(mine & other) / max(1, len(mine | other))
        if ratio > score:
            best, score = row, ratio
    return best if score >= SIMILAR_THRESHOLD else None


def _bigrams(text: str) -> set:
    clean = "".join(ch for ch in str(text or "") if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")
    return {clean[i: i + 2] for i in range(len(clean) - 1)} or {clean}


async def forget(user_id, memory_id: int) -> int:
    return await MemoryRecord.filter(id=memory_id, userId=user_id).delete()


async def compress_insight(user_id, question: str, answer: str, session_id: str) -> int:
    """把一次问答压成一条 INSIGHT 记忆；无 Key 时用规则抽取"""
    from agent import llm, prompts

    created = 0
    hint = f"用户：{truncate(question, 120)}\n助手：{truncate(answer, 200)}"
    if llm.llm_enabled():
        template = await prompts.get_prompt("answer_summary")
        text = await llm.aask(
            "从下面这段图书推荐对话中，抽取 1-2 条值得长期记住的读者偏好（每行一条，每条不超过 30 字，"
            "只写偏好本身，没有明显偏好就输出 无）。参考上下文：" + truncate(template, 120),
            hint,
        )
        if text:
            for line in text.splitlines():
                line = line.strip(" -·*0123456789、.")
                if line and line != "无" and len(line) >= 4:
                    await remember(user_id, line, "INSIGHT", "", 4, "llm", session_id)
                    created += 1
            if created:
                return created
    # 规则降级：从问题里抽偏好关键词
    keywords = ["喜欢", "偏好", "不爱", "不想", "想看", "入门", "进阶", "科幻", "历史", "经济",
                "心理", "小说", "技术", "编程", "亲子", "管理"]
    hits = [k for k in keywords if k in (question or "")]
    if hits:
        await remember(user_id, f"关注{'、'.join(hits[:3])}", "PREFERENCE", "、".join(hits[:3]), 3, "rule", session_id)
        created += 1
    return created


async def user_stats(user_id) -> dict:
    """个人数据统计（书架分布 + 对话量 + 记忆量）"""
    from models import Book, ReadingPlan, Shelf

    if not user_id:
        return {"shelf": {}, "shelfTotal": 0, "chats": 0, "memories": 0, "plans": 0, "topCategories": []}
    shelves = await Shelf.filter(userId=user_id).all()
    status_counter = Counter(s.status or "want" for s in shelves)
    ratings = [s.rating for s in shelves if s.rating]
    book_ids = [s.bookId for s in shelves]
    books = await Book.filter(id__in=book_ids) if book_ids else []
    cat_counter = Counter(b.category for b in books if b.category)
    tag_counter = Counter()
    for book in books:
        for tag in (book.tags or "").replace("，", ",").split(","):
            if tag.strip():
                tag_counter[tag.strip()] += 1
    return {
        "shelf": dict(status_counter),
        "shelfTotal": len(shelves),
        "avgRating": round(sum(ratings) / len(ratings), 2) if ratings else 0,
        "topCategories": cat_counter.most_common(6),
        "topTags": tag_counter.most_common(8),
        "chats": await ChatMessage.filter(userId=user_id, role="user").count(),
        "memories": await MemoryRecord.filter(userId=user_id).count(),
        "plans": await ReadingPlan.filter(userId=user_id).count(),
        "bookCount": len(books),
    }


async def bump_profile(user_id, profile: dict) -> int:
    """画像自进化：profile_version 自增 + 快照文本"""
    if not user_id:
        return 0
    user = await User.filter(id=user_id).first()
    if not user:
        return 0
    user.profileVersion = (user.profileVersion or 0) + 1
    user.profileText = json_dumps(profile)
    user.updateTime = datetime.now()
    await user.save()
    return user.profileVersion


async def load_profile(user_id) -> dict:
    user = await User.filter(id=user_id).first() if user_id else None
    if not user:
        return {}
    return json_loads(user.profileText, {}) or {}
