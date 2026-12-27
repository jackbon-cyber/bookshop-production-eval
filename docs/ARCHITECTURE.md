# 架构文档（Architecture Deep-Dive）

> 说明：本文基于源码实证梳理现有架构，不美化、不臆造未实现能力。
> 配套阅读：[`PRODUCTION_ASSESSMENT.md`](./PRODUCTION_ASSESSMENT.md)、[`DEPLOYMENT_GUIDE.md`](./DEPLOYMENT_GUIDE.md)

---

## 一、总体分层

```
┌──────────────────────────────────────────────────────────────┐
│ Vue 3 前端（vue/）                                           │
│   门户端 6 页：Hall / Assistant / Shelf / Plans / Camera / Profile │
│   管理端 10 页：Dashboard / Books / Readers / Admins / Notices │
│               / AgentLogs / Prompts / LlmConfig / Files / ...  │
│   axios：Header token + X-Visitor-Id                          │
└───────────────────────┬──────────────────────────────────────┘
                        │ HTTP / JSON（CORS 白名单）
┌───────────────────────▼──────────────────────────────────────┐
│ FastAPI 应用层（fastapi-app/）                                │
│   main.py：应用工厂、自动扫描 api/*.py、异常收口、CORS         │
│   14 个路由模块，约 79 个端点                                 │
│   common/deps.py：Token → current_user / require_*           │
│   common/security.py：pbkdf2_sha256 + HMAC Token + 媒体签名   │
└──────────┬───────────────────────────────┬───────────────────┘
           │                               │
┌──────────▼─────────────┐   ┌─────────────▼──────────────────┐
│ Agent 编排层（agent/）  │   │ 持久化层                        │
│  graph.py：LangGraph   │   │  models.py：13 张 Tortoise 表   │
│  nodes/：6 个节点       │   │  MySQL / SQLite                 │
│  tools.py：LangChain   │   │  agent/vectorstore.py：          │
│  llm.py / embedding.py │   │    Chroma 或 Numpy+JSON          │
│  memory.py / tracing.py│   │  files/：上传图片与封面          │
└──────────┬─────────────┘   └─────────────────────────────────┘
           │
   外部依赖：LLM API（OpenAI 协议兼容）/ Embedding API / 封面抓取源
   无 Key 时全部降级到本地规则引擎 + 本地向量库
```

---

## 二、Agent 编排：LangGraph 状态图

源码位置：`fastapi-app/agent/graph.py`

```
START ──► supervisor ──┬──► profile    ──┐
              ▲        ├──► retriever  ──┤
              │        ├──► planner    ──┼──► supervisor ──► reviewer ──► END
              │        └──► multimodal ──┘         │
              └─────────(next / round 控制)─────────┘
```

| 节点 | 文件 | 职责 |
| --- | --- | --- |
| `supervisor` | `agent/nodes/supervisor.py` | 意图识别（LLM 结构化输出 / 关键词规则降级），决定下一个 Worker 或结束 |
| `profile` | `agent/nodes/profile.py` | 分析读者画像与长期记忆 |
| `retriever` | `agent/nodes/retriever.py` | 向量召回 + 协同过滤 + 规则排序生成候选书目 |
| `planner` | `agent/nodes/planner.py` | 按页数/每日分钟数生成阅读计划与任务拆分 |
| `multimodal` | `agent/nodes/multimodal.py` | 图片输入处理（视觉模型 / Pillow 降级） |
| `reviewer` | `agent/nodes/reviewer.py` | 汇总各 Worker 产出，生成最终回答与推荐卡片 |

**状态对象 `AgentState`**（`TypedDict, total=False`）：
`runId, query, userId, sessionId, image, history, intent, next, round, done, profile, candidates, recommendations, plan, imageInfo, answer, trace, errors`

**循环与预算**：`settings.AGENT_MAX_ROUNDS = 6`，`recursion_limit = AGENT_MAX_ROUNDS * 3 + 6`；`run_agent()` 对 `graph.ainvoke` 做异常兜底，失败时切 `_manual_run()` 串行回环，保证接口仍产出结果并把异常记入 `errors`。

**关键架构约束（生产风险）**：
- `checkpointer = InMemorySaver()`：图状态在进程内存中，重启丢失，多实例不共享。落盘的 `chat_message` 与 `memory_record` 承担跨会话记忆，但不等于 LangGraph checkpoint 持久化。
- `thread_id = user:{userId|guest}:{sessionId}`；游客靠前端生成的 `X-Visitor-Id` 分流，服务端只校验格式不签发，存在伪造可能。

---

## 三、RAG 与推荐链路

| 环节 | 实现 | 位置 |
| --- | --- | --- |
| 文本向量化 | 可配置 Embedding 模型（OpenAI 协议）；无 Key 时 N-gram 本地向量 | `agent/embedding.py` |
| 向量存储 | 默认 Chroma 持久化（cosine），可切 `VECTOR_BACKEND=json`（Numpy 余弦 + JSON） | `agent/vectorstore.py` |
| 召回 | 语义向量检索 + 协同过滤（`CF_MIN_RATING` / `CF_MIN_SIMILAR_USERS`）+ 标签匹配 | `agent/nodes/retriever.py`、`agent/tools.py` |
| 重排 | `AGENT_ENABLE_LLM_RERANK=1` 时由 LLM 重排，否则规则排序 | `agent/nodes/retriever.py` |
| 降级 | 无 LLM Key → 规则引擎；向量库不可用 → 本地 JSON 库；LangGraph 失败 → 串行回环 | 多层 `try/except` |

**数据规模**：演示种子 43 本书。当前向量库为单机本地目录，未做分片/分布式部署。

---

## 四、认证与授权模型

| 机制 | 实现 | 位置 |
| --- | --- | --- |
| 口令存储 | `pbkdf2_sha256$iterations$salt$hash`，默认 120000 次迭代；种子明文 `plain:` 首次登录自动升级 | `common/security.py` |
| 令牌 | 自研 HMAC-SHA256 Token：`base64(userId.role.exp.nonce).sig`，Header `token` | `common/security.py` |
| 密钥安全 | 占位密钥黑名单；未配置时随机临时密钥 + 启动告警 | `settings.py` |
| 角色隔离 | `require_reader` 拒绝 admin token；`require_admin` 要求 admin 角色 | `common/deps.py` |
| 登录限流 | 进程内滑动窗口（`IP+账号`），达阈值返回 429 | `common/ratelimit.py` |
| CORS | `ALLOWED_ORIGINS` 白名单精确回显，禁止 `*` | `main.py` |
| 媒体鉴权 | `<img>` 无法带 Header，改用短期 HMAC 签名 URL（默认 7 天） | `common/security.py` |

**明确缺口**：无 `/logout`、无 token 吊销/黑名单、token 内无密码版本号；`X-Visitor-Id` 服务端不签发。

---

## 五、数据模型（13 张表）

源码位置：`fastapi-app/models.py`，对应 `recommendation_system.sql`

| 表名 | 实体 | 用途 |
| --- | --- | --- |
| `sys_admin` | `Admin` | 管理员账号 |
| `app_user` | `User` | 读者账号（与 admin 独立自增序列） |
| `book` | `Book` | 图书元数据 |
| `book_shelf` | `Shelf` | 读者书架（评分、进度、短评） |
| `reading_plan` | `ReadingPlan` | 阅读计划主表 |
| `plan_task` | `PlanTask` | 计划每日任务 |
| `chat_message` | `ChatMessage` | 对话落盘 |
| `agent_run_log` | `AgentRunLog` | Agent 运行轨迹（节点耗时、意图、trace） |
| `memory_record` | `MemoryRecord` | 长期记忆（带权重、语义去重） |
| `sys_notice` | `Notice` | 系统公告（类型枚举 6 种） |
| `llm_config` | `LlmConfig` | 管理端可编辑的 LLM 配置 |
| `prompt_template` | `PromptTemplate` | Prompt 模板 |

---

## 六、接口分组

`main.py` 自动扫描 `api/*.py` 注册路由，共 14 个模块：

| 模块 | 端点数 | 领域 |
| --- | --- | --- |
| `user.py` | 18 | 读者/管理员 CRUD、改密、状态 |
| `book.py` | 12 | 图书查询、详情、向量统计、封面 |
| `notice.py` | 8 | 公告 CRUD + 类型枚举 |
| `chat.py` | 5 | `/ask`、历史、清空、趋势 |
| `files.py` | 5 | 上传与签名媒体访问 |
| `llm.py` | 5 | 配置、连通性测试 |
| `agentops.py` | 4 | 运行日志与指标 |
| `prompt.py` | 4 | Prompt 模板 |
| `auth.py` | 3 | 登录/注册/配置阈值 |
| `multimodal.py` | 3 | 拍照搜书 |
| `shelf.py` | 3 | 书架 |
| `plan.py` | 5 | 阅读计划生成与查询 |
| `recommend.py` | 2 | 推荐 |
| `dashboard.py` | 1 | 运营大屏 |

---

## 七、关键架构决策记录（ADR 摘要）

| 编号 | 决策 | 理由 | 代价 |
| --- | --- | --- | --- |
| ADR-01 | AT 类单机本地事务 + 无分布式事务 | 系统是单库单体，无跨服务写一致性需求；无需引入 Seata | 未来拆微服务时需重新设计一致性 |
| ADR-02 | LangGraph StateGraph 显式编排而非自由 Reflexion | 意图/节点流转可观测、可限制轮次、便于 trace 落库 | 新增意图需改图与 supervisor |
| ADR-03 | Chroma 持久化 + Numpy/JSON 离线降级 | 兼顾 RAG 效果与零依赖演示 | 本地目录不支持多实例共享 |
| ADR-04 | 自研 HMAC Token 而非 JWT/OAuth2 | 免外部依赖、演示简单、role 进签名防串号 | 无标准吊销、无 refresh、无权限细粒度 |
| ADR-05 | 离线规则引擎兜底 | 保证无 Key 也能跑通全部流程 | 规则效果与 LLM 有显著差距 |

---

## 八、扩展点与二次开发指引

1. **新增 Agent 节点**：在 `agent/nodes/` 新增节点函数 → 在 `agent/graph.py` 注册并加入 `WORKERS` → 在 `agent/nodes/supervisor.py` 增加意图路由 → 补 `AgentState` 字段。
2. **新增意图类型**：扩展 `supervisor.py` 中的意图枚举与路由表，避免在主流程堆 `if/elif`。
3. **替换向量库**：实现 `agent/vectorstore.py` 的同等接口，通过 `VECTOR_BACKEND` 切换。
4. **替换大模型**：调整 `llm.py` / `embedding.py` 的 OpenAI 兼容配置即可。
5. **新增 API 模块**：在 `api/` 新增文件，遵循 `router = APIRouter(prefix=..., tags=...)`，`main.py` 自动发现。

---

## 九、架构债务清单

| 债务 | 影响 | 建议解法 |
| --- | --- | --- |
| InMemorySaver / 进程内限流 / 本地向量 / 本地文件 | 无法水平扩容 | Redis + 外部向量服务 + 对象存储 |
| HMAC Token 无吊销 | 安全事件响应慢 | token 黑名单或短 TTL + refresh |
| 大量 `body: dict` | 契约松散、校验成本高 | Pydantic 请求模型 |
| 无 migration 工具 | MySQL schema 演进困难 | Alembic |
| `logging.basicConfig` | 无结构化日志与告警 | JSON Handler + 请求 ID + Prometheus |
| 无单元测试与 CI | 回归靠人工脚本 | pytest + GitHub Actions |
