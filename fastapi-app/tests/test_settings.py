"""B3/B8 配置守卫测试：fail-fast、默认禁用外网封面与 LLM 预算。"""
import importlib
import os
import sys

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)


def test_production_secret_fail_fast(monkeypatch):
    monkeypatch.delenv("APP_SECRET_KEY", raising=False)
    monkeypatch.delenv("DB_ENGINE", raising=False)
    import settings

    try:
        importlib.reload(settings)
        raise AssertionError("expected RuntimeError for missing secret in production mode")
    except RuntimeError as exc:
        assert "APP_SECRET_KEY" in str(exc)
    finally:
        monkeypatch.setenv("APP_SECRET_KEY", "test-only-secret-key-not-for-production-1234")
        monkeypatch.setenv("DB_ENGINE", "tortoise.backends.sqlite")
        importlib.reload(settings)


def test_safe_defaults(monkeypatch):
    monkeypatch.delenv("COVER_SOURCES", raising=False)
    import settings

    importlib.reload(settings)
    assert settings.COVER_SOURCES == []
    assert settings.UVICORN_WORKERS == 1
    assert settings.LLM_REQUEST_BUDGET_SEC > 0
    assert settings.LLM_MAX_CONCURRENCY > 0
