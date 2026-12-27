# ADR-001：8 项生产缺口补齐的实施范围与形态

- 状态：已定稿（2026-12-27）
- 关联变更：`harden-production-gaps`
- 关联评估：`docs/PRODUCTION_ASSESSMENT.md` B1–B8

## 决策

按 **单机可运维加固（P0 为主 + B8 局部）** 实施，一次性关闭以下 8 项阻断：

| 缺口 | 交付 |
| --- | --- |
| B1 容器化与标准化交付 | `Dockerfile`、`.dockerignore`、`docker-compose.yml`、`deploy/nginx.conf`、`deploy/entrypoint.sh` |
| B2 自动化测试与 CI | `pytest.ini`、`tests/`（单元 + 集成）、`.github/workflows/ci.yml`、修正 `smoke_test.py` 过时公告类型 |
| B3 多实例状态不共享 | **明确标注为单机约束**：Compose 固定单 worker + `README/DEPLOYMENT_GUIDE` 强告警；不擅自引入 Redis（见「放弃」） |
| B4 Token 吊销 | `token_revocation` 表 + `/logout` + 改密/停用时吊销 + `parse_token`/`current_user` 校验黑名单 |
| B5 可观测性 | `/healthz/live`、`/healthz/ready`、`common/logging_setup.py` JSON 结构化日志 + `X-Request-Id` 中间件 |
| B6 数据库迁移 | Alembic 环境与首个 baseline 迁移，兼容现有 `recommendation_system.sql` |
| B7 API 契约 | 核心写接口 Pydantic 请求模型（登录/注册/改密/公告/图书）+ 统一 422→业务 400 收口 |
| B8 外部依赖风险 | `requirements.lock` 精确锁定、封面抓取默认关闭（`COVER_SOURCES=none`）、LLM 全局超时预算中间件 |

## 为什么

1. 用户要求「补上之前 8 项生产缺口」，对应 `PRODUCTION_ASSESSMENT.md` 的 B1–B8，而不是 P1/P2 全量重构。
2. 现有代码强绑定进程内状态（`InMemorySaver`、进程内限流、本地向量目录、本地文件目录），真正关闭 B3 需要 Redis + 外部向量服务 + 对象存储，属于 P2 架构演进，与「补齐」不是同一成本量级。
3. 保留单机可运维边界，把 B3 以**可验证的单实例约束 + 显式文档告警**方式闭环，避免制造「看起来支持多实例、实际串状态」的假象。

## 放弃的方案

| 方案 | 放弃原因 |
| --- | --- |
| 引入 Redis/外部向量库/对象存储一次性解决 B3 | 超出本次范围，需要新增基础设施、改造 4 个子系统并重写部署文档；应作为后续独立变更 |
| 全量重写所有 79 个端点为 Pydantic 模型 | 回归面过大；先覆盖高危写接口，其余在 P1 迭代 |
| 用 `gh` CLI 推送验证 CI | 本机 `gh` 未登录，CI 在 GitHub 侧执行，本地只做等价命令验证 |

## 约束（不得违反）

- 不破坏既有 API 路径、Header `token` 鉴权方式、`code/msg/data` 响应体约定。
- 不修改 `sys_admin` / `app_user` 表已有列语义；新增表通过版本化迁移。
- 不把任何密钥、Token、口令写入代码或仓库。
- 严格遵守 `CODE_STANDARD.md`、`ARCHITECTURE_GUARD.md` 与 `seata-tx-guard.mdc`（本项目单库，不引入分布式事务）。
