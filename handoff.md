# Handoff — harden-production-gaps（方案 A：单机可运维加固）

## 交付范围
- OpenSpec 变更：`openspec/changes/harden-production-gaps/`（proposal / 7 份 delta spec / design / tasks，严格校验通过）
- ADR：`docs/adr/001-production-gaps-scope.md`、`docs/adr/001-grill-conclusions.md`
- 施工单：`docs/superpowers/plans/2026-12-27-harden-production-gaps.md`
- 实施结果：`docs/REMEDIATION_RESULTS.md`
- B1–B8 代码/配置/测试/CI 全部落地

## 验收证据
| 项目 | 命令 | 结果 |
| --- | --- | --- |
| 单元测试 | `pytest -q` | 14/14 通过 |
| 冒烟测试 | `python scripts/smoke_test.py` | 69/69 通过 |
| 安全回归 | `python docs/testing/scripts_qa_regress.py` | 35/35 通过 |
| 迁移幂等 | `alembic upgrade head`（连跑两次） | 成功，`token_revocation` 已创建 |
| OpenSpec | `openspec validate harden-production-gaps --strict` | valid |

## 上线前必做
1. 生成强密钥：`openssl rand -base64 32` → `APP_SECRET_KEY`
2. 设置 `DB_PASSWORD`、`MYSQL_ROOT_PASSWORD`、`ALLOWED_ORIGINS`
3. `docker compose up --build -d`，entrypoint 自动执行 `alembic upgrade head`
4. 验证 `/healthz/live` 与 `/healthz/ready`

## 刚性约束
- `UVICORN_WORKERS=1`，禁止 `deploy.replicas > 1`（短期记忆、限流、向量索引、上传文件均为进程内状态）。
- 生产模式下缺失/占位 `APP_SECRET_KEY` 直接 fail-fast，不再生成临时密钥。
- 新增表 `token_revocation` 随业务库备份；回滚代码时须同时轮换 `APP_SECRET_KEY` 以使已登出 token 失效。

## 后续 P2（未纳入本次）
Redis 外化限流/Checkpointer、向量库服务化、对象存储与多实例扩容。

## 未完成 / 未达标项标记
详见 [`docs/PRODUCTION_STATUS.md`](docs/PRODUCTION_STATUS.md) 的 U1–U8 清单：
性能压测未达标（~4 RPS、p95 10–15s）、单机不可横向扩容、公网域名与正式 CA 证书、
备份定时化与异地存储、外部监控告警、LLM 嵌入模型与成本护栏、冒烟夹具对真实 LLM 模式的兼容、安全评审/渗透测试。
以上均为 **NOT DONE / PARTIAL**，不可宣称已达到对外 SaaS 或高并发生产级。
