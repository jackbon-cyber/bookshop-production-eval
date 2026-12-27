# -*- coding: utf-8 -*-
"""MultimodalAgent：识图 → 转文本 query → 交给检索（拍照搜书）。"""
import logging

from agent import llm, multimodal
from agent.tracing import traced

logger = logging.getLogger("bookshop.multimodal_node")


@traced("multimodal")
async def node_multimodal(state: dict) -> dict:
    image = state.get("image") or ""
    tool_calls = [{"tool": "recognize_book_image", "args": {"image": image}, "result": ""}]
    info = await multimodal.analyze(image) if image else {"engine": "none", "keywords": [], "desc": "未上传图片"}
    tool_calls[0]["result"] = {k: info.get(k) for k in ("title", "author", "confidence", "engine")} or info
    info["query"] = multimodal.build_query(info, state.get("query", ""))
    engine = "llm" if info.get("engine") == "vision" else "rule"
    if not llm.llm_enabled() and info.get("engine") != "vision":
        info["desc"] = (info.get("desc") or "") + "（系统未配置视觉模型，当前为本地图像特征分析）"
    return {
        "imageInfo": info,
        "engine": engine,
        "done": (state.get("done") or []) + ["multimodal"],
        "toolCalls": tool_calls,
    }
