"""B5 可观测性测试：探针、请求 ID 与错误脱敏。"""
from common.logging_setup import JsonFormatter, _sanitize


async def test_liveness_and_readiness(client):
    live = await client.get("/healthz/live")
    assert live.status_code == 200
    assert live.json() == {"status": "ok"}

    ready = await client.get("/healthz/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}


async def test_request_id_echo_and_generation(client):
    resp = await client.get("/healthz/live", headers={"X-Request-Id": "trace-abc-123"})
    assert resp.headers["X-Request-Id"] == "trace-abc-123"

    generated = await client.get("/healthz/live")
    assert generated.headers["X-Request-Id"]


def test_log_sanitization():
    assert "<redacted>" in _sanitize("token=abc123secret")
    import logging

    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", (), None)
    rec.request_id = "rid-1"
    assert '"request_id": "rid-1"' in JsonFormatter().format(rec)
