"""pytest 测试基座：使用独立临时 SQLite 库，避免污染演示数据。"""
import os
import sys
import tempfile

import pytest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

os.environ.setdefault("APP_SECRET_KEY", "test-only-secret-key-not-for-production-1234")
os.environ.setdefault("DB_ENGINE", "tortoise.backends.sqlite")
os.environ.setdefault("COVER_SOURCES", "none")
os.environ["DB_AUTO_INIT"] = "0"

_TMP_DIR = tempfile.mkdtemp(prefix="bookshop_test_")
os.environ["DB_NAME"] = os.path.join(_TMP_DIR, "test.sqlite3")

import settings  # noqa: E402
from tortoise import Tortoise  # noqa: E402
import main  # noqa: E402

main._warmup = lambda: None
main._fill_covers = lambda: None


@pytest.fixture(scope="session", autouse=True)
def _init_db():
    """同步初始化 Tortoise，并在会话结束时显式关闭 aiosqlite 非守护线程。"""
    import asyncio
    from datetime import datetime
    from models import Admin
    from common.security import hash_password

    async def _boot():
        await Tortoise.init(config=settings.TORTOISE_ORM, _enable_global_fallback=True)
        await Tortoise.generate_schemas()
        if not await Admin.filter(username="demo_admin").exists():
            await Admin.create(
                username="demo_admin", password=hash_password("admin123"), nickname="Admin",
                role="admin", status=1, createTime=datetime.now(), updateTime=datetime.now(),
            )

    asyncio.run(_boot())
    yield
    asyncio.run(Tortoise.close_connections())


@pytest.fixture
async def client():
    """使用 ASGITransport 直接驱动 ASGI 应用，避免 TestClient 启动/退出事件循环挂起。"""
    import httpx

    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
