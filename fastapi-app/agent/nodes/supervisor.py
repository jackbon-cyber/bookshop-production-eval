# -*- coding: utf-8 -*-
"""Supervisor：解析意图，决定下一个节点或收尾。"""
import logging
from typing import List

from agent import llm, prompts
from agent.tracing import traced

logger = logging.getLogger("bookshop.supervisor")

WORKERS = ["profile", "retriever", "planner", "multimodal"]

ROUTE_PLAN = {
    "image_search": ["multimodal", "retriever"],
    "plan": ["profile", "retriever", "planner"],
    "recommend": ["profile", "retriever"],
    "profile": ["profile"],
    "search": ["retriever"],
    "chat": [],
}

INTENT_LABEL = {
    "image_search": "拍照搜书",
    "plan": "阅读规划",
    "recommend": "图书推荐",
    "profile": "阅读画像",
    "search": "图书检索",
    "chat": "自由对话",
}

PLAN_WORDS = ["计划", "规划", "安排", "打卡", "读完", "每天", "逐日", "两周", "三天", "多少天", "排期"]
IMAGE_WORDS = ["照片", "图片", "这本书", "封面", "识图", "拍照", "扫书"]
RECOMMEND_WORDS = ["推荐", "书", "想看", "类似", "有什么", "好看", "入门", "进阶", "帮选", "书单"]
PROFILE_WORDS = ["画像", "偏好", "我喜欢", "我的风格", "读过哪些"]


def rule_decide(query: str, image: str = None) -> str:
    text = (query or "").strip()
    if image:
        return "image_search"
    if any(w in text for w in IMAGE_WORDS) and any(w in text for w in ["这张", "这本", "图", "照片"]):
        return "image_search"
    if any(w in text for w in PLAN_WORDS):
        return "plan"
    if any(w in text for w in PROFILE_WORDS):
        return "profile"
    if any(w in text for w in RECOMMEND_WORDS):
        return "recommend"
    return "chat"


async def llm_decide(state: dict) -> dict:
    """有 Key 时用 LLM 判定意图（结构化输出），失败返回 {}"""
    from pydantic import BaseModel, Field

    class RouteSchema(BaseModel):
        intent: str = Field(description="recommend|plan|image_search|profile|search|chat")
        reason: str = Field(default="", description="一句话理由")

    template = await prompts.get_prompt("intent_route")
    done = "、".join(state.get("done") or []) or "无"
    history = "；".join(f"{m['role']}:{(m['content'] or '')[:40]}" for m in (state.get("history") or [])[-4:])
    system = prompts.render(template, query=state.get("query", ""), history=history or "无", done=done)
    result = await llm.aask_struct(system, "只输出 JSON。", RouteSchema)
    if isinstance(result, dict):
        intent = str(result.get("intent") or "").strip()
        if intent in ROUTE_PLAN:
            return {"intent": intent, "reason": result.get("reason", ""), "engine": "llm"}
    return {}


def next_node(intent: str, done: List[str]) -> str:
    """按意图的固定工序挑下一个未执行的 worker，全部完成则收尾"""
    for worker in ROUTE_PLAN.get(intent, []):
        if worker not in done:
            return worker
    return "reviewer"


@traced("supervisor")
async def node_supervisor(state: dict) -> dict:
    query, image = state.get("query", ""), state.get("image")
    done = list(state.get("done") or [])
    engine = "rule"
    intent = state.get("intent")
    reason = ""
    if not intent:
        intent = rule_decide(query, image)
        if llm.llm_enabled():
            decided = await llm_decide(state)
            if decided.get("intent"):
                intent, engine = decided["intent"], "llm"
                reason = decided.get("reason", "")
        else:
            engine = "rule"
    workers_done = [d for d in done if d in WORKERS]
    if intent in ROUTE_PLAN:
        pending = [w for w in ROUTE_PLAN[intent] if w not in workers_done]
    else:
        pending = []
    rounds = int(state.get("round") or 0) + 1
    if rounds >= 6 or not pending:
        target = "reviewer"
    else:
        target = pending[0]
    note = f"意图={intent}({INTENT_LABEL.get(intent, '')}) → {target}"
    if reason:
        note += f" | {reason}"
    return {
        "intent": intent,
        "next": target,
        "round": rounds,
        "engine": engine,
        "done": done + ["supervisor"] if "supervisor" not in done else done,
        "toolCalls": [{"tool": "route", "args": {"query": query, "image": bool(image), "engine": engine},
                       "result": note}],
    }
