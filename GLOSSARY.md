# 术语表（Glossary）

> 本次变更：`harden-production-gaps`。跨角色叫法在此定死，后续规格与代码统一使用。

| 术语 | 定义 |
| --- | --- |
| 8 项生产缺口 | `docs/PRODUCTION_ASSESSMENT.md` 第四节列出的 B1–B8 阻断项 |
| 单机可运维 | 单 Uvicorn worker + MySQL + 本地持久卷，通过容器编排一键起停，具备健康检查、日志与迁移能力 |
| 生产准入 | B1–B8 全部关闭且可重复验证；对外公网服务仍建议先做 P1 会话/访客加固 |
| Fail-fast 启动 | 缺失或弱 `APP_SECRET_KEY`、默认种子口令未改时，进程拒绝启动并输出明确错误 |
| 结构化日志 | JSON 行格式，固定包含 `ts/level/logger/request_id/message`，错误堆栈脱敏 |
| 请求 ID | 每个 HTTP 请求生成/透传的 `X-Request-Id`，贯穿日志与 `AgentRunLog` |
| 版本化迁移 | Alembic 管理的 MySQL schema 演进脚本，与 `recommendation_system.sql` 初始基线兼容 |
| 健康探针 | `/healthz/live`（进程存活）与 `/healthz/ready`（DB + 向量库可用性） |
| 容器化交付 | `Dockerfile` + `docker-compose.yml` + `.dockerignore` + Nginx 模板，一条命令构建启动 |
| 测试门禁 | pytest 单元/集成测试 + GitHub Actions，PR 必须通过；不依赖运行中服务的纯单测与需服务的集成测分离 |
| 依赖锁文件 | `requirements.lock`（精确版本哈希/固定版本）与 `vue/package-lock.json`（已有） |
| 凭据红线 | 任何 Token、口令、密钥不得出现在代码、提交、日志或 API 响应中 |
