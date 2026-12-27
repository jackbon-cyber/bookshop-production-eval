# 生产就绪度评估报告（Production Readiness Assessment）

> 评估对象：`gitee.com/ai_agent/bookshop`（多 Agent 图书推荐与阅读规划系统）
> 评估日期：2026-12-27
> 评估方式：真实环境下载、安装、启动、回归测试、源码与架构审计
> 评估环境：Windows 10 19045 / Python 3.13 / Node.js + npm 11 / SQLite 离线演示模式

---

## 一、结论先行

**结论：当前版本不是生产级系统，可定位为「功能完整、安全修复较扎实的教学/演示/内部原型（Demo / PoC / Internal Tool）」，距离可对外提供服务的生产标准仍有明确差距。**

需要客观区分两件事：

1. **功能与安全基线好于一般的 AI Demo**：作者自带 40 条 P0–P3 缺陷清单（`docs/testing/defects.md`），并逐条修复 + 35/35 回归通过；实测 `npm install` + `npm run build` 成功、前后端同时运行、自带 `scripts_qa_regress.py` 35/35 通过、`smoke_test.py` 66/69 通过（3 条失败是测试夹具用了已废弃的公告类型 `"通知"`，后端校验本身正确）。默认密钥、明文口令、管理员/读者串号、游客会话串号、Markdown XSS、路径穿越、CORS 通配等致命问题**均已真实修复**。
2. **但生产级工程能力（可运维、可观测、可扩容、可测试、可交付）基本空白**：没有容器化、没有 CI/CD、没有自动化单元测试框架、没有结构化日志落盘、没有健康检查/指标/告警、没有数据库迁移工具、没有 Redis 化限流与会话、没有 token 吊销、没有多实例一致性方案。这些不是「小瑕疵」，而是上线必需项。

**一句话定性**：*业务功能与已知安全漏洞处理达到了「可演示/可内测」水平；工程化与运维体系停留在「单机手工作坊」水平，不能直接上生产。*

---

## 二、实测验证记录

| 验证项 | 命令 / 方式 | 结果 |
| --- | --- | --- |
| 源码获取 | `git clone https://gitee.com/ai_agent/bookshop.git` | 成功，单一提交 `d82970e` |
| Python 依赖 | 独立虚拟环境安装 `requirements.txt` | 成功，无版本冲突 |
| 后端启动 | `DB_ENGINE=sqlite` 演示脚本，Uvicorn `:9090` | 成功；首次启动自动建表 + 灌种子 + 构建向量索引约 40s |
| API 文档 | `GET http://127.0.0.1:9090/docs` | HTTP 200 |
| 前端依赖与构建 | `npm install`（87 包）/ `npm run build` | 均成功，构建耗时 2m30s |
| 前端开发服务 | `npm run dev` → `GET http://127.0.0.1:5173` | HTTP 200 |
| 作者回归脚本 | `python docs/testing/scripts_qa_regress.py` | **35/35 通过** |
| 作者冒烟测试 | `python fastapi-app/scripts/smoke_test.py` | **66/69 通过**；3 条失败原因为测试脚本传 `{"type":"通知"}`，而 `/notice/add` 合法枚举为 `公告/功能/活动/运维/系统/维护`，属测试夹具过时 |

---

## 三、评分矩阵

| 维度 | 评级 | 说明 |
| --- | --- | --- |
| 业务功能完整性 | ★★★★☆ | 14 个 API 模块 ~79 个端点，门户 6 页 + 管理端 10 页，推荐/规划/识图/记忆/日志闭环 |
| 架构设计清晰度 | ★★★★☆ | Supervisor→4 Worker→Reviewer 的 LangGraph 状态图，分层清晰，离线降级设计务实 |
| 已知安全问题修复 | ★★★★☆ | 40 条缺陷闭环，默认密钥/明文口令/串号/XSS/限流/CORS/签名媒体链接均已处理 |
| 自动化测试 | ★★☆☆☆ | 只有临时 QA 回归脚本与冒烟脚本，无 pytest 单元/集成测试、无覆盖率、无 CI |
| 可运维性 | ★☆☆☆☆ | 无 Dockerfile、无 Compose、无 Nginx 配置、无迁移工具、无健康检查端点 |
| 可观测性 | ★☆☆☆☆ | `logging.basicConfig` 输出到 stdout，无结构化日志、无链路指标落盘、无告警 |
| 多实例 / 高可用 | ★☆☆☆☆ | InMemorySaver + 进程内限流 + 本地向量库 + 本地文件目录，单实例绑定 |
| 交付与文档 | ★★★☆☆ | README 详尽、自带缺陷与测试用例文档；缺部署手册、架构决策文档、生产整改清单 |

---

## 四、生产阻断项（Release Blockers）

以下项目**任意一项**在对外服务前必须解决：

### B1 无容器化与标准化交付物
- 缺失 `Dockerfile`、`docker-compose.yml`、`.dockerignore`、Nginx/反代配置、systemd/Supervisor 模板。
- 现状是「在开发者本机手工装 Python 3.13 + 87 个 npm 包 + MySQL」，不可复现、不可回滚。

### B2 无自动化测试体系与 CI 门禁
- `git ls-files` 中没有任何 `test_*.py`、`pytest.ini`、`pyproject.toml`、`.github/workflows/`。
- 现有 `scripts_qa_regress.py` 依赖已运行的 SQLite 服务并会写库，不适合作为 PR 门禁。
- `smoke_test.py` 存在过时夹具导致 3 条失败。

### B3 多实例状态不共享
- `agent/memory.py`：`InMemorySaver` 短期记忆仅进程内有效，重启即丢；`chat_message`/`memory_record` 落库弥补了部分，但 LangGraph checkpoint 仍绑定单进程。
- `common/ratelimit.py`：登录失败计数存于进程内 `_buckets`，代码注释已承认「多实例应换 Redis」。
- `agent/vectorstore.py`：Chroma 默认本地持久化目录 `data/chroma`，多副本无法共享写入；`VECTOR_BACKEND=json` 更是单文件 JSON。
- `settings.UPLOAD_DIR`：上传图片落本地磁盘，多实例间不共享，且没有对象存储方案。
- `APP_SECRET_KEY` 若不固定，多个实例互不认账（代码已告警）。

### B4 无 Token 吊销 / 登出机制
- `common/security.py` 的 HMAC Token 自签发后 7 天有效，**全仓库无 logout / revoke / blacklist**。
- 后果：管理员改密、账号停用、密钥泄露后，无法立即让已签发的 token 失效（停用读者只在 `current_user` 查库时拦一次，管理员口令修改不校验 token 版本）。

### B5 无可观测性与告警
- `main.py` 仅 `logging.basicConfig(level=INFO)`，无 JSON 结构化日志、无日志轮转、无请求 ID。
- 有 `agent_run_log` 表和 `/agentops` 端点可做运营分析，但缺 Prometheus metrics、健康检查 `/healthz`（就绪/存活）、LLM 超时/失败率告警。

### B6 数据库变更管理缺失
- MySQL 模式 `DB_AUTO_INIT=0`，需手工导入 `recommendation_system.sql`（仓库根目录）；没有 Alembic / 版本化 migration，后续 schema 演进无升级路径。
- SQLite 演示模式 `DB_AUTO_INIT=1` 自动建表灌种子，仅用于演示，禁止用于生产。

### B7 API 契约与输入校验不强
- 大量端点签名为 `body: dict`，手工 `body.get(...)` 取值，缺少 Pydantic 请求模型；虽有 `common/exception.py` 收口 400，但维护成本与漏检风险高。
- `X-Visitor-Id` 由客户端自行生成，仅做字符白名单校验，可被任意伪造用于绕过游客隔离（演示可接受，生产需服务端签发访客凭证）。

### B8 外部依赖与资源风险
- 大模型调用 `LLM_TIMEOUT=60`，单次 `/chat/ask` 可串行调度多个 Worker，P99 延迟不可控；`agent/llm.py` 有 60s+5s 超时保护但缺全局请求预算/熔断/降级到队列。
- 封面抓取 `COVER_SOURCES` 默认开启联网抓取豆瓣/Google 等，受目标站点限流与合规约束，生产应默认关闭或异步化。
- `requirements.txt` 未锁定精确版本（部分是 `>=` 或宽范围），不同时间安装可能得到不同依赖图。

---

## 五、已经做得好的地方（值得保留）

1. **离线降级设计**：无 LLM Key 时自动降级规则引擎 + 本地向量检索，系统仍可用，适合演示与教学。
2. **安全修复闭环**：`docs/testing/defects.md` 记录 40 条缺陷及修复证据，代码里以 `DEF-xxx` 注释标明修复意图，可追溯性强。
3. **身份隔离修正**：`require_reader` 明确拒绝 admin token 访问读者数据（`common/deps.py`），token 载荷含 role，避免 admin/reader 自增 ID 串号。
4. **认证基线**：pbkdf2_sha256（120000 次迭代）+ HMAC token + 登录失败限流 + CORS 白名单 + 媒体签名链接，明显高于同类 Demo。
5. **架构表达清晰**：LangGraph 图结构、Agent trace、运行日志表 `agent_run_log`、Prompt 模板表、LLM 配置表，便于二次开发。
6. **前端完成度高**：Vue 3 + Element Plus，16 页，路由守卫、权限分流、ECharts 图表齐全。

---

## 六、整改路线（建议分三阶段）

| 阶段 | 目标 | 关键动作 | 验收标准 |
| --- | --- | --- | --- |
| P0 上线前必备 | 可交付、可运维 | Docker + Compose + Nginx；固定 `APP_SECRET_KEY`；`/healthz`；结构化日志；Alembic 迁移；pytest 核心用例 + GitHub Actions；修复 `smoke_test.py` 3 条夹具 | CI 全绿；一条命令起全栈；镜像可重复构建 |
| P1 单实例加固 | 安全与稳定性达标 | Token 吊销表/黑名单 + 登出接口；请求级 Pydantic 模型；服务端签发访客 ID；全局请求超时预算 + LLM 熔断；上传改对象存储；关闭默认联网抓封面 | 安全评审通过；压测 P95 达标 |
| P2 多实例演进 | 可水平扩容 | Redis 化限流与 token 黑名单；Redis/LangGraph 持久化 checkpointer；向量库切 Chroma Server/Qdrant/Milvus；文件切 S3/OSS；拆分 LLM 推理为独立服务 | 双实例滚动发布无会话丢失 |

---

## 七、适用性建议

| 场景 | 是否推荐 | 理由 |
| --- | --- | --- |
| 教学 / 技术分享 / 文章配套复现 | ✅ 强烈推荐 | 离线可跑、架构完整、缺陷与修复记录本身就是好教材 |
| 内部工具 / 小团队试用（≤20 人） | ⚠️ 可用，需加固 | 固定密钥 + 容器化 + 定时备份后可内测，注意 LLM 成本 |
| 对外 SaaS / 生产核心链路 | ❌ 不推荐直接上线 | 按第六节 P0+P1 整改并通过压测、安全评审后再评估 |
| 高可用 / 多租户商业化 | ❌ 需重构状态层 | 记忆、限流、向量库、文件存储均需外部化 |

---

## 八、自检声明

- 本报告所列结论均基于实际下载运行与源码核查，未采信文章宣传口径。
- 已实际验证：后端启动、`/docs`、前端构建与启动、35/35 回归、66/69 冒烟。
- 已明确区分「测试夹具过时」与「后端校验缺陷」，未将 3 条冒烟失败误判为后端 bug。
