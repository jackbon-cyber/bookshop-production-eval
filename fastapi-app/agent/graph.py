# -*- coding: utf-8 -*-
"""LangGraph 状态图：Supervisor 分发 + Worker 回环。

        START → supervisor ──(next)──> profile / retriever / planner / multimodal
                     ↑                        │
                     └────────────────────────┘
                supervisor ──> reviewer → END
"""
import logging
import time
import uuid
from typing import List, Optional, TypedDict

import settings
from agent import llm, memory
from agent.nodes.multimodal import node_multimodal
from agent.nodes.planner import node_planner
from agent.nodes.profile import node_profile
from agent.nodes.retriever import node_retriever
from agent.nodes.reviewer import node_reviewer
from agent.nodes.supervisor import WORKERS, node_supervisor

logger = logging.getLogger("bookshop.graph")


class AgentState(TypedDict, total=False):
    runId: str
    query: str
    userId: Optional[int]
    sessionId: str
    image: Optional[str]
    history: List[dict]
    intent: str
    next: str
    round: int
    done: List[str]
    profile: dict
    candidates: List[dict]
    recommendations: List[dict]
    plan: dict
    imageInfo: dict
    answer: str
    trace: List[dict]
    errors: List[str]


_graph = None


def _route(state: dict) -> str:
    return state.get("next") or "reviewer"


def build_graph():
    """编译状态图（惰性 + 单例），短期记忆挂在 InMemorySaver 上"""
    global _graph
    if _graph is not None:
        return _graph
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(AgentState)
    graph.add_node("supervisor", node_supervisor)
    graph.add_node("profile", node_profile)
    graph.add_node("retriever", node_retriever)
    graph.add_node("planner", node_planner)
    graph.add_node("multimodal", node_multimodal)
    graph.add_node("reviewer", node_reviewer)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        _route,
        {name: name for name in WORKERS + ["reviewer"]},
    )
    for worker in WORKERS:
        graph.add_edge(worker, "supervisor")
    graph.add_edge("reviewer", END)

    _graph = graph.compile(checkpointer=memory.get_checkpointer())
    logger.info("agent graph compiled with checkpointer=%s", type(memory.get_checkpointer()).__name__)
    return _graph


def _init_state(query: str, user_id, session_id: str, image: str = None, history: list = None) -> dict:
    return {
        "runId": uuid.uuid4().hex[:16],
        "query": query or "",
        "userId": user_id,
        "sessionId": session_id or "default",
        "image": image,
        "history": history or [],
        "intent": "",
        "next": "",
        "round": 0,
        "done": [],
        "profile": {},
        "candidates": [],
        "recommendations": [],
        "plan": {},
        "imageInfo": {},
        "answer": "",
        "trace": [],
        "errors": [],
    }


async def _manual_run(state: dict) -> dict:
    """LangGraph 不可用时的等价串行回环（保证接口照常返回）"""
    from agent.nodes.supervisor import node_supervisor as supervisor

    for _ in range(settings.AGENT_MAX_ROUNDS + 2):
        update = await supervisor(state)
        state.update(update)
        target = state.get("next")
        if target == "reviewer":
            break
        handler = {"profile": node_profile, "retriever": node_retriever,
                   "planner": node_planner, "multimodal": node_multimodal}.get(target)
        if not handler:
            break
        state.update(await handler(state))
    state.update(await node_reviewer(state))
    return state


async def run_agent(query: str, user_id=None, session_id: str = "default", image: str = None) -> dict:
    """一次完整的多 Agent 协作"""
    started = time.time()
    history = await memory.load_history(user_id, session_id, settings.AGENT_HISTORY_ROUNDS)
    state = _init_state(query, user_id, session_id, image, history)
    config = {
        "configurable": {"thread_id": memory.thread_id(user_id, session_id)},
        "recursion_limit": settings.AGENT_MAX_ROUNDS * 3 + 6,
    }
    try:
        graph = build_graph()
        result = await graph.ainvoke(state, config=config)
    except Exception as exc:
        logger.exception("graph invoke failed, fallback manual loop: %s", exc)
        result = await _manual_run(state)
        result.setdefault("errors", []).append(f"graph: {exc}")

    out = {
        "answer": result.get("answer") or "（本次没有产出回答，请稍后重试）",
        "recommendations": result.get("recommendations") or [],
        "plan": result.get("plan") or {},
        "profile": result.get("profile") or {},
        "imageInfo": result.get("imageInfo") or {},
        "intent": result.get("intent") or "chat",
        "trace": result.get("trace") or [],
        "errors": result.get("errors") or [],
        "runId": result.get("runId"),
        "sessionId": session_id,
        "threadId": config["configurable"]["thread_id"],
        "engine": "llm" if llm.llm_enabled() else "rule",
        "costMs": int((time.time() - started) * 1000),
    }
    return out
