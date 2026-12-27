# -*- coding: utf-8 -*-
"""ProfileAgent：从书架统计推断偏好，画像自进化（profile_version 自增）。"""
import logging
from collections import Counter

from agent import llm, memory, prompts, tools
from agent.parser import as_list, extract_json
from agent.tracing import traced
from models import Book

logger = logging.getLogger("bookshop.profile")


def rule_profile(shelf: dict, memories: list) -> dict:
    """Counter 统计 top 分类/标签 + 均分"""
    items = shelf.get("items") or []
    cats = Counter(i["category"] for i in items if i.get("category"))
    rated = [i["rating"] for i in items if i.get("rating")]
    weights = dict(cats.most_common(6))
    return {
        "topCategories": [c for c, _ in cats.most_common(3)],
        "categoryWeights": weights,
        "topTags": [],
        "avgRating": round(sum(rated) / len(rated), 2) if rated else 0,
        "shelfSize": len(items),
        "readCount": sum(1 for i in items if i["status"] == "read"),
        "style": "",
        "memoryHits": [m["content"] for m in memories[:4]],
    }


async def _fill_tags(profile: dict, shelf: dict) -> dict:
    ids = [i["bookId"] for i in (shelf.get("items") or [])][:40]
    if not ids:
        return profile
    tags = Counter()
    for book in await Book.filter(id__in=ids):
        for tag in (book.tags or "").replace("，", ",").split(","):
            if tag.strip():
                tags[tag.strip()] += 1
    profile["topTags"] = [t for t, _ in tags.most_common(5)]
    return profile


@traced("profile")
async def node_profile(state: dict) -> dict:
    user_id = state.get("userId")
    tool_calls = []
    if not user_id:
        profile = {"topCategories": [], "topTags": [], "style": "游客（无书架数据，按热度与语义相关度推荐）",
                   "shelfSize": 0, "avgRating": 0, "categoryWeights": {}, "memoryHits": []}
        return {"profile": profile, "engine": "rule", "done": (state.get("done") or []) + ["profile"],
                "toolCalls": [{"tool": "query_user_shelf", "args": {"user_id": None}, "result": "游客跳过"}]}

    shelf = await tools.query_user_shelf(user_id)
    tool_calls.append({"tool": "query_user_shelf", "args": {"user_id": user_id},
                       "result": f"{shelf['total']} 条书架记录"})
    memories = await memory.recall(user_id, limit=8)
    tool_calls.append({"tool": "recall_memory", "args": {"user_id": user_id}, "result": f"{len(memories)} 条记忆"})

    profile = rule_profile(shelf, memories)
    profile = await _fill_tags(profile, shelf)
    engine = "rule"
    if llm.llm_enabled():
        template = await prompts.get_prompt("profile_analyze")
        stats_text = (
            f"书架 {profile['shelfSize']} 本（已读 {profile['readCount']}），分类分布 {profile['categoryWeights']}，"
            f"高频标签 {profile['topTags']}，平均分 {profile['avgRating']}"
        )
        memory_text = "、".join(profile["memoryHits"]) or "无"
        system = prompts.render(template, stats=stats_text, memory=memory_text, query=state.get("query", ""))
        raw = await llm.aask(system, "输出 JSON。", json_mode=True)
        data = extract_json(raw) if raw else None
        if isinstance(data, dict):
            profile["style"] = str(data.get("style") or profile["style"])
            profile["preferenceReason"] = str(data.get("reason", ""))[:120]
            for key in ("categories", "tags"):
                got = as_list(data.get(key))
                if got:
                    profile["top" + key.capitalize()] = [str(x) for x in got][:4]
            engine = "llm"
    if not profile.get("style"):
        profile["style"] = (
            f"偏好「{'、'.join(profile['topCategories']) or '多元阅读'}」，常读书签 {'、'.join(profile['topTags'][:3]) or '—'}，"
            f"平均打分 {profile['avgRating'] or '—'}"
        )
    version = await memory.bump_profile(user_id, profile)
    tool_calls.append({"tool": "bump_profile", "args": {"user_id": user_id}, "result": f"profile_version={version}"})
    profile["profileVersion"] = version
    return {"profile": profile, "engine": engine, "done": (state.get("done") or []) + ["profile"],
            "toolCalls": tool_calls}
