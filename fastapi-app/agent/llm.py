# -*- coding: utf-8 -*-
"""大模型入口 + 配置热加载。

配置优先级：llm_config 表（管理端可视化配置） > 环境变量默认值。
未配置 apiKey 时 llm_enabled() 返回 False，全链路自动降级为本地规则引擎。
"""
import asyncio
import logging
import time
from typing import Optional

import settings
from common.exception import BizError
from common.utils import json_dumps

logger = logging.getLogger("bookshop.llm")

_CACHE = {"ts": 0.0, "config": None}
_CACHE_TTL = 3.0

DEFAULT_KEYS = {
    "apiKey": settings.LLM_API_KEY,
    "baseUrl": settings.LLM_BASE_URL,
    "chatModel": settings.LLM_CHAT_MODEL,
    "visionModel": settings.LLM_VISION_MODEL,
    "embedModel": settings.LLM_EMBED_MODEL,
    "temperature": str(settings.LLM_TEMPERATURE),
    "timeout": str(settings.LLM_TIMEOUT),
}
REMARKS = {
    "apiKey": "大模型 API Key，留空则全局降级为本地规则引擎",
    "baseUrl": "OpenAI 协议地址，兼容 OpenAI/DeepSeek/通义/智谱/Moonshot/Ollama",
    "chatModel": "对话模型名",
    "visionModel": "视觉模型名（拍照搜书），留空则用 Pillow 本地分析降级",
    "embedModel": "向量模型名",
    "temperature": "采样温度 0~2",
    "timeout": "请求超时（秒）",
}


def _mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "*" * (len(value) - 8) + value[-4:]


async def load_config(force: bool = False) -> dict:
    """读取配置（带 3 秒 TTL 缓存，保存后 force=True 立即热生效）"""
    now = time.time()
    if not force and _CACHE["config"] is not None and now - _CACHE["ts"] < _CACHE_TTL:
        return _CACHE["config"]
    config = dict(DEFAULT_KEYS)
    try:
        from models import LlmConfig

        rows = await LlmConfig.all()
        for row in rows:
            if row.key in config and row.value not in (None, ""):
                config[row.key] = row.value
    except Exception as exc:  # 表还不存在等
        logger.debug("load llm_config failed: %s", exc)
    try:
        config["temperature"] = str(float(config.get("temperature") or settings.LLM_TEMPERATURE))
    except (TypeError, ValueError):
        config["temperature"] = str(settings.LLM_TEMPERATURE)
    try:
        config["timeout"] = str(int(float(config.get("timeout") or settings.LLM_TIMEOUT)))
    except (TypeError, ValueError):
        config["timeout"] = str(settings.LLM_TIMEOUT)
    _CACHE.update({"ts": now, "config": config})
    return config


def reload_config():
    _CACHE.update({"ts": 0.0, "config": None})


def llm_enabled(config: Optional[dict] = None) -> bool:
    config = config or _CACHE["config"] or DEFAULT_KEYS
    return bool((config.get("apiKey") or "").strip())


def get_chat_model(streaming: bool = False, vision: bool = False):
    """返回 ChatOpenAI 实例；未配置 Key 或依赖缺失时返回 None"""
    config = _CACHE["config"] or DEFAULT_KEYS
    if not llm_enabled(config):
        return None
    model = config.get("visionModel") if vision else config.get("chatModel")
    if vision and not (model or "").strip():
        return None
    try:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            api_key=config.get("apiKey"),
            base_url=config.get("baseUrl") or None,
            model=model,
            temperature=float(config.get("temperature") or 0.7),
            timeout=int(config.get("timeout") or 60),
            max_retries=1,
            streaming=streaming,
        )
    except Exception as exc:
        logger.warning("create chat model failed: %s", exc)
        return None


async def aask(system: str, user: str, json_mode: bool = False, vision: bool = False) -> Optional[str]:
    """一次性问答，失败返回 None（调用方自行降级）"""
    model = get_chat_model(vision=vision)
    if model is None:
        return None
    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        messages = [SystemMessage(content=system), HumanMessage(content=user)]
        if json_mode:
            try:
                model = model.bind(response_format={"type": "json_object"})
            except Exception:
                messages[0].content += "\n只输出合法 JSON，不要任何解释。"
        result = await asyncio.wait_for(model.ainvoke(messages), timeout=float(
            (_CACHE["config"] or DEFAULT_KEYS).get("timeout") or 60) + 5)
        content = getattr(result, "content", "") or ""
        if isinstance(content, list):  # 部分模型返回分块内容
            content = "".join(
                c.get("text", "") if isinstance(c, dict) else str(c) for c in content
            )
        return content.strip() or None
    except Exception as exc:
        logger.info("llm aask failed: %s", exc)
        return None


async def aask_struct(system: str, user: str, schema: dict) -> Optional[dict]:
    """结构化输出：优先 with_structured_output，失败退回 JSON 手工解析"""
    model = get_chat_model()
    if model is None:
        return None
    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        structured = model.with_structured_output(schema)
        result = await asyncio.wait_for(
            structured.ainvoke([SystemMessage(content=system), HumanMessage(content=user)]),
            timeout=float((_CACHE["config"] or DEFAULT_KEYS).get("timeout") or 60) + 5,
        )
        if isinstance(result, dict):
            return result
        return result.model_dump() if hasattr(result, "model_dump") else json_dumps(result)
    except Exception as exc:
        logger.info("structured output failed, fallback json parse: %s", exc)
    text = await aask(system, user, json_mode=True)
    if not text:
        return None
    from agent.parser import extract_json

    return extract_json(text)


async def save_config(payload: dict) -> dict:
    """写 llm_config 表并热加载"""
    from datetime import datetime

    from models import LlmConfig

    changed = []
    skipped = []
    for key, value in (payload or {}).items():
        if key not in DEFAULT_KEYS:
            continue
        text = "" if value is None else str(value).strip()
        if key == "apiKey" and "*" in text:
            # 只对 apiKey 做掩码保护，且不因一个字符 * 就拦下其它字段的合法输入
            skipped.append(key)
            continue
        if key == "temperature":
            try:
                text = str(min(max(float(text or 0.7), 0.0), 2.0))
            except (TypeError, ValueError):
                raise BizError("temperature 需为 0~2 的数字")
        elif key == "timeout":
            try:
                text = str(min(max(int(float(text or 60)), 1), 600))
            except (TypeError, ValueError):
                raise BizError("timeout 需为 1~600 的整数秒")
        elif key == "baseUrl" and text and not text.lower().startswith(("http://", "https://")):
            raise BizError("baseUrl 需以 http:// 或 https:// 开头（留空则用 OpenAI 官方地址）")
        row = await LlmConfig.filter(key=key).first()
        if row:
            row.value = text
            row.updateTime = datetime.now()
            await row.save()
        else:
            await LlmConfig.create(
                key=key, value=text, remark=REMARKS.get(key), secret=1 if key == "apiKey" else 0,
                editable=1, createTime=datetime.now(), updateTime=datetime.now(),
            )
        changed.append(key)
    config = await load_config(force=True)
    return {"changed": changed, "skipped": skipped, "llmEnabled": llm_enabled(config)}


async def public_config() -> dict:
    config = await load_config()
    return {
        "apiKey": _mask(config.get("apiKey")) if config.get("apiKey") else "",
        "hasKey": bool(config.get("apiKey")),
        "baseUrl": config.get("baseUrl"),
        "chatModel": config.get("chatModel"),
        "visionModel": config.get("visionModel"),
        "embedModel": config.get("embedModel"),
        "temperature": config.get("temperature"),
        "timeout": config.get("timeout"),
        "llmEnabled": llm_enabled(config),
        "remarks": REMARKS,
        "envDefault": {k: (v if k != "apiKey" else _mask(v)) for k, v in DEFAULT_KEYS.items()},
    }


async def test_connection(payload: dict = None) -> dict:
    """测试模型连通性：chat + embedding"""
    t0 = time.time()
    config = dict(_CACHE["config"] or DEFAULT_KEYS)
    if payload:
        for key, value in payload.items():
            if key in config and value not in (None, "") and "*" not in str(value):
                config[key] = str(value)
    if not (config.get("apiKey") or "").strip():
        return {
            "ok": True,
            "llmEnabled": False,
            "engine": "rule",
            "costMs": int((time.time() - t0) * 1000),
            "msg": "未配置 API Key，系统运行在本地规则引擎 + 本地向量检索模式（可正常使用）",
            "chat": "skip",
            "embedding": "local-ngram",
        }
    result = {"llmEnabled": True, "baseUrl": config.get("baseUrl"), "chatModel": config.get("chatModel")}
    ok = True
    try:
        from langchain_core.messages import HumanMessage
        from langchain_openai import ChatOpenAI

        model = ChatOpenAI(
            api_key=config.get("apiKey"), base_url=config.get("baseUrl") or None,
            model=config.get("chatModel"), timeout=min(20, int(float(config.get("timeout") or 20))),
            max_retries=0,
        )
        msg = await asyncio.wait_for(model.ainvoke([HumanMessage(content="回复两个字：正常")]), timeout=25)
        result["chat"] = (getattr(msg, "content", "") or "")[:60]
    except Exception as exc:
        ok = False
        result["chat"] = f"fail: {exc}"
    try:
        from langchain_openai import OpenAIEmbeddings

        embeddings = OpenAIEmbeddings(
            api_key=config.get("apiKey"), base_url=config.get("baseUrl") or None,
            model=config.get("embedModel"), check_embedding_ctx_length=False, timeout=25,
        )
        vec = await asyncio.wait_for(embeddings.aembed_query("连通性测试"), timeout=25)
        result["embedding"] = f"ok dim={len(vec)}"
    except Exception as exc:
        result["embedding"] = f"fail(将降级为本地 n-gram 向量): {exc}"
    result["ok"] = ok
    result["costMs"] = int((time.time() - t0) * 1000)
    result["msg"] = "连接成功" if ok else "对话模型不可用，请检查 Key / BaseUrl / 模型名"
    return result
