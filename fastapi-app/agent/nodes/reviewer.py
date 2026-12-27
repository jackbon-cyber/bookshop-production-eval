# -*- coding: utf-8 -*-
"""Reviewer：汇总各节点输出，拼装最终回答（Markdown）。"""
import logging
import re

from agent import llm, memory, prompts
from agent.nodes.supervisor import INTENT_LABEL
from agent.tracing import traced
from common.utils import truncate

logger = logging.getLogger("bookshop.reviewer")

# 修复 DEF-035：正文承诺的本数与卡片数量对齐
_COUNT_RE = re.compile(r"(挑选|推荐|选出|选取|选定|精选|给出|列出|选了)\s*(\d+)\s*本")


def reconcile(answer: str, books: list) -> tuple:
    """让「正文承诺的本数」驱动卡片数量，而不是反过来。

    上一版用 len(books) 去覆写正文数字，会把模型诚实的「推荐 2 本」篡改成「6 本」，
    比原缺陷（说 3 本、给 6 本）更糟：现在变成了伪造一致。召回结果已按相关度排序，
    因此正文说几本就只展示最靠前的几本；候选不够时才下调正文数字。
    """
    count = len(books or [])
    if not answer or not count:
        return answer, books or []
    hit = _COUNT_RE.search(answer)
    if hit:
        want = int(hit.group(2))
        if 0 < want < count:
            return answer, (books or [])[:want]
        if want > count:
            return _COUNT_RE.sub(lambda m: f"{m.group(1)}{count}本", answer, count=1), books
        return answer, books
    return f"{answer.rstrip()}\n\n_本轮实际给出 {count} 张推荐卡片。_", books


def rule_answer(state: dict) -> str:
    intent = state.get("intent") or "chat"
    query = state.get("query") or ""
    profile = state.get("profile") or {}
    books = state.get("recommendations") or []
    plan = state.get("plan") or {}
    image = state.get("imageInfo") or {}
    label = INTENT_LABEL.get(intent, "智能问答")
    lines = [f"**{label}** · 共 {len(state.get('trace') or [])} 个节点协作完成", ""]

    if intent == "image_search":
        title = image.get("title") or "（未识别出确切书名）"
        author = image.get("author") or ""
        lines.append(f"### 📷 识图结果\n- 书名：**{title}**{'　作者：' + author if author else ''}")
        if image.get("desc"):
            lines.append(f"- 图像分析：{truncate(image['desc'], 140)}")
        lines.append("")

    if profile.get("style") and intent in ("recommend", "plan", "profile", "image_search"):
        lines.append(f"### 🧭 你的阅读画像\n{profile['style']}（画像版本 v{profile.get('profileVersion') or 1}）\n")

    if books:
        lines.append(f"### 📚 为你挑选 {len(books)} 本")
        for idx, book in enumerate(books, 1):
            meta = " · ".join(x for x in [book.get("author"), book.get("category"),
                                          f"评分 {book.get('rating')}" if book.get("rating") else ""] if x)
            star = "🔥" if (book.get("recall") or {}).get("cf") else ("🌐" if book.get("external") else "📖")
            lines.append(f"{idx}. {star} **《{book.get('title')}》**（{meta or '信息待补充'}）")
            if book.get("reason"):
                lines.append(f"   - 理由：{book['reason']}")
        lines.append("")

    if plan.get("tasks"):
        days = plan.get("days") or len({t.get("dayIndex") for t in plan["tasks"]})
        lines.append(
            f"### 🗓️ 阅读计划「{plan.get('name')}」\n"
            f"周期 **{days} 天**，每天约 **{plan.get('dailyMinutes')} 分钟**，"
            f"共 **{len(plan['tasks'])}** 个逐日任务，计划编号 `#{plan.get('planId')}`，可在「我的计划」打卡。"
        )
        for task in plan["tasks"][:5]:
            lines.append(f"- Day{task.get('dayIndex')}（{task.get('date')}）：{task.get('task')}")
        if len(plan["tasks"]) > 5:
            lines.append(f"- …还有 {len(plan['tasks']) - 5} 条任务")
        lines.append("")

    if not books and not plan.get("tasks") and intent in ("chat", ""):
        lines.append(
            "你好 👋 我是图书推荐助手，可以这样问我：\n"
            "- `推荐几本入门经济学的书`\n"
            "- `我想两周读完这 3 本书，帮我安排每日任务`\n"
            "- `拍照搜书`（上传一张封面照片）\n"
            "- `分析一下我的阅读画像`\n"
        )
    elif not books and not plan.get("tasks"):
        lines.append("本轮没有找到高度匹配的书目，换个说法或补充作者/分类再试试～")

    lines.append("---\n*引擎：{}（未配置大模型 Key 时自动降级为本地规则 + 本地向量检索）*".format(
        "大模型 + 本地兜底" if llm.llm_enabled() else "本地规则引擎"))
    return "\n".join(lines)


@traced("reviewer")
async def node_reviewer(state: dict) -> dict:
    books = state.get("recommendations") or []
    plan = state.get("plan") or {}
    image = state.get("imageInfo") or {}
    profile = state.get("profile") or {}
    tool_calls = [{"tool": "assemble", "args": {"intent": state.get("intent")},
                   "result": f"books={len(books)} tasks={len(plan.get('tasks') or [])}"}]
    answer = None
    engine = "rule"
    if llm.llm_enabled():
        template = await prompts.get_prompt("answer_summary")
        system = prompts.render(
            template,
            query=state.get("query", ""),
            intent=state.get("intent", ""),
            profile=str(profile)[:400],
            books=str([{k: b.get(k) for k in ("title", "author", "reason")} for b in books])[:1200],
            plan=str({k: plan.get(k) for k in ("name", "days", "dailyMinutes")} if plan else "无"),
            image=str({k: image.get(k) for k in ("title", "author", "desc")} if image else "无"),
            history=await memory.history_text(state.get("userId"), state.get("sessionId"), 4),
        )
        answer = await llm.aask(system, state.get("query") or "")
        if answer:
            engine = "llm"
            answer, books = reconcile(answer, books)
            tool_calls.append({"tool": "llm_answer", "args": {}, "result": truncate(answer, 60)})
    if not answer:
        answer = rule_answer(state)
    # 长期记忆：把这次问答沉淀成洞察
    try:
        if state.get("userId"):
            await memory.compress_insight(state["userId"], state.get("query", ""), answer, state.get("sessionId"))
    except Exception as exc:
        logger.info("compress insight skipped: %s", exc)
    return {
        "answer": answer,
        "recommendations": books,
        "engine": engine,
        "done": (state.get("done") or []) + ["reviewer"],
        "toolCalls": tool_calls,
    }
