# -*- coding: utf-8 -*-
"""Embedding 双路：有 Key 用 OpenAI Embeddings，无 Key 降级字符 n-gram 稳定哈希向量。"""
import hashlib
import logging
import math
from datetime import datetime
from typing import List

import numpy as np

import settings

logger = logging.getLogger("bookshop.embedding")

DIM = settings.EMBED_DIM
_local_cache = {}
# 记录上一次实际生效的向量化路径（远端失败会自动降级，仅看配置会误判）
_last = {"mode": "", "at": None}

_VENDORS = (
    ("api.openai.com", "OpenAI"),
    ("deepseek.com", "DeepSeek"),
    ("dashscope.aliyuncs.com", "阿里云通义"),
    ("bigmodel.cn", "智谱"),
    ("open.bigmodel", "智谱"),
    ("moonshot.cn", "Moonshot"),
    ("ark.cn-beijing.volces.com", "火山方舟"),
    ("ollama", "Ollama"),
    ("localhost", "本地服务"),
    ("127.0.0.1", "本地服务"),
    ("0.0.0.0", "本地服务"),
)


def _vendor(base_url: str) -> str:
    host = (base_url or "").strip().lower()
    if not host:
        return "OpenAI 官方"
    for key, name in _VENDORS:
        if key in host:
            return name
    return host.split("//")[-1].split("/")[0] or "自定义"


def _tokens(text: str) -> List[str]:
    """unigram + bigram 字符切分（含词级 unigram，兼容英文）"""
    text = (text or "").strip().lower()
    if not text:
        return []
    grams = [ch for ch in text if not ch.isspace()]
    grams += [text[i: i + 2] for i in range(len(text) - 1) if not text[i].isspace() and not text[i + 1].isspace()]
    words = [w for w in text.replace("，", " ").replace("、", " ").split() if w]
    grams += words
    return grams


def hash_vector(text: str, dim: int = DIM) -> List[float]:
    """字符 n-gram 稳定哈希 + L2 归一化，纯本地、可复现"""
    vec = np.zeros(dim, dtype=np.float32)
    for gram in _tokens(text):
        digest = hashlib.md5(gram.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        weight = 1.0 + math.log1p(len(gram))
        vec[idx] += sign * weight
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


def hash_embed_texts(texts: List[str]) -> List[List[float]]:
    out = []
    for text in texts:
        hit = _local_cache.get(text)
        if hit is None:
            hit = hash_vector(text)
            if len(_local_cache) < 20000:
                _local_cache[text] = hit
        out.append(hit)
    return out


async def embed_texts(texts: List[str], use_remote: bool = True) -> List[List[float]]:
    """优先远端模型，任何异常都回落到本地 n-gram"""
    texts = [t if isinstance(t, str) else str(t or "") for t in texts]
    if not texts:
        return []
    from agent import llm

    config = await llm.load_config()
    if use_remote and llm.llm_enabled(config):
        try:
            import asyncio

            from langchain_openai import OpenAIEmbeddings

            embeddings = OpenAIEmbeddings(
                api_key=config.get("apiKey"),
                base_url=config.get("baseUrl") or None,
                model=config.get("embedModel"),
                check_embedding_ctx_length=False,
                timeout=int(config.get("timeout") or 60),
            )
            vecs = await asyncio.wait_for(embeddings.aembed_documents(texts), timeout=60)
            if vecs and vecs[0]:
                logger.info("remote embedding dim=%s", len(vecs[0]))
                _last.update({"mode": "remote", "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
                return [list(map(float, v)) for v in vecs]
        except Exception as exc:
            logger.info("remote embedding failed, fallback local: %s", exc)
    _last.update({"mode": "local", "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
    return hash_embed_texts(texts)


def engine_info() -> dict:
    """修复 DEF-040：与「对话/视觉模型」保持同一口径——模型名 + 供应商"""
    from agent import llm

    config = llm._CACHE["config"] or llm.DEFAULT_KEYS
    model = (config.get("embedModel") or "").strip()
    if not llm.llm_enabled(config) or not model:
        return {
            "name": "local-ngram-hash", "vendor": "内置实现", "model": f"{DIM} 维哈希向量",
            "mode": "local", "lastMode": _last["mode"], "lastAt": _last["at"],
            "display": f"local-ngram-hash · 内置（{DIM} 维）",
        }
    vendor = _vendor(config.get("baseUrl"))
    return {
        "name": model, "vendor": vendor, "model": model,
        "mode": "remote", "lastMode": _last["mode"], "lastAt": _last["at"],
        "display": f"{model} · {vendor}",
    }


def engine() -> str:
    return engine_info()["display"]
