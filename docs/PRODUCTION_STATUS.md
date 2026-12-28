# 生产就绪状态与未完成项标记（LIVE STATUS）

> 更新时间：2026-12-28
> 适用范围：`bookshop-production-eval` 当前 `master` 分支
> **目的**：把"已真实验证"与"明确未完成 / 未达标"分开标记，避免把单机基线误读为大规模生产级。

---

## 一、状态总览

| 项 | 状态 | 证据 / 说明 |
|---|---|---|
| B1 容器化与标准交付 | ✅ 完成并实测 | 多阶段 `Dockerfile`（Node+Python）、`docker-compose.yml`、`deploy/nginx.conf`、`entrypoint.sh` |
| B2 自动化验证与 CI | ✅ 完成并实测 | `pytest` 14/14、冒烟 69/69、安全回归 35/35、`.github/workflows/ci.yml` |
| B3 单实例刚性约束 | ✅ 完成并实测 | `APP_SECRET_KEY` fail-fast、`UVICORN_WORKERS=1` |
| B4 Token 吊销 | ✅ 完成并实测 | `token_revocation` 表、登出/改密/停用吊销、同秒竞态已修复 |
| B5 可观测性 | ✅ 完成并实测 | `/healthz/live`、`/healthz/ready`、`X-Request-Id`、JSON 日志 |
| B6 版本化迁移 | ✅ 完成并实测 | Alembic `0001_baseline → 0002_token_revocation` 在 MySQL 8.0 执行成功 |
| B7 接口契约校验 | ✅ 完成并实测 | Pydantic 请求模型、统一 400 中文错误映射 |
| B8 依赖与预算守卫 | ✅ 完成并实测 | `requirements.lock` 精确锁定、`COVER_SOURCES=none`、LLM 预算配置 |
| 真实 MySQL 8 容器全链路 | ✅ 完成并实测 | 12 张业务表、Alembic 迁移、Nginx 入口 69/69 + 35/35 |
| 真实 LLM 联调 | ✅ 完成并实测 | 阿里云百炼兼容端点 + `qwen-plus`：`engine=llm`、35/35 安全回归 |
| 自签 TLS 终止 | ✅ 完成并实测 | `deploy/nginx.tls.conf` + `docker-compose.tls.yml`，301/TLS 握手/全链路通过 |
| 备份恢复演练 | ✅ 完成并实测 | `mysqldump` → 独立库恢复，12 表、book 43/43、app_user 9/9、token_revocation 6/6 |
| 故障注入与自愈 | ✅ 完成并实测 | `docker stop/start mysql`：live 200、ready 503 → 约 3 分钟自愈 200 |

---

## 二、明确未完成 / 未达标项（必须标记）

> 标记含义：**NOT DONE** = 本仓库当前版本未实现或未验证；不可宣称已完成，上线前需按"关闭条件"逐项闭环。

### U1 — 性能压测未达标（BLOCKER for 高并发）
- **状态**：❌ NOT DONE（已实测但未达标）
- **实测数据**（Windows Docker Desktop + 单 uvicorn worker + 容器 MySQL 8，经 Nginx）：
  | 并发 | 请求数 | 成功率 | p50 | p95 | RPS |
  |---|---|---|---|---|---|
  | 5 | 20 | 100% | 1.7s | 2.3s | 2.6 |
  | 20 | 80 | 100% | 4.4s | 6.4s | 3.9 |
  | 50 | 200 | 100% | 9.6s | 14.7s | 4.4 |
- **影响**：0 错误但吞吐仅 ~4 RPS、p95 10–15s，**不可用于高并发或对外 SaaS**
- **关闭条件**：在目标 Linux SSD 生产环境重测并达到约定 SLA；定位慢请求（锁/连接/向量索引/Windows 卷 I/O）；必要时进入 U2 横向扩容改造

### U2 — 单机刚性约束 / 不可横向扩容（P2 架构债）
- **状态**：❌ NOT DONE（明确设计为单实例，非缺陷但属能力边界）
- **具体**：`UVICORN_WORKERS=1`，进程内状态包括 `InMemorySaver`、登录限流、本地 Chroma、本地上传文件
- **关闭条件**：Redis 外化限流与 token 黑名单、Redis/LangGraph 持久化 checkpointer、向量库服务化（Chroma Server/Qdrant/Milvus）、对象存储（S3/OSS），并通过双实例滚动发布无会话丢失验证

### U3 — 公网域名与正式 CA 证书未配置（部署环境）
- **状态**：❌ NOT DONE（本机仅用自签证书验证 TLS 终止链路）
- **关闭条件**：申请真实域名与 CA 证书（Let's Encrypt / 企业 CA），配置 `ALLOWED_ORIGINS` 为正式域名，完成公网 HTTPS 验收与 HSTS/证书续期

### U4 — 生产备份定时任务与异地存储未建立
- **状态**：⚠️ PARTIAL（已演练 `mysqldump` 恢复，但无定时/异地/自动化）
- **关闭条件**：cron / K8s CronJob 定时备份 + 异地对象存储 + 定期恢复演练与 RPO/RTO 记录

### U5 — 监控告警与日志采集未接入
- **状态**：⚠️ PARTIAL（有 `/healthz` 与 JSON 结构化日志，无外部采集/告警）
- **关闭条件**： Prometheus/Grafana 或等价监控、日志聚合、错误率与 `/healthz/ready` 告警通道

### U6 — 真实 LLM 降级与成本护栏未在生产压测中闭环
- **状态**：⚠️ PARTIAL（真实模型功能联调通过，嵌入模型 404 已降级本地 n-gram）
- **具体**：`llm_config` 表 `embedModel=text-embedding-3-small` 在百炼端点返回 404；`chatModel` 曾被预置 `deepseek-chat` 覆盖，需管理端显式设为 `qwen-plus`
- **关闭条件**：确认目标供应商的 chat/embed 模型名与配额，配置熔断/预算告警，验证超时与降级在高峰下的表现

### U7 — 冒烟夹具与真实 LLM 模式不兼容（测试债）
- **状态**：⚠️ PARTIAL（默认降级模式 69/69；真实 LLM 模式 66/69）
- **具体**：3 条断言仍写死"无 Key / `llmEnabled=False` / `deepseek-chat`"，在真实 LLM 模式下失败，非功能缺陷
- **关闭条件**：让 `smoke_test.py` 按 `/llm/status` 动态断言，或在 CI 中用独立降级配置运行

### U8 — 安全评审 / 渗透测试未做
- **状态**：❌ NOT DONE（35 项安全回归通过，但不等同于完整安全评审）
- **关闭条件**：第三方或内部安全团队完成 OWASP 核查、依赖漏洞扫描、权限边界复核

---

## 三、当前可下结论

| 结论 | 表述 |
|---|---|
| ✅ 可宣称 | 达到**单机可运维生产基线**：真实 MySQL 8 容器全链路、Alembic、真实 LLM、TLS 终止、备份恢复、故障自愈、安全回归均已实测通过 |
| ❌ 不可宣称 | 达到**对外 SaaS / 高并发 / 高可用生产级**（U1、U2、U3、U8 未闭环） |

---

## 四、上线前最小检查清单

1. `APP_SECRET_KEY`（≥32 随机字符）、`DB_PASSWORD`、`MYSQL_ROOT_PASSWORD`、`ALLOWED_ORIGINS` 由部署环境注入，绝不入库
2. `docker compose up --build -d` → `/healthz/live` 200、`/healthz/ready` 200
3. 如需 HTTPS：`docker compose -f docker-compose.yml -f docker-compose.tls.yml up -d` 并挂载正式证书
4. 执行 `mysqldump` 备份并验证可恢复
5. 在目标 Linux 环境完成压测并确认 SLA（当前 U1 未达标）
6. 逐项确认 U1–U8 的处置结论（接受风险 / 排期关闭）
