# -*- coding: utf-8 -*-
"""LLM 输出解析：容错抽取 JSON / 列表"""
import json
import re


def extract_json(text: str):
    """从可能带 ```json 包裹 / 前后解释文字的文本里抽出第一个 JSON 对象或数组"""
    if not text:
        return None
    text = text.strip()
    fence = re.search(r"```(?:json|JSON)?\s*(.+?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        if start < 0:
            continue
        depth = 0
        for i in range(start, len(text)):
            if text[i] == opener:
                depth += 1
            elif text[i] == closer:
                depth -= 1
                if depth == 0:
                    chunk = text[start: i + 1]
                    try:
                        return json.loads(chunk)
                    except Exception:
                        try:
                            return json.loads(re.sub(r",\s*([}\]])", r"\1", chunk))
                        except Exception:
                            break
    return None


def extract_list(value, key: str = None) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if key and isinstance(value.get(key), list):
            return value[key]
        for val in value.values():
            if isinstance(val, list):
                return val
        return [value]
    return []


def as_list(value) -> list:
    if not value:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    if isinstance(value, str):
        parts = re.split(r"[,，、;；\n]+", value)
        return [p.strip() for p in parts if p.strip()]
    return [value]


def as_int(value, default: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except Exception:
        match = re.search(r"-?\d+(\.\d+)?", str(value or ""))
        return int(float(match.group())) if match else default


def as_float(value, default: float = 0.0) -> float:
    try:
        return float(str(value).strip())
    except Exception:
        match = re.search(r"-?\d+(\.\d+)?", str(value or ""))
        return float(match.group()) if match else default


def one_line(text: str, limit: int = 120) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:limit]
