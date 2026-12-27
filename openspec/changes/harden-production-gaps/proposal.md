# Proposal

## Why

`docs/PRODUCTION_ASSESSMENT.md` 实测结论指出本项目仍有 8 项生产阻断项（B1–B8）：无容器化交付、无自动化测试与 CI、进程内状态无法多实例、无 Token 吊销、无可观测性、无版本化数据库迁移、API 契约松散、外部依赖未锁定。用户要求按方案 A 补齐全部 8 项，使系统达到「单机可运维、可重复构建、可验证」的生产准入基线。

## What Changes

- **B1 容器化交付**：新增 `Dockerfile`、`.dockerignore`、`docker-compose.yml`、`deploy/nginx.conf`、`deploy/entrypoint.sh`，单 worker 一键起全栈。
- **B2 自动化测试与 CI**：新增 `pytest.ini`、`tests/`（单元 + 集成，happy path 与失败路径）、`.github/workflows/ci.yml`；修复 `fastapi-app/scripts/smoke_test.py` 中过时的公告类型夹具（`"通知"` → `"公告"`）。
- **B3 单实例刚性约束**：Compose 与启动脚本强制单 worker；`settings.py` 启动期检测多实例风险并告警；部署文档明确禁止水平扩容直至 Redis 化改造完成。
- **B4 Token 吊销**：新增 `token_revocation` 表与 `common/revocation.py`；新增 `POST /logout`，改密/停用账号时吊销该主体历史 token，`current_user` 校验黑名单。
- **B5 可观测性**：新增 `/healthz/live`、`/healthz/ready`、`common/logging_setup.py`（JSON 结构化日志 + 请求 ID 中间件 + 异常脱敏）。
- **B6 数据库迁移**：新增 `alembic.ini`、`alembic/` 环境与首个版本化迁移，兼容既有 `recommendation_system.sql` 基线。
- **B7 API 契约收口**：核心写接口改用 Pydantic 请求模型（登录/注册/改密/公告/图书），统一 422 → `{"code":"400","msg":...}` 中文错误响应。
- **B8 外部依赖与预算**：新增精确锁定的 `fastapi-app/requirements.lock`；`COVER_SOURCES` 默认 `none`；新增 LLM 请求超时预算与并发上限配置。
- **向后兼容**：既有 API 路径、Header `token`、`code/msg/data` 响应体、13 张既有表语义全部不变；仅新增表与端点。**BREAKING**：`run_demo.ps1` 之外的生产启动在 `APP_SECRET_KEY` 缺失/占位时改为 fail-fast（不再静默生成临时密钥）。

## Capabilities

### New Capabilities
- `production-packaging`: 容器化构建、单实例编排与反代配置
- `automated-verification`: pytest 测试套件、CI 门禁与冒烟脚本正确性
- `token-revocation`: 登出、改密/停用联动吊销与鉴权校验
- `runtime-observability`: 存活/就绪探针、结构化日志与请求追踪
- `schema-migration`: Alembic 版本化数据库迁移
- `api-contract-validation`: 核心写接口 Pydantic 校验与统一错误收口
- `dependency-and-budget-guard`: 依赖锁定、封面抓取默认关闭与 LLM 请求预算

### Modified Capabilities
（无既有 OpenSpec 主规格）

## Impact

- 后端：`fastapi-app/main.py`、`settings.py`、`common/deps.py`、`common/security.py`、`api/auth.py`、`api/user.py`、`api/notice.py`、`api/book.py`、`scripts/smoke_test.py`、`requirements.txt`
- 新增：`fastapi-app/common/revocation.py`、`common/logging_setup.py`、`common/validation.py`、`alembic/`、`deploy/`、`tests/`、`.github/workflows/ci.yml`
- 文档：`README.md`、`docs/DEPLOYMENT_GUIDE.md`、`docs/PRODUCTION_ASSESSMENT.md`、`docs/REMEDIATION_PLAN.md` 同步实施结果
- 依赖：新增 `alembic`、`pytest`、`httpx`、`pydantic`（FastAPI 已含）；不引入 Redis / 外部向量服务 / 对象存储
