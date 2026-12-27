# Design

## Context

现有系统为 FastAPI + Tortoise ORM 单体，单进程运行；`settings.py` 已实现占位密钥黑名单与随机临时密钥，`common/security.py` 使用自研 HMAC Token（载荷含 userId/role/exp/nonce），`common/deps.py` 的 `current_user` 每次请求查库解析主体，`main.py` 用 `logging.basicConfig` 与自动扫描 `api/*.py`。新增能力必须保持既有鉴权头、响应体与 13 张既有表兼容。详见 `docs/adr/001-production-gaps-scope.md`。

## Goals / Non-Goals

**Goals：**
- 以最小侵入方式在 `main.py` 启动生命周期与依赖层挂载可观测性、吊销校验与错误收口。
- 所有新增能力可在本机离线演示环境（SQLite + 无 LLM Key）端到端验证。
- 交付物可重复构建、可自动测试、可通过版本化迁移升级。

**Non-Goals：**
- 不引入 Redis、外部向量服务、对象存储；不实现多 worker/多副本状态共享。
- 不重写全部 79 个端点；仅核心写接口切换 Pydantic 模型。
- 不引入分布式事务（单库，Seata 不适用）。

## Decisions

| 决策 | 选择 | 理由 | 放弃的替代 |
| --- | --- | --- | --- |
| 单实例约束落地 | Compose 固定单 worker + 启动期 `UVICORN_WORKERS` 检测告警 | 与 `InMemorySaver`/进程内限流事实一致，不制造多实例假象 | 强行上 Redis（超范围、无法本机验证） |
| Token 吊销存储 | 新增 `token_revocation` 表，按 `(role, user_id, token_hash)` 记录 jti/nonce | 与现有 HMAC Token 的 nonce 字段天然对齐，无需改 token 格式；随业务库一同备份 | 内存黑名单（重启失效）、签名密钥轮换（影响全量用户） |
| 吊销校验点 | `common/deps.py:resolve_token` 查表校验 nonce | 所有依赖 `current_user` 的端点自动生效，无需逐端点改动 | 每个端点手工校验（易漏） |
| 结构化日志 | 纯标准库 `logging.Formatter` 输出 JSON 行 + `BaseHTTPMiddleware` 注入 `X-Request-Id` | 零新增运行时依赖，兼容 Windows/Linux | structlog / loguru（新依赖与迁移成本） |
| API 契约升级范围 | 登录、注册、改密、公告增改、图书新增使用 Pydantic `BaseModel`；`RequestValidationError` 统一转 400 中文 | 覆盖高危写入口，回归面可控 | 全量 79 端点一次性改造（风险过高） |
| 数据库迁移 | Alembic + 空 baseline（指向现有 13 表） + `token_revocation` 版本 | 新库可跑全量 SQL 后 stamp；旧库 upgrade 仅增一张表 | 手写增量 SQL（无版本追踪） |
| 依赖锁定 | 生成精确固定版本 `requirements.lock`，CI 用 `pip install -r requirements.lock` | 保证不同时间构建依赖图一致 | `pip-compile`（需额外工具，可后续引入） |

## Risks / Trade-offs

- **[风险] 吊销表随 token 累积增长** → 缓解：记录 `expires_at`，提供按过期时间清理的运维脚本/定时任务；演示环境体量极小。
- **[风险] `resolve_token` 增加一次 DB 查询** → 缓解：仅已携带 token 的请求触发，且主键/唯一索引命中；单实例可接受。
- **[风险] Alembic 与 Tortoise `generate_schemas` 并存可能重复建表** → 缓解：`DB_AUTO_INIT` 仅演示模式开启，生产强制 0；迁移表用 `IF NOT EXISTS` 语义。
- **[风险] fail-fast 密钥校验会中断既有演示脚本** → 缓解：`run_demo.ps1` 显式注入演示专用常量密钥并在日志告警；生产环境变量缺失则拒绝启动。
- **[风险] Pydantic 新模型对既有前端字段造成 422** → 缓解：核心写模型使用 `extra="ignore"` 且保留所有既有可选字段与默认值；冒烟与回归脚本验证。

## Migration Plan

1. 现有部署：备份数据库 → `alembic stamp head` 前的基线版本 → `alembic upgrade head` 新增 `token_revocation` → 滚动重启单实例。
2. 新部署：导入 `recommendation_system.sql` → `alembic stamp <baseline>` → `alembic upgrade head`。
3. 回滚：删除 `token_revocation` 表并回退代码版本；已登出的 token 在回滚后可能恢复有效（受 `TOKEN_TTL_DAYS` 限制），故生产回滚应同时轮换 `APP_SECRET_KEY`。
