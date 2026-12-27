# -*- coding: utf-8 -*-
"""启动入口：CORS、路由自动扫描注册、预热与后台任务。

    python main.py     ->  http://127.0.0.1:9090  (docs: /docs, /redoc)
"""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import settings  # noqa: E402  (必须先于 api/agent 导入)
from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import RedirectResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from tortoise.contrib.fastapi import register_tortoise  # noqa: E402

from common.exception import register_exception_handlers  # noqa: E402
from common.logging_setup import RequestIdMiddleware, setup_logging  # noqa: E402
from common.response import ok  # noqa: E402

setup_logging()
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("bookshop.main")

app = FastAPI(
    title="多 Agent 图书推荐与阅读规划系统",
    description=(
        "FastAPI + LangChain + LangGraph：Supervisor 编排画像分析 / 检索推荐 / 阅读规划 / 多模态识图 "
        "4 个专家 Agent。未配置大模型 Key 时全系统自动降级为本地规则引擎 + 本地向量检索。"
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(RequestIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    # 安全修复 DEF-011：不再 allow_origins=["*"] + allow_credentials=True。
    # 白名单由 settings.ALLOWED_ORIGINS 控制；未命中白名单的 Origin 不会被回显。
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "token", "X-Visitor-Id", "X-Request-Id"],
    expose_headers=["Content-Length"],
)

register_exception_handlers(app)

# ------------------------------------------------------------------ 路由自动扫描注册
_api_dir = os.path.join(settings.BASE_DIR, "api")
for _name in sorted(os.listdir(_api_dir)):
    if not _name.endswith(".py") or _name.startswith("__"):
        continue
    _module_name = f"api.{_name[:-3]}"
    try:
        _module = __import__(_module_name, fromlist=["router"])
        app.include_router(_module.router)
        logger.info("registered router: %s", _module_name)
    except Exception as exc:  # 单个模块出错不影响整体启动
        logger.error("register router %s failed: %s", _module_name, exc)

# 静态化仅保留封面目录：files/cover/xxx.jpg -> /files/cover/xxx.jpg（算法生成的占位图，无隐私数据）
# 安全修复 DEF-012：用户上传的图（files/image/**）不再静态挂载，
# 改由 api/files.py 的 /files/image/{tail} 校验 HMAC 签名后返回。
# 必须注册在 API 路由之后：/files/upload 等接口优先匹配，未命中的 /files/cover/** 才落到静态目录
app.mount("/files/cover", StaticFiles(directory=settings.COVER_DIR), name="covers")

register_tortoise(
    app,
    config=settings.TORTOISE_ORM,
    generate_schemas=False,  # 建表请手工导入 SQL；SQLite 演示库由 bootstrap 自动建表
    add_exception_handlers=False,
)


@app.get("/", include_in_schema=False)
async def index():
    return RedirectResponse("/docs")


@app.get("/health", tags=["系统"], include_in_schema=False)
async def health():
    return ok({"status": "up", "db": settings.DB_ENGINE, "serverHost": settings.SERVER_HOST})


@app.get("/settings", tags=["系统"])
async def client_settings():
    """前端启动时可读取的公开配置"""
    return ok({
        "serverHost": settings.SERVER_HOST,
        "maxImageMb": settings.MAX_IMAGE_MB,
        "coverSources": settings.COVER_SOURCES,
        "retrieveTopK": settings.RETRIEVE_TOP_K,
        "agentMaxRounds": settings.AGENT_MAX_ROUNDS,
        "dbEngine": settings.DB_ENGINE,
        # 校验上限同步给前端，避免 placeholder 与后端策略分裂（修复 DEF-017）
        "minUsernameLen": settings.MIN_USERNAME_LEN,
        "minPasswordLen": settings.MIN_PASSWORD_LEN,
        "planMaxDays": settings.PLAN_MAX_DAYS,
    })


async def _warmup():
    """启动三件事：热加载 LLM 配置 → 向量库为空则重建索引 → 后台补齐网络封面"""
    from agent import llm, vectorstore

    if settings.APP_SECRET_IS_EPHEMERAL:
        logger.warning(
            "APP_SECRET_KEY 未配置或仍为仓库示例值，本次启动使用随机临时密钥："
            "重启后一切 token 失效，且不同实例间签发的 token 互不认账。"
            "请在 .env 里显式配置 APP_SECRET_KEY（≥ 32 位随机串）。"
        )

    # 安全修复 DEF-002：把存量明文 / plain: 口令统一升级为 pbkdf2 摘要
    try:
        from bootstrap import migrate_plaintext_passwords

        migrated = await migrate_plaintext_passwords()
        if migrated:
            logger.info("口令摘要迁移完成：%s", migrated)
    except Exception as exc:
        logger.error("口令摘要迁移失败（不会阻断启动）：%s", exc)

    if settings.UVICORN_WORKERS > 1:
        logger.error(
            "检测到 UVICORN_WORKERS=%s：当前架构的短期记忆(InMemorySaver)、登录限流、"
            "向量索引与上传文件均为进程内状态，多 worker 会导致状态不一致。"
            "请保持 workers=1，待 Redis/外部向量库/对象存储改造后再扩容。",
            settings.UVICORN_WORKERS,
        )

    config = await llm.load_config(force=True)
    logger.info(
        "LLM 配置：%s（chat=%s vision=%s embed=%s）",
        "已启用" if llm.llm_enabled(config) else "未配置 Key，降级为本地规则引擎",
        config.get("chatModel"), config.get("visionModel") or "-", config.get("embedModel"),
    )

    if settings.DB_IS_SQLITE and settings.DB_AUTO_INIT:
        try:
            from bootstrap import ensure_schema_and_seed

            stats = await ensure_schema_and_seed()
            logger.info("SQLite 演示库初始化完成：%s", stats)
        except Exception as exc:
            logger.error("sqlite auto init failed: %s", exc)

    try:
        if vectorstore.is_empty():
            stats = await vectorstore.reindex_all()
            logger.info("向量库为空，已自动重建索引：%s", stats)
        else:
            logger.info("向量库已就绪：%s", vectorstore.get_store().stats())
    except Exception as exc:
        logger.error("vector index warmup failed: %s", exc)

    from models import Book

    total = await Book.all().count()
    if total == 0:
        logger.warning("图书表为空：请先导入 sql/book_system.sql（或改用 SQLite 自动初始化）")

    asyncio.create_task(_fill_covers())


async def _fill_covers():
    """后台异步补齐缺失的网络真实封面（不阻塞启动）"""
    from models import Book
    from common.cover import fetch_covers_for

    try:
        await asyncio.sleep(3)
        rows = await Book.filter(status=1).order_by("-heat").limit(settings.COVER_FETCH_LIMIT)
        missing = [b for b in rows if not (b.cover or "").startswith("files/cover/net_")]
        if not missing:
            logger.info("封面已齐备，跳过后台抓取")
            return
        logger.info("后台开始补齐 %s 本书的网络封面（上限 %s）", len(missing), settings.COVER_FETCH_LIMIT)
        result = await fetch_covers_for(missing, persist=True)
        logger.info("后台封面抓取完成：%s", result)
    except Exception as exc:
        logger.warning("后台封面抓取中断：%s", exc)


@app.on_event("startup")
async def _on_startup():
    await _warmup()


@app.on_event("shutdown")
async def _on_shutdown():
    logger.info("service shutting down")


if __name__ == "__main__":
    import uvicorn

    # 直接传 app 对象，避免 uvicorn 二次导入 main 导致路由重复注册
    uvicorn.run(app, host=settings.SERVER_HOST_BIND, port=settings.SERVER_PORT, reload=False)
