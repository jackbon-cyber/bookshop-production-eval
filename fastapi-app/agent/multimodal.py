# -*- coding: utf-8 -*-
"""多模态识图：视觉大模型优先，未配置 Key 时降级 Pillow 本地分析。"""
import base64
import logging
import os

from agent import llm, prompts
from agent.parser import extract_json

logger = logging.getLogger("bookshop.multimodal")

_COLOR_RANGES = [
    (0, 45, "红"), (45, 70, "橙黄"), (70, 160, "绿"), (160, 200, "青"),
    (200, 260, "蓝"), (260, 300, "紫"), (300, 345, "品红"), (345, 361, "红"),
]


def _local_analyze(path: str) -> dict:
    """PIL 分析尺寸与主色调，生成弱标签（离线降级）"""
    try:
        from PIL import Image

        with Image.open(path) as img:
            img = img.convert("RGB")
            width, height = img.size
            raw = img.resize((40, 40)).tobytes()
    except Exception as exc:
        logger.info("pil analyze failed: %s", exc)
        return {"engine": "rule", "keywords": [], "desc": f"图片解析失败：{exc}", "confidence": 0.1}

    count = max(1, len(raw) // 3)
    avg = tuple(sum(raw[i::3]) / count for i in range(3))
    brightness = sum(avg) / 3
    saturation = (max(avg) - min(avg)) / 255
    import colorsys

    hue = int(colorsys.rgb_to_hsv(*[c / 255 for c in avg])[0] * 360)
    color = "中性" if saturation < 0.12 else next(
        (name for lo, hi, name in _COLOR_RANGES if lo <= hue < hi), "中性"
    )
    ratio = width / height if height else 1
    shape = "接近正方形" if 0.9 <= ratio <= 1.1 else ("竖版（像书籍封面）" if ratio < 0.9 else "横版（像书脊或跨页）")
    tone = "明亮" if brightness > 170 else ("中等" if brightness > 90 else "沉稳偏暗")
    keywords = [f"{color}封面", shape.split("（")[0]]
    return {
        "engine": "rule",
        "title": "",
        "author": "",
        "publisher": "",
        "category": "",
        "keywords": keywords,
        "confidence": 0.25,
        "desc": (
            f"本地图像分析：尺寸 {width}x{height}，{shape}，整体{tone}，主色调约{color}（饱和度 {round(saturation, 2)}）。"
            "未配置视觉模型，仅给出弱标签，建议配合书名关键词一起提问。"
        ),
    }


async def analyze(path: str) -> dict:
    """识图入口：视觉模型 → PIL 降级"""
    if not path:
        return {"engine": "none", "keywords": [], "desc": "未提供图片"}
    abs_path = path if os.path.isabs(path) else os.path.join(settings_base(), path)
    if not os.path.exists(abs_path):
        return {"engine": "none", "keywords": [], "desc": f"图片不存在: {path}"}

    config = await llm.load_config()
    model = llm.get_chat_model(vision=True) if llm.llm_enabled(config) else None
    if model is not None:
        try:
            from langchain_core.messages import HumanMessage, SystemMessage

            with open(abs_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode()
            suffix = (os.path.splitext(abs_path)[1] or ".jpg").lstrip(".").lower()
            mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                    "webp": "image/webp", "gif": "image/gif"}.get(suffix, "image/jpeg")
            template = await prompts.get_prompt("image_recognize")
            message = HumanMessage(
                content=[
                    {"type": "text", "text": template},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ]
            )
            result = await model.ainvoke([SystemMessage(content="你是严谨的图书封面识别器，只输出 JSON。"), message])
            text = getattr(result, "content", "") or ""
            if isinstance(text, list):
                text = "".join(c.get("text", "") if isinstance(c, dict) else str(c) for c in text)
            data = extract_json(text)
            if isinstance(data, dict) and (data.get("title") or data.get("keywords")):
                data["engine"] = "vision"
                data.setdefault("confidence", 0.6)
                data.setdefault("desc", "")
                return data
            logger.info("vision model returned unparsable content")
        except Exception as exc:
            logger.info("vision model failed, fallback PIL: %s", exc)
    result = _local_analyze(abs_path)
    result["engine"] = "rule"
    return result


def settings_base() -> str:
    import settings

    return settings.BASE_DIR


def build_query(recognized: dict, fallback: str = "") -> str:
    """识图结果转成检索 query"""
    parts = []
    for key in ("title", "author", "publisher", "category"):
        value = recognized.get(key)
        if value:
            parts.append(str(value))
    parts += [str(k) for k in (recognized.get("keywords") or [])[:4]]
    query = " ".join(parts).strip()
    return query or fallback or "封面识别图书"
