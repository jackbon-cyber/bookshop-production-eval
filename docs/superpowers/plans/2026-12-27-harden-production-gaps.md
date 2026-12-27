# 施工单：harden-production-gaps（2026-12-27）

> 对应 `openspec/changes/harden-production-gaps/tasks.md`。本文件只写文件级步骤与测试，不重复需求陈述。

## Task 1.1 — settings.py 与 run_demo.ps1

- `settings.py`：在 `_APP_SECRET_PLACEHOLDERS` 判定后增加 `if APP_SECRET_IS_EPHEMERAL and not DB_IS_SQLITE: raise RuntimeError(...)`；新增 `LLM_REQUEST_BUDGET_SEC`、`LLM_MAX_CONCURRENCY`、`UVICORN_WORKERS` 与单实例告警常量；`COVER_SOURCES` 默认改为 `none`。
- `run_demo.ps1`：设置 `$env:APP_SECRET_KEY = "demo-only-secret-key-not-for-production-2026"`；新增 `tests/test_settings.py`（fail-fast 与默认值两条路径）。

## Task 1.2 — requirements.lock

- 用当前 `.venv_eval` 的 `pip freeze` 生成精确锁定文件 `fastapi-app/requirements.lock`；`requirements.txt` 增加 `alembic`、`pytest`、`httpx`。

## Task 2.1/2.2 — Alembic

- `alembic.ini`、`alembic/env.py`（用 `settings.DB_URL`，`target_metadata` 从 `models.Base.metadata` 取，需确认 Tortoise 元数据方式；若 Tortoise 不提供 SQLAlchemy metadata，则用 `op.create_table` 手工 DDL）。
- 版本链：`0001_baseline.py`（`revision = "0001_baseline"`, `down_revision = None`，空 `upgrade`/`downgrade`，用于 stamp 既有库）、`0002_token_revocation.py`（新增 `token_revocation` 表）。
- `tests/test_migration.py`：用临时 SQLite 调用 Alembic `command.upgrade` 两次断言幂等与表存在。

## Task 3.1/3.2 — Token 吊销

- `models.py`：新增 `TokenRevocation(Model)`（`token_nonce`, `role`, `user_id`, `expires_at`, `created_at`，`table = "token_revocation"`）。
- `common/revocation.py`：`revoke_token(payload)`, `revoke_principal(role, user_id)`, `is_revoked(payload)`, `purge_expired()`；魔法值常量化。
- `common/deps.py:resolve_token`：解析成功后 `await is_revoked(payload)` 为 True 则返回 None。
- `api/auth.py`：新增 `POST /logout`（`require_login`）调用 `revoke_token`。
- `api/user.py`：改密与停用账号处调用 `revoke_principal`。
- `tests/test_revocation.py`：覆盖 5 条场景。

## Task 4.1/4.2 — 可观测性

- `common/logging_setup.py`：`JsonFormatter`、`RequestIdMiddleware`、`setup_logging()`。
- `api/health.py`：`GET /healthz/live`、`GET /healthz/ready`（`await connections.get("default").execute_query("SELECT 1")` 或 Tortoise 原生连接检查），失败返回 JSONResponse 503。
- `main.py`：启动时 `setup_logging()` + `app.add_middleware(RequestIdMiddleware)` + 扫描新增 health 模块。
- `tests/test_observability.py`：探针与请求 ID 回显、异常脱敏。

## Task 5.1/5.2 — API 契约

- `common/validation.py`：`RequestValidationError` handler 转 400 中文；核心写模型 `LoginRequest`、`RegisterRequest`、`ChangePasswordRequest`、`NoticeRequest`、`BookRequest`。
- `api/auth.py`、`api/user.py`、`api/notice.py`、`api/book.py`：对应端点改 `body: XxxRequest`。
- `scripts/smoke_test.py`：公告 `"type": "通知"` → `"公告"`。
- `tests/test_contract.py`：合法与非法载荷各一条。

## Task 6.1/6.2 — 交付与 CI

- `Dockerfile`（多阶段：node build → python 3.12-slim + .venv + uvicorn）、`.dockerignore`、`docker-compose.yml`（api 单 worker + mysql:8 + nginx）、`deploy/nginx.conf`、`deploy/entrypoint.sh`（执行 alembic upgrade head 后启动 uvicorn， workers=1）。
- `.github/workflows/ci.yml`：Python 3.12 + Node 20，安装锁定依赖、compileall、pytest、npm ci + npm run build。

## Task 7.1/7.2 — 集成与文档

- `tests/conftest.py`：导入 `main.app` 用 `httpx.ASGITransport` 做无端口测试。
- 全量 `pytest -q` + `compileall` + `smoke_test.py` + `npm run build`。
- 更新 4 份文档与 `handoff.md`。
