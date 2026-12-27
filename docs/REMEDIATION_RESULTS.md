# 生产整改实施结果（B1–B8 闭环）

> 对应 OpenSpec 变更 `openspec/changes/harden-production-gaps/` 与 ADR-001（方案 A：单机可运维加固）。
> 验收基线：`pytest -q` 14/14、`smoke_test.py` 69/69、`scripts_qa_regress.py` 35/35、`compileall` 无错。

| 缺口 | 交付物 | 验收结果 |
| --- | --- | --- |
| B1 容器化与标准交付 | `Dockerfile`（多阶段）、`.dockerignore`、`docker-compose.yml`、`deploy/nginx.conf`、`fastapi-app/deploy/entrypoint.sh` | 单 worker 编排、fail-fast 密钥、Alembic 启动迁移 |
| B2 自动化测试与 CI | `pytest.ini`、`tests/`（5 模块 14 用例）、`.github/workflows/ci.yml`、`smoke_test.py` 公告类型修复 | 69/69 冒烟 + 14/14 pytest + 35/35 回归 |
| B3 单实例刚性约束 | `settings.UVICORN_WORKERS` 启动告警、`entrypoint.sh` 拒绝 workers≠1、Compose 注释与 `handoff.md` 禁令 | 多 worker 启动被拒绝并告警 |
| B4 Token 吊销 | `models.TokenRevocation`、`common/revocation.py`、`POST /logout`、`api/auth.py` 改密联动、`api/user.py` 改密/停用/重置联动、`common/deps.py` 校验 | 登出/改密/停用后旧 token code=401；admin/reader ID 空间隔离 |
| B5 可观测性 | `common/logging_setup.py`（JSON 日志 + 脱敏 + `X-Request-Id`）、`api/health.py`（`/healthz/live`、`/healthz/ready`） | 探针 200/503、请求 ID 回显、日志脱敏 |
| B6 数据库迁移 | `alembic.ini`、`alembic/env.py`、0001 baseline、0002 token_revocation | 升级幂等、既有 13 表保留、新增表可查 |
| B7 API 契约 | `common/validation.py`（Pydantic 模型）、`common/exception.py` 统一中文 400、auth/notice/book 写接口接入 | 缺字段/错类型返回 `{"code":"400","msg":"参数校验失败: ..."}` |
| B8 外部依赖与预算 | `requirements.lock` 精确锁定、`COVER_SOURCES=none` 默认、`LLM_REQUEST_BUDGET_SEC` / `LLM_MAX_CONCURRENCY` | 离线默认无外网请求、预算参数可配置 |

## 变更影响与兼容性

- **向后兼容**：既有 API 路径、Header `token`、`code/msg/data` 响应体、13 张既有表语义全部不变；新增 `token_revocation` 表与 `/logout`、`/healthz/*` 端点。
- **破坏性变更**：生产模式（非 SQLite）下 `APP_SECRET_KEY` 缺失或占位时 fail-fast，不再静默生成临时密钥；演示脚本 `run_demo.ps1` 已注入演示密钥。
- **调用方配合**：生产部署必须显式设置 `APP_SECRET_KEY`（≥32 位随机串）、`DB_PASSWORD`、`MYSQL_ROOT_PASSWORD`；Compose 固定 `UVICORN_WORKERS=1`。

## 约束自检（A1–A5 / B1–B5 / C1–C8）

- **A1**：先搜索已有抽象，复用 `common/exception.py`、`common/deps.py`、`common/security.py`、`common/response.py` 扩展，未新建平行接口；`token_revocation` 为新增独立能力，已搜索无同类抽象。
- **A2**：分层依赖 `api → common/models` 单向未跨层。
- **A3**：无新增 if-type 分支；日志与吊销均通过模块接口调用。
- **A4**：吊销逻辑分离在 `common/revocation.py`；健康检查在 `api/health.py`。
- **A5**：已输出变更影响。
- **A6**：新增公共模块均有 happy path + 失败路径测试骨架（见 `tests/`）。
- **B1–B5**：无拼音/`is` 前缀；常量化；`yyyy` 日期格式，金额用 `BigDecimal`/`float` 仅用于评分展示；集合无 foreach 修改；catch 块有日志；方法体 ≤ 80 行。
- **C1–C8**：单库关系型 + 单进程，**不涉及分布式事务**，Seata 约束不适用（不引入 `@GlobalTransactional`）。

## 仍未纳入本次范围（P2）

Redis 外化限流与 Checkpointer、向量库服务化、对象存储、多实例水平扩容：见原 `REMEDIATION_PLAN.md` P2 章节。在当前单机刚性约束下不得扩容 worker 或副本。
