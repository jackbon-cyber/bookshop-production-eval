# -*- coding: utf-8 -*-
"""全部配置走环境变量（支持同目录 .env 文件）。

本地开发只需在 fastapi-app/.env 里填 LLM_API_KEY / LLM_BASE_URL / LLM_CHAT_MODEL 等；
已存在的真实环境变量优先级高于 .env。管理端「AI 模型配置」保存后写入 llm_config 表，
其优先级又高于本文件（见 agent/llm.py:load_config）。

演示环境若没有 MySQL，可设置：
    set DB_ENGINE=tortoise.backends.sqlite
    set DB_NAME=data/demo.sqlite3
"""
import os
import secrets

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 先加载 .env，后续 _env() 才能读到（装了 python-dotenv 才生效，未装则忽略）
try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
except ImportError:  # pragma: no cover
    pass


def _env(key: str, default: str = "") -> str:
    val = os.getenv(key)
    return default if val is None or val == "" else val


def _env_int(key: str, default: int) -> int:
    try:
        return int(_env(key, str(default)))
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(_env(key, str(default)))
    except ValueError:
        return default


# ---------------------------------------------------------------- 数据库
# 兼容历史写法 tortoise.backends.mysql/sqlite：归一为 Tortoise 要求的 DSN scheme（mysql/sqlite）。
_ENGINE_RAW = _env("DB_ENGINE", "mysql")
DB_ENGINE = _ENGINE_RAW.rsplit(".", 1)[-1]
DB_IS_SQLITE = DB_ENGINE == "sqlite"
DB_HOST = _env("DB_HOST", "localhost")
DB_PORT = _env_int("DB_PORT", 3306)
DB_NAME = _env("DB_NAME", "data/demo.sqlite3" if DB_IS_SQLITE else "recommendation_system")
DB_USER = _env("DB_USER", "root")
DB_PASSWORD = _env("DB_PASSWORD", "root")
# SQLite 场景下没有手工导入 SQL 的能力时，允许启动自动建表 + 灌种子数据
DB_AUTO_INIT = _env("DB_AUTO_INIT", "1" if DB_IS_SQLITE else "0") == "1"

if DB_IS_SQLITE:
    # 相对路径统一挂到项目目录下
    if not os.path.isabs(DB_NAME):
        DB_NAME = os.path.join(BASE_DIR, DB_NAME)
    os.makedirs(os.path.dirname(DB_NAME), exist_ok=True)
    DB_URL = f"sqlite://{DB_NAME}"
else:
    DB_URL = (
        f"{DB_ENGINE}://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
        f"?charset=utf8mb4"
    )

# ---------------------------------------------------------------- 服务
SERVER_HOST = _env("SERVER_HOST", "http://127.0.0.1:9090")
SERVER_PORT = _env_int("SERVER_PORT", 9090)
SERVER_HOST_BIND = _env("SERVER_HOST_BIND", "127.0.0.1")
# 单实例刚性约束：InMemorySaver / 进程内限流 / 本地向量与文件目录均绑定单进程。
UVICORN_WORKERS = _env_int("UVICORN_WORKERS", 1)
SINGLE_INSTANCE_ONLY = True

# ---------------------------------------------------------------- 大模型
LLM_API_KEY = _env("LLM_API_KEY", "")
LLM_BASE_URL = _env("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_CHAT_MODEL = _env("LLM_CHAT_MODEL", "deepseek-chat")
LLM_VISION_MODEL = _env("LLM_VISION_MODEL", "")
LLM_EMBED_MODEL = _env("LLM_EMBED_MODEL", "text-embedding-3-small")
LLM_TEMPERATURE = _env_float("LLM_TEMPERATURE", 0.7)
LLM_TIMEOUT = _env_int("LLM_TIMEOUT", 60)

# ---------------------------------------------------------------- 向量 / 检索
# 向量库后端：chroma（默认，持久化目录 CHROMA_DIR）| json（自研 numpy + JSON 轻量库）
VECTOR_BACKEND = _env("VECTOR_BACKEND", "chroma").strip().lower()
CHROMA_DIR = _env("CHROMA_DIR", os.path.join(BASE_DIR, "data", "chroma"))
CHROMA_COLLECTION = _env("CHROMA_COLLECTION", "books")
if not os.path.isabs(CHROMA_DIR):
    CHROMA_DIR = os.path.join(BASE_DIR, CHROMA_DIR)
VECTOR_STORE_PATH = _env("VECTOR_STORE_PATH", os.path.join(BASE_DIR, "data/vector_store.json"))
EMBED_DIM = _env_int("EMBED_DIM", 4096)
RETRIEVE_TOP_K = _env_int("RETRIEVE_TOP_K", 6)
CF_MIN_RATING = _env_float("CF_MIN_RATING", 4.0)
CF_MIN_SIMILAR_USERS = _env_int("CF_MIN_SIMILAR_USERS", 1)
RECOMMEND_MIN_LOCAL = _env_int("RECOMMEND_MIN_LOCAL", 3)

# ---------------------------------------------------------------- 文件 / 封面
UPLOAD_DIR = _env("UPLOAD_DIR", os.path.join(BASE_DIR, "files"))
COVER_DIR = os.path.join(UPLOAD_DIR, "cover")
IMAGE_DIR = os.path.join(UPLOAD_DIR, "image")
MAX_IMAGE_MB = _env_int("MAX_IMAGE_MB", 8)
# 安全修复 DEF-012：上传图片改走带 HMAC 签名的临时链接（默认 7 天），不再公开可枚举
MEDIA_URL_TTL_SEC = _env_int("MEDIA_URL_TTL_SEC", 604800)
COVER_SOURCES = [
    s.strip()
    for s in _env("COVER_SOURCES", "none").split(",")
    if s.strip() and s.strip().lower() not in ("none", "off")  # 生产默认关闭联网抓封面
]
COVER_FETCH_LIMIT = _env_int("COVER_FETCH_LIMIT", 200)
COVER_FETCH_CONCURRENCY = _env_int("COVER_FETCH_CONCURRENCY", 3)
COVER_FETCH_INTERVAL = _env_float("COVER_FETCH_INTERVAL", 0.2)
COVER_CACHE_PATH = _env("COVER_CACHE_PATH", os.path.join(BASE_DIR, "data/cover_fetch.json"))

# ---------------------------------------------------------------- 鉴权
# 安全修复 DEF-001：不提供可用的默认密钥。
#   未配置 APP_SECRET_KEY（或仍沿用仓库里那个示例值）时，进程启动即随机生成一把临时密钥，
#   重启后旧 token 全部失效（演示环境可接受），并在启动日志里告警。
#   生产部署必须显式配置一把 ≥32 位的随机串。
_APP_SECRET_PLACEHOLDERS = {
    "", "bookshop-agent-secret-key-change-me", "change-me", "secret", "your-secret-key",
    # .env.example 里的占位值直接抄过来用 = 公开密钥，同样视为未配置
    "change-me-in-production",
}
_secret_raw = _env("APP_SECRET_KEY", "")
APP_SECRET_IS_EPHEMERAL = _secret_raw.strip().lower() in _APP_SECRET_PLACEHOLDERS
# 生产 fail-fast：非 SQLite 演示模式下禁止随机临时密钥，避免多实例互不认账与重启全员失效。
if APP_SECRET_IS_EPHEMERAL and not DB_IS_SQLITE:
    raise RuntimeError(
        "APP_SECRET_KEY 未配置或仍为占位值：生产模式拒绝启动。"
        "请设置 ≥32 位随机串（例如 openssl rand -base64 32）。"
    )
APP_SECRET_KEY = _secret_raw if not APP_SECRET_IS_EPHEMERAL else secrets.token_urlsafe(32)
# 演示环境专用密钥（仅 run_demo.ps1 显式注入，绝不可用于生产）
DEMO_SECRET_KEY = "demo-only-secret-key-not-for-production-2026"
if APP_SECRET_KEY == DEMO_SECRET_KEY and not DB_IS_SQLITE:
    raise RuntimeError("演示密钥不得用于 MySQL 生产模式")
TOKEN_TTL_DAYS = _env_int("TOKEN_TTL_DAYS", 7)
PBKDF2_ITERATIONS = _env_int("PBKDF2_ITERATIONS", 120000)
MIN_PASSWORD_LEN = _env_int("MIN_PASSWORD_LEN", 6)
MIN_USERNAME_LEN = _env_int("MIN_USERNAME_LEN", 3)
# 安全修复 DEF-002：不再接受「未加前缀的明文」口令摘要。存量明文由 bootstrap 启动时无损迁移为 pbkdf2
# （库里存的本来就是原文，可直接重算摘要），因此默认关闭即可，留此开关只为应急回滚。
ALLOW_LEGACY_PLAINTEXT_LOGIN = _env("ALLOW_LEGACY_PLAINTEXT_LOGIN", "0") == "1"
# 安全修复 DEF-028：登录失败限流（单进程内存计数）。窗口内同一「账号+来源」失败达到上限即锁定。
LOGIN_FAIL_LIMIT = _env_int("LOGIN_FAIL_LIMIT", 5)
LOGIN_FAIL_WINDOW_SEC = _env_int("LOGIN_FAIL_WINDOW_SEC", 300)
LOGIN_FAIL_LOCK_SEC = _env_int("LOGIN_FAIL_LOCK_SEC", 600)

# 安全修复 DEF-011：CORS 白名单，默认只放行本地前端源；带凭证时禁止通配。
ALLOWED_ORIGINS = [
    o.strip()
    for o in _env(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",")
    if o.strip() and o.strip() != "*"
]

# ---------------------------------------------------------------- Agent
AGENT_MAX_ROUNDS = _env_int("AGENT_MAX_ROUNDS", 6)
AGENT_HISTORY_ROUNDS = _env_int("AGENT_HISTORY_ROUNDS", 6)
AGENT_ENABLE_LLM_RERANK = _env("AGENT_ENABLE_LLM_RERANK", "1") == "1"
# 请求预算与并发上限：防止单次 Agent 编排无限占用资源
LLM_REQUEST_BUDGET_SEC = _env_int("LLM_REQUEST_BUDGET_SEC", 120)
LLM_MAX_CONCURRENCY = _env_int("LLM_MAX_CONCURRENCY", 4)

# 阅读计划规则：约 1 页 / 分钟，天数 clamp [1, 60]
PLAN_PAGES_PER_MINUTE = _env_float("PLAN_PAGES_PER_MINUTE", 1.0)
PLAN_MAX_DAYS = _env_int("PLAN_MAX_DAYS", 60)
PLAN_MIN_DAYS = _env_int("PLAN_MIN_DAYS", 1)
PLAN_MAX_BOOKS = _env_int("PLAN_MAX_BOOKS", 3)
PLAN_DEFAULT_DAILY_MINUTES = _env_int("PLAN_DEFAULT_DAILY_MINUTES", 40)

for _d in (
    UPLOAD_DIR,
    COVER_DIR,
    IMAGE_DIR,
    os.path.dirname(VECTOR_STORE_PATH),
    CHROMA_DIR if VECTOR_BACKEND == "chroma" else BASE_DIR,
):
    if _d:
        os.makedirs(_d, exist_ok=True)

TORTOISE_ORM = {
    "connections": {"default": DB_URL},
    "apps": {
        "models": {
            "models": ["models"],
            "default_connection": "default",
        }
    },
    "use_tz": False,
    "timezone": "Asia/Shanghai",
}
