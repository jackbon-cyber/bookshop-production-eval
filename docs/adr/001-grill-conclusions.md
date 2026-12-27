# 01 Grill 澄清结论与 Approaches 对比

> 变更：`harden-production-gaps`；日期：2026-12-27

## 四类必答问题

### 1. 边界

- **做**：关闭 `docs/PRODUCTION_ASSESSMENT.md` 的 B1、B2、B4、B5、B6、B7、B8，并以「单实例刚性约束 + 文档/配置告警」闭环 B3。
- **不做**：Redis 化限流、Redis/DB checkpointer、外部向量服务、对象存储、LLM 推理独立拆分、全部 79 端点的 Pydantic 化、P2 多实例高可用。
- **兼容**：API 路径、`Header: token`、`{"code","msg","data"}` 响应体、现有 13 张表与 `recommendation_system.sql` 基线全部保持向后兼容。

### 2. 异常

- 缺失/占位/弱 `APP_SECRET_KEY`：启动失败（fail-fast），不生成临时密钥（演示脚本 `run_demo.ps1` 例外，显式注入演示密钥）。
- `/healthz/ready`：MySQL 或向量库不可用时返回 HTTP 503 + `{"status":"not_ready",...}`，不抛 500。
- token 吊销：已登出/已改密/已停用的 token 立即返回 401 `AuthError`。
- JSON 日志：捕获异常时记录 `request_id` 与脱敏后的错误摘要，不回显绝对路径、密钥或口令。
- Alembic 迁移：在已有库上执行 `alembic stamp head` 不会重建表，仅新增 `token_revocation` 表。

### 3. 权限

- `/logout` 需要已登录（读者或管理员）；只能吊销当前 token，不能吊销他人 token。
- 改密/停用账号时吊销该用户所有历史 token（读者与管理员分表，按 `user_id + role` 匹配）。
- `/healthz/*` 不暴露密钥、DSN、版本号或内部堆栈；默认仅本地/内网访问。
- 管理端接口仍走 `require_admin`，读者接口仍走 `require_reader`；不在新代码中放宽任何鉴权。

### 4. 验收（公开入口）

| 入口 | 输入 | 期望结果 |
| --- | --- | --- |
| `docker compose config` | 仓库根目录 | 输出合法配置，单 worker，无语法错误 |
| `pytest -q` | `tests/` | 全通过，含 happy path + 失败路径 |
| `POST /login` → `POST /logout` → `GET /settings` | 同一 token | 登出前 200，登出后 401 |
| `GET /healthz/live` / `/healthz/ready` | 无 | 200 `{"status":"ok"}` / 数据库可用时 200 |
| 任一业务请求 | 无/带 `X-Request-Id` | 响应头含 `X-Request-Id`，JSON 日志含同字段 |
| `alembic upgrade head` | 已有 MySQL/SQLite 库 | 仅新增 `token_revocation`，现有数据无损 |
| `POST /login {"username":"admin","password":"admin"}` | 非法输入模型 | 统一 400 中文错误，不出现 Pydantic 英文原文 |
| `python scripts/smoke_test.py` | 演示环境 | 69/69 通过 |

## Approaches 对比

| 方案 | 做法 | 优势 | 代价 |
| --- | --- | --- | --- |
| **A（推荐）单机可运维加固** | Docker/Compose 单 worker + Alembic + pytest/CI + token 吊销 + JSON 日志/探针 + 核心 Pydantic 模型 + 锁文件；B3 以单实例约束闭环 | 一次覆盖 B1–B8；不引入新基础设施；可在本机完整验证 | 不具备水平扩容能力（与现状一致，不制造假象） |
| B 全量 P0+P1+P2 重构 | 引入 Redis、外部向量服务、对象存储、拆分推理服务 | 真正解决多实例 | 需 3 套新基础设施，工期数周，无法在当前环境端到端验证 |
| C 仅补文档与脚本 | 不新增代码，只写部署脚本与 README | 最快 | 后端缺口（吊销、探针、日志、契约）依旧存在，不满足「补上 8 项」 |

**推荐：方案 A。** 与 ADR-001 一致，全部 8 项有明确代码/配置交付与可执行验收，不越界到 P2。
**用户选择：方案 A（单机可运维加固）。**

## 关键约束（沿用既有事实）

- Python 3.11+ / FastAPI 0.135 / Tortoise ORM / LangGraph 1.2 / Vue 3 + Vite 6。
- 认证：`Header: token`（HMAC-SHA256，role 进载荷）；响应体统一 `{"code","msg","data"}`。
- 数据库：`sys_admin` 与 `app_user` 独立自增 ID；`require_reader` 严格拒绝 admin token。
- 演示模式：`run_demo.ps1` 设置 SQLite + `COVER_SOURCES=none`，必须继续零依赖可跑。
