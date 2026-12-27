# -*- coding: utf-8 -*-
"""可观测：每个节点执行写一条 agent_run_log。"""
import logging
import time
from datetime import datetime
from functools import wraps

from common.utils import json_dumps, truncate
from models import AgentRunLog

logger = logging.getLogger("bookshop.trace")

MAX_ROUNDS = 6


def _clip(payload):
    """避免日志过大"""
    if isinstance(payload, dict):
        out = {}
        for key, value in payload.items():
            if isinstance(value, list) and len(value) > 12:
                out[key] = value[:12] + [f"...共{len(value)}项"]
            elif isinstance(value, str) and len(value) > 600:
                out[key] = truncate(value, 600)
            elif isinstance(value, dict):
                out[key] = _clip(value)
            else:
                out[key] = value
        return out
    if isinstance(payload, list):
        return _clip({"items": payload[:12], "count": len(payload)})
    return payload


async def write_log(state: dict, node: str, inputs=None, outputs=None, tool_calls=None,
                    cost_ms: int = 0, engine: str = "rule", status: str = "ok", error: str = ""):
    try:
        await AgentRunLog.create(
            runId=state.get("runId"), userId=state.get("userId") or 0,
            sessionId=state.get("sessionId") or "default", node=node,
            intent=state.get("intent") or "", engine=engine,
            inputs=json_dumps(_clip(inputs or {}))[:6000],
            outputs=json_dumps(_clip(outputs or {}))[:6000],
            toolCalls=json_dumps(_clip(tool_calls or []))[:4000],
            costMs=int(cost_ms), status=status, error=truncate(error or "", 400),
            createTime=datetime.now(),
        )
    except Exception as exc:
        logger.warning("write agent_run_log failed: %s", exc)


def traced(node: str):
    """节点装饰器：计时 + 落日志 + 累积 trace"""

    def decorator(func):
        @wraps(func)
        async def wrapper(state: dict) -> dict:
            start = time.time()
            payload = {k: state.get(k) for k in ("query", "intent", "image", "userId")}
            error = ""
            status = "ok"
            try:
                update = await func(state)
            except Exception as exc:
                logger.exception("node %s crashed: %s", node, exc)
                status, error = "error", str(exc)
                update = {"errors": (state.get("errors") or []) + [f"{node}: {exc}"],
                          "done": list(set((state.get("done") or []) + [node]))}
            cost = int((time.time() - start) * 1000)
            engine = update.get("engine") or "rule"
            tool_calls = update.get("toolCalls") or []
            await write_log(state, node, payload, {k: v for k, v in update.items()
                                                   if k not in ("trace", "engine", "toolCalls", "errors")},
                            tool_calls, cost, engine, status, error)
            trace = list(state.get("trace") or [])
            trace.append({
                "node": node, "costMs": cost, "engine": engine, "status": status,
                "summary": truncate(_summary(update), 160),
                "time": datetime.now().strftime("%H:%M:%S"),
            })
            update["trace"] = trace
            return update

        return wrapper

    return decorator


def _summary(update: dict) -> str:
    def count(value):
        return len(value) if isinstance(value, (list, dict, str)) else 0

    if update.get("answer"):
        return f"answer: {truncate(update['answer'], 100)}"
    if update.get("next"):
        return f"next: {update['next']} / intent: {update.get('intent', '')}"
    if update.get("recommendations") is not None:
        return f"books: {count(update.get('recommendations'))}"
    if update.get("plan"):
        return (f"plan #{(update['plan'] or {}).get('planId')} "
                f"days: {(update['plan'] or {}).get('days')} tasks: {count((update['plan'] or {}).get('tasks'))}")
    if update.get("profile"):
        return f"profile: {truncate(json_dumps((update.get('profile') or {}).get('topCategories')), 80)}"
    if update.get("imageInfo"):
        return f"image: {json_dumps((update.get('imageInfo') or {}).get('title'))}"
    return json_dumps({k: v for k, v in update.items() if k not in ("done", "trace")})[:120]
