# 生产整改计划（Remediation Plan）

> 按优先级拆分，每项给出「现状 → 目标 → 验收标准」。完成 P0 + P1 后重新评估生产准入。
> 详细阻断项见 [`PRODUCTION_ASSESSMENT.md`](./PRODUCTION_ASSESSMENT.md)。

---

## P0：上线前必备（预计 1–2 人周）

| # | 项目 | 现状 | 目标 | 验收标准 |
| --- | --- | --- | --- | --- |
| P0-1 | 容器化 | 无 Dockerfile / Compose | `Dockerfile`（多阶段构建）、`docker-compose.yml`（app + MySQL + Nginx）、`.dockerignore` | `docker compose up --build` 一条命令起全栈 |
| P0-2 | 固定密钥与默认口令 | 占位密钥触发随机临时密钥；种子 `admin/admin` | 部署脚本强制校验 `APP_SECRET_KEY` 长度 ≥32 且非黑名单；首次登录强制改密 | 缺失/弱密钥时启动失败（fail-fast） |
| P0-3 | 健康检查 | 无 `/healthz` | `/healthz/live`、`/healthz/ready`（DB + 向量库 + LLM 可选） | K8s/Compose 探针可用 |
| P0-4 | 结构化日志 | `logging.basicConfig` stdout | JSON 日志、请求 ID 中间件、按天轮转、错误堆栈脱敏 | 日志可采集到 ELK/Loki |
| P0-5 | 数据库迁移 | MySQL 手工导入 SQL | Alembic 版本化迁移 + 种子脚本分离 | 从空库自动升级到最新版本 |
| P0-6 | 自动化测试与 CI | 仅临时 QA 脚本；`smoke_test.py` 3 条过时夹具 | pytest 单元/集成测试 + GitHub Actions；修正 `smoke_test.py` 公告类型 `通知`→`公告` | PR 门禁全绿，含覆盖率报告 |
| P0-7 | 依赖锁文件 | `requirements.txt` 未精确锁定 | `pip-compile` 生成锁定文件 + 安全漏洞扫描（pip-audit / npm audit） | 重复构建依赖图一致 |

---

## P1：单实例安全与稳定性加固（预计 2–3 人周）

| # | 项目 | 现状 | 目标 | 验收标准 |
| --- | --- | --- | --- | --- |
| P1-1 | Token 吊销 | 无 logout / 黑名单 | 新增 `token_blacklist` 表或 Redis 集合；登出、改密、停用账号时吊销；token 载荷带 `pwdVersion` | 改密后旧 token 立即 401 |
| P1-2 | 请求契约 | 大量 `body: dict` | 逐端点 Pydantic 请求/响应模型，统一错误码枚举 | OpenAPI schema 完整、无 `object` 泛化 |
| P1-3 | 访客凭证 | `X-Visitor-Id` 客户端自生成 | 服务端签发短期访客 Cookie/签名 ID，防伪造与会话劫持 | 伪造 ID 无法通过校验 |
| P1-4 | LLM 请求预算 | 单请求最长可至分钟级 | 全局超时预算、并发信号量、熔断与降级、LLM 成本计量 | 压测下 P95 可控、过载快速失败 |
| P1-5 | 文件上传 | 本地磁盘 + 7 天签名链接 | 对象存储（S3/OSS/MinIO）、内容类型校验、病毒扫描、短 TTL | 多实例可共享文件 |
| P1-6 | 联网封面抓取 | 默认开启豆瓣/Google 抓取 | 默认 `COVER_SOURCES=none`，改异步任务 + 审批白名单 | 不因外部站点波动阻塞启动 |
| P1-7 | 可观测性 | 仅 `agent_run_log` 表 | Prometheus metrics（QPS/延迟/LLM 失败率/token 消耗）+ 告警规则 | Grafana 面板 + 告警联通 |

---

## P2：多实例与高可用（预计 3–5 人周）

| # | 项目 | 现状 | 目标 | 验收标准 |
| --- | --- | --- | --- | --- |
| P2-1 | 限流外部化 | 进程内 `_buckets` | Redis 滑动窗口 + 令牌桶 | 多实例共享同一限流阈值 |
| P2-2 | Checkpointer 持久化 | `InMemorySaver` | `RedisSaver` / `PostgresSaver` | 滚动发布不丢对话上下文 |
| P2-3 | 向量库服务化 | 本地 Chroma / JSON | Chroma Server / Qdrant / Milvus | 多副本共享同一索引，支持重建 |
| P2-4 | 推理服务拆分 | 与 Web 同进程 | LLM 推理独立 worker + 队列削峰 | Web 与推理独立扩缩容 |
| P2-5 | 多环境配置 | `.env` 手工管理 | 配置中心 / K8s ConfigMap + Secret | 密钥不落仓库、可轮换 |

---

## 立即可做的最小修复（10 分钟）

`fastapi-app/scripts/smoke_test.py` 中把公告测试 fixtures 的 `"type": "通知"` 改为 `"type": "公告"`，即可让 69/69 冒烟通过（后端校验无需改动，合法枚举见 `api/notice.py`）。
