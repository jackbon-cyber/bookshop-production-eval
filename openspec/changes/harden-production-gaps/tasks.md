# Tasks

## 1. 基础守卫与配置（B3 / B8 部分）

- [x] 1.1 `settings.py`：生产 fail-fast 密钥校验、`COVER_SOURCES` 默认 `none`、新增 `LLM_REQUEST_BUDGET_SEC` / `LLM_MAX_CONCURRENCY` / `UVICORN_WORKERS` 与单实例告警；`run_demo.ps1` 显式注入演示密钥。验证：`python -c "import settings"` 在缺失密钥时抛错，演示脚本可启动。
- [x] 1.2 生成 `fastapi-app/requirements.lock` 精确锁定版本，并同步 `requirements.txt` 的 alembic/pytest 依赖。验证：`pip install -r requirements.lock --dry-run` 或等价解析成功。

## 2. 数据库迁移（B6）

- [x] 2.1 新增 `alembic.ini`、`alembic/env.py`、`alembic/script.py.mako` 与 baseline 迁移、`token_revocation` 迁移。验证：`alembic upgrade head` 在空 SQLite 上成功且表结构正确；重复执行不报错。
- [x] 2.2 编写 `tests/test_migration.py`（happy path：升级后表存在；失败路径：重复升级幂等）。验证：`pytest -q tests/test_migration.py` 全通过。

## 3. Token 吊销（B4）

- [x] 3.1 新增 `common/revocation.py`（记录/查询/按主体吊销/过期清理）与 `TokenRevocation` 模型，接入 `common/deps.py:resolve_token`。验证：吊销后 token 401，未吊销 token 200。
- [x] 3.2 新增 `POST /logout`（`api/auth.py`），在 `api/user.py` 改密与停用账号处调用吊销。验证：`tests/test_revocation.py` 覆盖登出、改密、停用、admin/reader ID 隔离四条 happy path 与未登录登出失败路径。

## 4. 可观测性（B5）

- [x] 4.1 新增 `common/logging_setup.py`（JSON Formatter + `X-Request-Id` 中间件）与 `/healthz/live`、`/healthz/ready`，接入 `main.py`。验证：响应头回显 request id、JSON 日志含同字段、DB 不可用时 ready 返回 503。
- [x] 4.2 编写 `tests/test_observability.py`（happy path：探针与 request id；失败路径：不可达 DB 的 503）。验证：`pytest -q tests/test_observability.py` 全通过。

## 5. API 契约（B7）

- [x] 5.1 新增 `common/validation.py` 与核心写接口 Pydantic 模型（登录/注册/改密/公告/图书），`RequestValidationError` 统一转 400 中文 `code/msg/data`。验证：`tests/test_contract.py` 覆盖合法载荷与缺字段/错类型失败路径。
- [x] 5.2 修复 `fastapi-app/scripts/smoke_test.py` 过时公告类型夹具。验证：演示环境执行 `python scripts/smoke_test.py` → 69/69 通过。

## 6. 容器化与交付（B1）

- [x] 6.1 新增 `Dockerfile`、`.dockerignore`、`docker-compose.yml`、`deploy/nginx.conf`、`deploy/entrypoint.sh`。验证：`docker compose config` 通过（若本机无 docker，则用 YAML 解析与 shell 语法检查替代并记录）。
- [x] 6.2 新增 `.github/workflows/ci.yml`（安装锁定依赖、编译、pytest、前端构建）。验证：YAML 语法解析通过且命令与本地等价执行一致。

## 7. 集成验收与文档同步

- [x] 7.1 编写 `tests/conftest.py` 与集成测试基座，运行 `pytest -q` 全量通过 + `python -m compileall` 无错 + `npm run build` 通过。
- [x] 7.2 同步更新 `README.md`、`docs/DEPLOYMENT_GUIDE.md`、`docs/PRODUCTION_ASSESSMENT.md`、`docs/REMEDIATION_PLAN.md` 关闭 B1–B8 并声明单实例约束；写 `handoff.md`。验证：文档命令实测可执行且无过时声明。

## Workflow follow-up

- 全分支审查 `git diff <base>...HEAD` 与双线审查通过后，再按用户确认决定是否归档变更并推送到 GitHub。
