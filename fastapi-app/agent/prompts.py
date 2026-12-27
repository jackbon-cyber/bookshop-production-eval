# -*- coding: utf-8 -*-
"""Prompt 中心：DB(prompt_template) > 内置默认，管理端可在线编辑并热生效。"""
import logging
from datetime import datetime
from typing import Dict, List

logger = logging.getLogger("bookshop.prompt")

# 内置默认模板（6 个模块）
DEFAULTS: Dict[str, dict] = {
    "intent_route": {
        "name": "意图路由 · Supervisor",
        "node": "supervisor",
        "remark": "决定下一个执行的专家 Agent，或结束调度",
        "content": (
            "你是图书推荐系统的总调度 Supervisor。根据用户问题、对话历史和已执行的节点，决定下一步。\n"
            "可选节点：profile(画像分析)、retriever(检索推荐)、planner(阅读规划)、"
            "multimodal(拍照识图)、FINISH(结束并交给 Reviewer 汇总)。\n"
            "规则：每个节点最多执行一次；已完成 {done}；图片输入必须走 multimodal；"
            "涉及“计划/打卡/安排”走 planner；需要个性化时先 profile 再 retriever。\n"
            "用户问题：{query}\n最近对话：{history}\n"
            "输出 JSON：{\"intent\":\"recommend|plan|image_search|chat|profile\","
            "\"next\":\"节点名或 FINISH\",\"reason\":\"一句话理由\"}"
        ),
    },
    "profile_analyze": {
        "name": "画像分析 · ProfileAgent",
        "node": "profile",
        "remark": "从书架与记忆推断阅读偏好",
        "content": (
            "你是阅读画像分析师。基于读者书架记录与长期记忆，提炼阅读偏好。\n"
            "统计摘要：{stats}\n长期记忆：{memory}\n读者自述：{query}\n"
            "输出 JSON：{\"categories\":[\"分类\"],\"tags\":[\"标签\"],"
            "\"avgRating\":4.2,\"style\":\"一句话风格描述\",\"reason\":\"推荐取向说明\"}"
        ),
    },
    "recommend_rank": {
        "name": "推荐重排 · RetrieverAgent",
        "node": "retriever",
        "remark": "对候选书做二次重排并给出理由",
        "content": (
            "你是选书顾问。候选书目（含初评分）：{candidates}\n"
            "读者画像：{profile}\n用户问题：{query}\n"
            "请挑出最合适的 {top_k} 本，优先贴合画像与问题，避免同一作者重复。"
            "只能使用候选中的 bookId。\n"
            "输出 JSON：{\"books\":[{\"bookId\":1,\"reason\":\"25字内个性化理由\"}]}，按推荐度排序。"
        ),
    },
    "plan_generate": {
        "name": "阅读规划 · PlannerAgent",
        "node": "planner",
        "remark": "把目标拆成逐日任务",
        "content": (
            "你是阅读规划师。按约 1 页/分钟把书目拆成逐日任务，聚焦不超过 {max_books} 本，"
            "天数范围 [{min_days},{max_days}]。\n"
            "用户目标：{query}\n书目信息：{books}\n解析到的约束：{hints}\n"
            "输出 JSON：{\"name\":\"计划名\",\"dailyMinutes\":40,"
            "\"tasks\":[{\"dayIndex\":1,\"date\":\"YYYY-MM-DD\",\"bookId\":1,\"pages\":30,\"minutes\":30,\"task\":\"读《书名》30页并做笔记\"}]}"
        ),
    },
    "image_recognize": {
        "name": "拍照识图 · MultimodalAgent",
        "node": "multimodal",
        "remark": "视觉模型识别封面",
        "content": (
            "你是图书识别助手。看图中的图书封面/书脊，识别书名、作者、出版社、类别。"
            "不确定的字段留空，不要编造。\n"
            "输出 JSON：{\"title\":\"\",\"author\":\"\",\"publisher\":\"\",\"category\":\"\","
            "\"keywords\":[\"用于检索的关键词\"],\"confidence\":0.0,\"desc\":\"画面描述\"}"
        ),
    },
    "answer_summary": {
        "name": "结果汇总 · Reviewer",
        "node": "reviewer",
        "remark": "汇总各专家产出，生成最终回答",
        "content": (
            "你是 reviewer，负责把专家 Agent 的中间结果汇总成给读者的最终回答。\n"
            "用户问题：{query}\n意图：{intent}\n画像：{profile}\n"
            "候选书目：{books}\n阅读计划：{plan}\n识图结果：{image}\n对话历史：{history}\n"
            "要求：Markdown 输出，先结论后理由；书目用列表给出「书名 — 作者：一句话理由」；"
            "不要虚构库里没有的书；回答里提到的书目数量必须与候选书目条数完全一致"
            "（写「为你挑选 N 本」时 N 取候选书目的实际条数，重点推荐的也用同样数目）；"
            "总字数 300 字以内。"
        ),
    },
}


def _row_to_dict(row) -> dict:
    return {
        "id": row.id,
        "pkey": row.pkey,
        "name": row.name,
        "node": row.node,
        "content": row.content,
        "enabled": row.enabled if row.enabled is not None else 1,
        "remark": row.remark,
        "updateTime": row.updateTime.strftime("%Y-%m-%d %H:%M:%S") if row.updateTime else None,
        "source": "db",
    }


async def get_prompt(key: str) -> str:
    """取模板内容：DB 启用 > 内置默认"""
    default = (DEFAULTS.get(key) or {}).get("content", "")
    try:
        from models import PromptTemplate

        row = await PromptTemplate.filter(pkey=key).first()
        if row and (row.enabled if row.enabled is not None else 1) == 1 and (row.content or "").strip():
            return row.content
    except Exception as exc:
        logger.debug("load prompt %s failed: %s", key, exc)
    return default


def render(template: str, **vars) -> str:
    """占位符替换，缺失的占位符保留原样"""
    text = template or ""
    for key, value in vars.items():
        text = text.replace("{" + key + "}", str(value))
    return text


async def list_prompts() -> List[dict]:
    from models import PromptTemplate

    rows = await PromptTemplate.all()
    db_map = {row.pkey: row for row in rows}
    out = []
    for key, default in DEFAULTS.items():
        row = db_map.get(key)
        if row:
            out.append(_row_to_dict(row))
        else:
            out.append(
                {
                    "id": None,
                    "pkey": key,
                    "name": default["name"],
                    "node": default["node"],
                    "content": default["content"],
                    "enabled": 1,
                    "remark": default["remark"],
                    "updateTime": None,
                    "source": "builtin",
                }
            )
    for row in rows:
        if row.pkey not in DEFAULTS:
            out.append(_row_to_dict(row))
    return out


async def save_prompt(payload: dict) -> dict:
    from models import PromptTemplate

    key = (payload.get("pkey") or "").strip()
    if not key:
        raise ValueError("pkey 不能为空")
    default = DEFAULTS.get(key, {})
    row = await PromptTemplate.filter(pkey=key).first()
    now = datetime.now()
    if row:
        row.content = payload.get("content", row.content)
        row.name = payload.get("name") or row.name
        row.node = payload.get("node") or row.node
        row.remark = payload.get("remark") or row.remark
        if payload.get("enabled") is not None:
            row.enabled = int(payload["enabled"])
        row.updateTime = now
        await row.save()
    else:
        row = await PromptTemplate.create(
            pkey=key,
            name=payload.get("name") or default.get("name") or key,
            node=payload.get("node") or default.get("node") or key,
            content=payload.get("content") or default.get("content", ""),
            enabled=int(payload.get("enabled", 1)),
            remark=payload.get("remark") or default.get("remark", ""),
            createTime=now,
            updateTime=now,
        )
    return _row_to_dict(row)


async def toggle_prompt(target_id: int, enabled: int = None) -> dict:
    from models import PromptTemplate

    row = await PromptTemplate.filter(id=target_id).first()
    if not row:
        raise ValueError("模板不存在")
    row.enabled = int(enabled) if enabled is not None else (0 if (row.enabled or 1) == 1 else 1)
    row.updateTime = datetime.now()
    await row.save()
    return _row_to_dict(row)


async def seed_prompts():
    """启动时补齐缺失的内置模板"""
    from models import PromptTemplate

    exists = {row.pkey for row in await PromptTemplate.all()}
    now = datetime.now()
    created = 0
    for key, default in DEFAULTS.items():
        if key in exists:
            continue
        await PromptTemplate.create(
            pkey=key, name=default["name"], node=default["node"], content=default["content"],
            enabled=1, remark=default["remark"], createTime=now, updateTime=now,
        )
        created += 1
    return created
