# 多 Agent 图书推荐与阅读规划系统

基于 **FastAPI + LangChain + LangGraph** 的图书推荐系统：用 Supervisor 总调度编排 4 个专家 Agent
（画像分析、检索推荐、阅读规划、多模态识图），为读者提供智能推荐、AI 对话助手、拍照搜书与自动生成的阅读计划；
配套 **Vue3 管理端**与**读者门户端**。

> **最大特点：完全离线可用。**
> 未配置大模型 Key 时，全系统自动降级为「本地规则引擎 + 本地向量检索」，接口照常返回有意义的结果，
> 不会因为缺 Key 而不可用。零依赖跑通全流程：`SQLite + 规则引擎`，一条 `run_demo.ps1` 即可启动。

---

> **生产就绪度结论（最新，2026-12-28）**：已通过真实 MySQL 8 容器、真实 LLM、自签 TLS、备份恢复与故障注入实测，达到**单机可运维生产基线**；**尚未达到对外 SaaS / 高并发 / 高可用生产级**，8 项未完成或未达标项（U1–U8，含性能 ~4 RPS、单实例不可扩容、公网证书/安全评审）显式标记于 [`docs/PRODUCTION_STATUS.md`](docs/PRODUCTION_STATUS.md)。
> 历史初始评估见 [`docs/PRODUCTION_ASSESSMENT.md`](docs/PRODUCTION_ASSESSMENT.md)；部署步骤见 [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md)；
> 架构梳理见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)；整改路线见 [`docs/REMEDIATION_PLAN.md`](docs/REMEDIATION_PLAN.md)。

---

## 一、技术栈

| 层 | 技术 |
| --- | --- |
| 后端框架 | FastAPI 0.135 + Uvicorn |
| ORM / 数据库 | Tortoise ORM 1.1.9 + MySQL（aiomysql），可切 SQLite |
| Agent 编排 | LangGraph 1.2（StateGraph + InMemorySaver）+ LangChain 1.3 Tools |
| 大模型 | LangChain-OpenAI 协议，兼容 OpenAI / DeepSeek / 通义千问 / 智谱 / Moonshot / Ollama |
| 向量检索 | **Chroma 持久化向量库**（默认，cosine 距离）+ 自研轻量库（numpy 余弦相似度 + JSON 持久化）离线降级 |
| 图像处理 | Pillow（封面生成、识图降级分析） |
| 前端 | Vue 3 + Vite 6 + Element Plus 2 + ECharts 5 |
| 认证 / 安全 | pbkdf2_sha256 口令摘要（管理员与读者统一）+ HMAC Token（Header `token`）；登录失败限流、CORS 白名单、媒体链接 HMAC 签名 |

---

## 二、系统架构

```
                        ┌──────────────── Vue 3 前端 ────────────────┐
                        │  门户端 6 页        管理端 10 页            │
                        │  Hall/Assistant     Dashboard/Books/...    │
                        │  Shelf/Plans        AgentLogs/Prompts/...  │
                        │  Camera/Profile     LlmConfig/Files        │
                        └───────────┬───────────────────┬────────────┘
                                    │  axios（Header token）
                                    ▼
                    FastAPI  ·  14 个路由模块（自动扫描注册）
        auth / user / book / shelf / recommend / plan / chat /
        multimodal / notice / files / agentops / llm / prompt / dashboard
                                    │
                                    ▼
              common/deps.py  ──  解析 Token → 当前用户（游客 user_id=None）
                                    │
                                    ▼
      ┌─────────────────  agent/graph.py : run_agent()  ─────────────────┐
      │                                                                  │
      │                    ┌──────────────┐                             │
      │        ───────►    │  Supervisor  │  ──► FINISH                 │
      │                    └──────┬───────┘                             │
      │        意图路由（LLM 结构化输出 / 关键词规则）                   │
      │   ┌───────────┬───────────┼────────────┬──────────────┐         │
      │   ▼           ▼           ▼            ▼              │         │
      │ Profile    Retriever    Planner   Multimodal           │         │
      │ 画像分析    检索推荐     阅读规划    多模态识图           │         │
      │   │           │           │            │              │         │
      │   └───────────┴─────┬─────┴────────────┘              │         │
      │                     ▼                                  │         │
      │                 Reviewer  ─────────────────────────────┘         │
      │              汇总 answer / recommendations / plan                │
      └───────────────────────────┬──────────────────────────────────────┘
                                  ▼
      Tools（9 个 LangChain Tools）      ┌──────────────┐
      读写数据库 / 向量库 / 联网兜底  ──► │  MySQL / SQLite │
                                  └────► │  vector_store.json │
                                         └──────────────┘
      落库：chat_message（对话）· agent_run_log（节点轨迹）· memory_record（长期记忆）
```

### 一次 AI 提问的完整链路

以门户端 `POST /chat/ask` 为例（带图的「拍照搜书」同理）：

1. 前端带上 `token` 请求 → `common/deps.py` 解析出当前用户（游客则 `user_id` 为空）
2. `agent/graph.py:run_agent()` 组装 `AgentState`，拼上最近 6 条历史对话，
   以 `thread_id = user:{id}:{session}` 启动图
3. Supervisor 判定意图并依次调度 Worker（每个节点最多执行一次，最多 6 轮）
4. 各 Worker 通过 Tools 读写数据库 / 向量库，必要时调用大模型；任何环节失败都回落到本地规则实现
5. Reviewer 汇总产出 `answer` + `recommendations` + `plan`
6. 结果落库：对话写 `chat_message`、轨迹写 `agent_run_log`、洞察写 `memory_record`
7. 返回 `{answer, recommendations, plan, trace, intent}`，前端渲染 Markdown 与图书卡片

---

## 三、核心功能

### 读者用户端

| 功能 | 页面 | 说明 |
| --- | --- | --- |
| AI 推荐助手 | `front/Assistant.vue` | 多轮对话，Markdown 渲染，一次提问触发一次完整 Agent 协作；支持多会话、贴图 |
| 图书大厅 | `front/Hall.vue` | 分页检索、分类筛选、排序（评分/热度/最新）、图书详情、评分与短评 |
| 智能检索 | `front/Hall.vue` | 自然语言提问走 RAG 语义检索，返回带推荐理由的书单 |
| 我的书架 | `front/Shelf.vue` | 想读/在读/已读 三态 + 评分 + 进度 + 短评，并据此产出个性化推荐 |
| 阅读计划 | `front/Plans.vue` | 说一句「两周读完这 3 本书」自动生成逐日计划，支持每日打卡与进度 |
| 拍照搜书 | `front/Camera.vue` | 上传图书照片 → 视觉模型识别书名/作者 → 回查书库并推荐 |
| 我的画像 | `front/Profile.vue` | 查看阅读偏好、记忆条目（可删除）、个人数据统计 |

### 管理端

| 功能 | 页面 | 说明 |
| --- | --- | --- |
| 运营大屏 | `manager/Dashboard.vue` | KPI 卡片 + 分类/书架/计划分布 + 近 7 天对话趋势 + 热门 TOP8 + Agent 节点统计 |
| 图书管理 | `manager/Books.vue` | 图书 CRUD、向量索引重建、批量抓取网络真实封面（带进度轮询） |
| 读者管理 | `manager/Readers.vue` | 用户 CRUD、启停、批量删除（级联清理书架/计划/会话/记忆）、头像上传 |
| 管理员管理 | `manager/Admins.vue` | `sys_admin` 表 CRUD |
| 系统公告 | `manager/Notices.vue` | 公告分页维护、置顶、批量删除 |
| Agent 日志 | `manager/AgentLogs.vue` | 运行日志筛选、输入输出 JSON 展开、单次提问链路回放 |
| 节点统计 | `manager/AgentStats.vue` | 节点调用次数/耗时/成功率、引擎状态、工具分组、最近异常 |
| AI 模型配置 | `manager/LlmConfig.vue` | 6 家服务商预设、连接测试、保存后热生效、一键清空 Key 转离线 |
| Prompt 模板 | `manager/Prompts.vue` | 6 个 Prompt 模块在线编辑与启停（DB > 内置默认） |
| 文件与索引 | `manager/Files.vue` | 上传/封面/图片目录统计、向量库状态、封面抓取进度、上传测试 |

---

## 四、目录结构

```
bookshop/
├─ fastapi-app/                  # 后端
│  ├─ main.py                    # 启动入口、CORS、路由自动扫描、预热与后台任务
│  ├─ settings.py                # 全部配置（环境变量 / 同目录 .env，模板见 .env.example）
│  ├─ models.py                  # 12 个数据模型
│  ├─ bootstrap.py               # SQLite 演示库自动建表 + 灌种子
│  ├─ seed_data.py               # 种子数据（30+ 本图书、读者、书架、公告、Prompt…）
│  ├─ run_demo.ps1               # 零依赖演示启动脚本（SQLite + 离线）
│  ├─ api/                       # 14 个路由模块（启动时自动扫描注册）
│  ├─ agent/                     # LangGraph 编排层
│  │  ├─ graph.py                # 状态图：Supervisor 分发 + Worker 回环
│  │  ├─ nodes/                  # supervisor / profile / retriever / planner / multimodal / reviewer
│  │  ├─ tools.py                # 9 个 LangChain Tools（按 Agent 分组）
│  │  ├─ llm.py                  # 模型入口 + 配置热加载
│  │  ├─ embedding.py            # 双路 Embedding（OpenAI / n-gram 哈希）
│  │  ├─ vectorstore.py          # 轻量向量库（numpy + JSON）
│  │  ├─ memory.py               # 短期/长期记忆
│  │  ├─ multimodal.py           # 视觉识图
│  │  ├─ prompts.py              # Prompt 中心（DB > 内置默认）
│  │  ├─ parser.py               # 自然语言解析（N周/N天/N本/N分钟）
│  │  └─ tracing.py              # agent_run_log 轨迹与摘要
│  ├─ common/                    # 统一响应、异常、鉴权依赖、口令摘要/签名、限流、封面生成与抓取
│  ├─ scripts/                   # smoke_test.py / dump_api.py / gen_sql.py / apply_config.py
│  ├─ sql/book_system.sql        # 建表 + 种子数据
│  ├─ files/                     # 上传图、真实封面、本地生成封面
│  └─ data/                      # Chroma/JSON 向量库、封面抓取缓存、SQLite 演示库（运行时生成，已 gitignore）
├─ vue/                          # 前端
│  ├─ src/views/manager/         # 管理端 10 个页面
│  ├─ src/views/front/           # 门户端 6 个页面
│  ├─ src/layouts/               # ManagerLayout / FrontLayout
│  ├─ src/components/            # BookCard / BookDrawer / ChartBox / EngineBadge / MarkdownView / TraceSteps
│  ├─ src/api/index.js           # 接口封装（14 个分组）
│  ├─ src/router/index.js        # 路由 + 登录/角色守卫
│  └─ src/utils/                 # request.js（axios 封装、响应体解包、统一错误提示）
│                                # auth.js（token / 角色 / 访客 ID）rules.js（后端下发的校验规则）
│                                # pending.js（进度 + 已用时长 + 取消）format.js
├─ docs/screenshots/             # 端到端验收截图
├─ docs/testing/                 # 测试用例、缺陷清单（40 条）与回归/取证脚本
└─ recommendation_system.sql     # 管理员表（仓库根，与 fastapi-app/ 同级）
```

---

## 五、快速开始

### 1. 环境要求

- Python 3.10+（建议 3.11）
- Node.js 18+
- MySQL 5.7+/8.0（或直接改用 SQLite，见「零依赖演示」）

### 2. 数据库初始化（MySQL）

```sql
CREATE DATABASE recommendation_system DEFAULT CHARSET utf8mb4;
```

按顺序导入：

| 顺序 | 文件 | 内容 |
| --- | --- | --- |
| ① | `recommendation_system.sql`（仓库根） | 仅 `sys_admin` 管理员表 |
| ② | `fastapi-app/sql/book_system.sql` | 其余全部表 + 种子数据（30+ 本图书、2 位读者、书架记录、公告、模型配置、6 个 Prompt 模板） |

> ⚠️ **启动不会自动建表**（`register_tortoise` 未开 `generate_schemas`），必须先手工导入。
> 唯一例外是 SQLite 演示模式：`DB_AUTO_INIT=1` 时由 `bootstrap.py` 自动建表灌种子。

### 3. 配置环境变量

后端通过 python-dotenv 自动加载 `fastapi-app/.env`（已存在的真实环境变量优先于此文件）。仓库只提交模板，不含真实密钥：

```bash
cd fastapi-app
cp .env.example .env      # Windows PowerShell：Copy-Item .env.example .env
# 编辑 .env：填入 LLM_API_KEY 等；无 Key 则留空，系统自动降级为本地规则引擎
```

> `.env` 已被 `.gitignore` 排除（含 API Key、数据库口令），**切勿提交**；只维护 `.env.example` 模板。
> 若只想零依赖试跑，可跳过本步直接用上方的 `run_demo.ps1`。

### 4. 启动后端

```bash
cd fastapi-app
pip install -r requirements.txt
python main.py
```

- 服务：<http://127.0.0.1:9090>
- 接口文档：<http://127.0.0.1:9090/docs>（Swagger）、`/redoc`

启动时会做五件事：创建上传目录 → 将存量明文/旧格式口令迁移为 pbkdf2 摘要 → 热加载 LLM 配置 → 向量库为空则自动重建索引 → 后台异步补齐缺失的网络封面。

> 若 `APP_SECRET_KEY` 未配置（或仍是仓库里的示例值），进程会随机生成一把临时密钥并在日志里告警：
> 重启即失效、多实例互不认账，仅适合本地演示，部署必须显式配置（见「安全与鉴权」）。

**零依赖演示（无 MySQL、无大模型 Key）：**

```powershell
cd fastapi-app
powershell -ExecutionPolicy Bypass -File run_demo.ps1
```

等价于设置：

```bash
DB_ENGINE=tortoise.backends.sqlite
DB_NAME=data/demo.sqlite3
COVER_SOURCES=none
python main.py
```

### 5. 启动前端

```bash
cd vue
npm install
npm run dev        # http://localhost:5173
```

构建与预览：`npm run build` / `npm run preview`。

### 6. 默认账号

| 角色 | 账号 | 密码 |
| --- | --- | --- |
| 管理员 | `admin` | `admin` |
| 读者 | `reader` / `alice` | `123456` |

> 库内统一存 pbkdf2_sha256 摘要（包含管理员），上面的明文只是演示入口，**首次登录后请立即改掉**。
> 登录失败按「来源 IP + 账号」计数，窗口内达 `LOGIN_FAIL_LIMIT` 次即锁定（返回 `code=429`）。

登录后按 `role` 自动跳转管理端或门户端。未登录也可浏览「图书大厅」「AI 推荐助手」：游客无画像加权，
会话按前端 `X-Visitor-Id`（localStorage 里的随机 uuid）隔离，彼此看不到对方的对话内容。

---

## 六、配置说明

配置走环境变量或同目录 `fastapi-app/.env`（由 python-dotenv 加载，模板见 `.env.example`），默认值见 `fastapi-app/settings.py`。优先级：`llm_config` 表（管理端显式覆盖）> 真实环境变量 > `.env`。

### 数据库

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DB_ENGINE` | `tortoise.backends.mysql` | 演示可改 `tortoise.backends.sqlite` |
| `DB_HOST` / `DB_PORT` | `localhost` / `3306` | |
| `DB_NAME` | `recommendation_system` | SQLite 时改 `data/demo.sqlite3` |
| `DB_USER` / `DB_PASSWORD` | `root` / `root` | |
| `DB_AUTO_INIT` | SQLite 时 `1`，MySQL 时 `0` | 1 = 启动自动建表 + 灌种子 |

### 大模型（不配即用规则引擎）

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `LLM_API_KEY` | 空 | 为空则全局降级为本地规则引擎 |
| `LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 协议，兼容各家 |
| `LLM_CHAT_MODEL` | `deepseek-chat` | |
| `LLM_VISION_MODEL` | 空 | 识图模型（如 `qwen-vl-max`），留空则识图走 PIL |
| `LLM_EMBED_MODEL` | `text-embedding-3-small` | 留空则用本地 n-gram 哈希向量 |
| `LLM_TEMPERATURE` / `LLM_TIMEOUT` | `0.7` / `60` | |

也可在管理端「AI 模型配置」页可视化配置并一键测试连接，保存后热生效（写入 `llm_config` 表，无需重启）。

### 其他

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `SERVER_HOST` | `http://127.0.0.1:9090` | 拼接封面/图片外链，**部署时务必改成真实地址** |
| `SERVER_HOST_BIND` | `127.0.0.1` | uvicorn 监听地址，容器内需改 `0.0.0.0` |
| `SERVER_PORT` | `9090` | |
| `VECTOR_BACKEND` | `chroma` | `chroma`（默认）或 `json`（自研轻量库）；Chroma 不可用时自动回落 json |
| `CHROMA_DIR` / `CHROMA_COLLECTION` | `data/chroma` / `books` | Chroma 持久化目录与集合名 |
| `VECTOR_STORE_PATH` | `data/vector_store.json` | json 后端持久化路径 |
| `EMBED_DIM` | `4096` | 嵌入维度，需与所选 `LLM_EMBED_MODEL` 输出一致（本地 n-gram 降级向量也用同一维度）；如 text-embedding-3-small=1536 |
| `RETRIEVE_TOP_K` | `6` | 语义召回条数 |
| `CF_MIN_RATING` / `CF_MIN_SIMILAR_USERS` | `4.0` / `1` | 协同过滤阈值 |
| `RECOMMEND_MIN_LOCAL` | `3` | 本地结果少于该值触发联网兜底 |
| `UPLOAD_DIR` / `MAX_IMAGE_MB` | `files` / `8` | |
| `COVER_SOURCES` | `douban,openlibrary-isbn,openlibrary-search,google` | 设为 `none` 可完全关闭联网抓封面 |
| `COVER_FETCH_LIMIT` | `200` | 启动自动补齐上限 |
| `COVER_FETCH_CONCURRENCY` / `COVER_FETCH_INTERVAL` | `3` / `0.2` | 并发与每本间隔 |
| `APP_SECRET_KEY` | 无可用默认值 | 命中占位黑名单（含仓库示例值）则改用随机临时密钥并告警；**生产必须显式配置 ≥ 32 位随机串** |
| `TOKEN_TTL_DAYS` | `7` | Token 有效期 |
| `PBKDF2_ITERATIONS` | `120000` | |
| `MIN_USERNAME_LEN` / `MIN_PASSWORD_LEN` | `3` / `6` | 注册与改密的强度下限，随 `/settings` 下发前端 |
| `ALLOW_LEGACY_PLAINTEXT_LOGIN` | `0` | 应急回滚开关：1 = 仍接受未加前缀的明文口令摘要 |
| `LOGIN_FAIL_LIMIT` / `LOGIN_FAIL_WINDOW_SEC` / `LOGIN_FAIL_LOCK_SEC` | `5` / `300` / `600` | 登录失败限流：窗口内同一「来源 IP + 账号」达上限即锁定 |
| `ALLOWED_ORIGINS` | 本地 5173/4173 四个源 | CORS 白名单，逗号分隔；通配 `*` 会被剔除 |
| `MEDIA_URL_TTL_SEC` | `604800` | 上传图片签名链接的有效期（秒），默认 7 天 |
| `AGENT_MAX_ROUNDS` / `AGENT_HISTORY_ROUNDS` | `6` / `6` | 图最大轮数 / 拼接历史条数 |
| `AGENT_ENABLE_LLM_RERANK` | `1` | 有 Key 时启用 LLM 二次重排 |
| `PLAN_PAGES_PER_MINUTE` | `1.0` | 约 1 页/分钟 |
| `PLAN_MAX_DAYS` / `PLAN_MIN_DAYS` | `60` / `1` | 天数 clamp |
| `PLAN_MAX_BOOKS` | `3` | 单个计划聚焦书目上限 |
| `PLAN_DEFAULT_DAILY_MINUTES` | `40` | 未指定每日时长时的默认值 |

前端通过 `vue/.env.development` 的 `VITE_BASE_URL` 直连后端（`vite.config.js` 未配 proxy）。后端 CORS 已改为
`ALLOWED_ORIGINS` 白名单且不回显凭据，**换域名/换端口部署时要记得把前端源加进白名单**，否则会被浏览器拦下。

---

## 七、Agent 架构

| 节点 | 职责 | 离线（规则引擎）行为 |
| --- | --- | --- |
| Supervisor | 解析意图，决定下一个节点或 `FINISH` | 关键词规则路由（有图→识图；提到计划→规划…） |
| ProfileAgent | 从书架统计推断偏好分类/标签，画像自进化（`profile_version` 自增） | `Counter` 统计 top 分类/标签 + 均分 |
| RetrieverAgent | 语义召回 + 协同过滤 + 联网兜底 + 个性化加权重排 | 四路混合打分，权重上限 1.5 |
| PlannerAgent | 解析「N周/N天/N分钟/N本」，按 ~1 页/分钟 切分逐日任务 | 规则排期，聚焦 ≤3 本，天数 clamp [1,60] |
| MultimodalAgent | 识图 → 转文本 query → 检索（拍照搜书） | PIL 分析尺寸与主色，生成弱标签 |
| Reviewer | 汇总各节点输出，拼装最终回答 | 模板拼装 |

**记忆体系**

- 短期 = LangGraph `InMemorySaver` + `chat_message` 落盘
- 长期 = `memory_record` 跨会话记忆（带 `weight`），并由 LLM 把多轮对话压成 `INSIGHT`

**可观测**

每次节点执行写入 `agent_run_log`（`node` / `intent` / 输入输出 / `tool_calls` / 耗时），管理端「Agent 日志」「节点统计」可查。

**9 个 LangChain Tools**（`agent/tools.py`，`TOOL_GROUPS` 按 Agent 分组，`tools_for(node)` 取用）

| 分组 | Tools |
| --- | --- |
| profile | `query_user_shelf`、`query_user_preferences` |
| retriever | `vector_search_books`、`db_search_books`、`collaborative_filter`、`web_search_books` |
| planner | `build_daily_tasks`、`save_reading_plan` |
| multimodal | `recognize_book_image` |

---

## 八、RAG 与推荐

- **向量库**：默认 **Chroma** 持久化后端（cosine 距离，目录 `CHROMA_DIR`）；Chroma 不可用时回落自研轻量库（numpy 余弦相似度 + `data/vector_store.json`）；两种后端对外接口一致，由 `VECTOR_BACKEND` 切换；
  一本书 = 一个文档（标题 + 作者 + 分类 + 标签 + 简介）
- **Embedding 双路**：有 Key 用 OpenAI Embeddings；无 Key 降级为字符 n-gram（uni + bi）稳定哈希 + L2 归一化，维度由 `EMBED_DIM` 控制（默认 4096）
- **推荐策略**：
  1. 语义召回（`RETRIEVE_TOP_K`）
  2. User-Based 协同过滤（杰卡德相似度，取相似用户 ≥4 分且本人未读的书）
  3. 本地不足 `RECOMMEND_MIN_LOCAL` 本时联网查 OpenLibrary 兜底
  4. 按偏好分类/标签/难度/评分加权（权重上限 1.5）
  5. 可选 LLM 二次重排 + 理由润色

---

## 九、API 一览

统一响应体：`{"code":"200","msg":"请求成功","data":...}`；业务异常同样返回 HTTP 200，靠 `code` 判断
（未鉴权 401、无权限 403、参数不合法 400、限流 429）。鉴权 token 放 Header `token`，游客会话隔离键放 Header `X-Visitor-Id`。下表只列主要接口，完整清单以 `/docs` 为准。

| 模块 | 主要接口 |
| --- | --- |
| 认证 | `POST /login`、`POST /register`、`PUT /updatePassword`（登录带失败限流，改密走统一强度策略） |
| 用户 | `/user/register` `/user/login` `/user/info` `/user/profile` `/user/password` `/user/selectPage` `/user/add` `/user/update` `/user/status/{id}` `/user/delete/{id}` `/user/deleteBatch` `/user/memory` `/user/memory/{id}` `/user/stat` |
| 管理员维护 | `/user/admin/selectPage` `/user/admin/add` `/user/admin/update` `/user/admin/delete/{id}`（仅 `require_admin`） |
| 图书 | `/book/selectPage` `/book/hot` `/book/categories` `/book/selectById/{id}` `/book/add` `/book/update` `/book/delete/{id}` `/book/reindex` `/book/vector/stats` `/book/cover/fetch/{id}` `/book/cover/fetchAll` `/book/cover/status` |
| 书架 | `/shelf/save` `/shelf/list` `/shelf/delete/{id}`（均需 `require_reader`，关键词过滤与分页同口径） |
| 推荐 | `/recommend/ask`（一次性）、`/recommend/personal`（个性化） |
| 计划 | `/plan/generate` `/plan/list` `/plan/detail/{id}` `/plan/checkin/{id}` `/plan/delete/{id}` |
| 对话 | `/chat/ask` `/chat/history` `/chat/sessions` `/chat/clear`；`/chat/trend`（仅 `require_admin`） |
| 多模态 | `/multimodal/upload` `/multimodal/recognize` `/multimodal/search` |
| 公告 | `/notice/selectAll` `/notice/selectPage` `/notice/add` `/notice/update` `/notice/delete/{id}` `/notice/delete/batch` |
| 文件 | `/files/upload` `/files/download/{filename}` `/files/cover/{book_id}` `/files/dirs`（管理员）；`/files/image/{tail}` 需带 `exp` + `sig` 签名参数 |
| 运维 | `/agent/status` `/agent/logs` `/agent/logs/all` `/agent/stats` `/llm/config` `/llm/test` `/llm/status` `/prompt/list` `/prompt/save` `/prompt/toggle`（运维类接口已全部挂鉴权） |
| 大屏 | `/dashboard/overview` |
| 系统 | `/health` `/settings` |

---

## 十、离线降级机制

系统不依赖大模型也能跑通全部流程，降级点如下：

| 能力 | 有 Key | 无 Key |
| --- | --- | --- |
| 意图路由 | LLM 结构化输出 | 关键词规则路由 |
| 推荐 | LLM 二次重排 + 理由润色 | 四路混合打分（语义 + 协同过滤 + 联网兜底 + 画像加权） |
| 规划 | ReAct Agent 调工具 | 规则排期（1 页/分钟，≤3 本） |
| 识图 | 视觉大模型返回 JSON | PIL 分析尺寸/主色生成弱标签 |
| Embedding | OpenAI Embeddings | 字符 n-gram 哈希向量（维度取 `EMBED_DIM`，默认 4096） |

可通过 `GET /agent/status` 查看当前引擎状态（`llmEnabled`），前端右上角 `EngineBadge` 会实时显示。

---

## 十一、安全与鉴权

QA 实测暴露 40 条缺陷（P0×3 / P1×11 / P2×22 / P3×4），已全部修复，详情见
[`docs/testing/defects.md`](docs/testing/defects.md)。现行机制：

| 面 | 做法 |
| --- | --- |
| 密钥 | `APP_SECRET_KEY` 不提供可用默认值；命中占位黑名单即改用随机临时密钥，并在启动日志告警 |
| Token | HMAC-SHA256 签名的 `userId.role.exp.nonce`，常量时间比签，过期即拒 |
| 口令 | 管理员与读者统一 pbkdf2_sha256（120k 迭代）；存量明文由 `bootstrap.migrate_plaintext_passwords()` 启动时无损升级；口令强度校验由 `check_password_policy` 统一 |
| 授权 | `require_reader` / `require_login` / `require_admin` / `optional_user_id` 四层依赖；管理员与读者 ID 空间严格隔离，不再互用 |
| 游客 | 会话按 `X-Visitor-Id` 分桶，`/chat/history` 需登录或携合法访客键，不再匿名可读全量 |
| 文件 | 仅 `files/cover/`（算法生成占位图）静态挂载；用户上传图走 `/files/image/{tail}` 校 HMAC 签名 + 时效 |
| 网络 | CORS 白名单 `ALLOWED_ORIGINS`，不再允许凭据与通配并存 |
| 防爆破 | `common/ratelimit.py` 按「来源 IP + 账号」计数锁定（单进程内存，多实例请换 Redis） |
| XSS | `MarkdownView` 先 sanitize 再渲染，标签/属性走白名单 |
| 信息 | 异常统一包装，不透出服务器绝对路径与 Python 异常原文；`/llm/config` 回显的 API Key 已掩码 |

**上线前自检清单**：① 显式配置 ≥ 32 位 `APP_SECRET_KEY`；② 把前端源写进 `ALLOWED_ORIGINS`；
③ 改 `SERVER_HOST` 与 `vue/.env.production` 的 `VITE_BASE_URL`；④ 改掉 `admin/admin` 与演示读者口令；
⑤ 确认 `ALLOW_LEGACY_PLAINTEXT_LOGIN=0`。

---

## 十二、验收结果

| 项 | 方式 | 结果 |
| --- | --- | --- |
| 后端接口 | `python scripts/smoke_test.py` | 实测 66/69 通过；3 条失败为脚本夹具过时（传 `"type":"通知"`，后端合法枚举为 `公告/功能/活动/运维/系统/维护`），非后端缺陷 |
| 前端构建 | `npm run build` | 通过，无 error/warning |
| 端到端 | 浏览器实走 13 步 | 登录跳转、语义检索、图书抽屉、AI 对话出计划、书架切换、计划生成+打卡、画像图表、admin 登录、10 个管理页、图书新增/删除、运行链路抽屉全部正常；请求全 200，无 4xx/5xx、无图片 404、无中文乱码 |
| 页面实测 | 门户 6 页 + 管理端 10 页 + 登录注册页 | 17/17 全部实走，据此产出 40 条缺陷并全部修复 |
| 接口契约 / 越权 | `docs/testing/scripts_qa_api.py`、`scripts_qa_api2.py` | 鉴权矩阵 33 个接口 + 契约/边界/异常 51 条，取证日志与 JSON 已入库 |
| 修复回归 | `docs/testing/scripts_qa_regress.py` | 35 条逐项回归（含离线伪造旧密钥 token 已被 401 拒绝） |

截图见 [`docs/screenshots/`](docs/screenshots)：
`step2_semantic_search.png`、`step3_drawer.png`、`step4_assistant.png`、`step6_plans.png`、`step8_profile.png`、`step12_agent_logs.png`。

> `docs/testing/shots/` 为空：测试环境的 `take_screenshot` 持续返回
> `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`，因此缺陷证据改用 DOM 文本 / 结构化 JSON / 网络面板 / SQL 查询结果。

---

## 十三、已知注意事项

1. `vue/.env.production` 的 `VITE_BASE_URL` 生产构建前**必须改成真实域名/IP**，否则外链封面与接口都会失效。
2. `main.py` 未开 `generate_schemas=True`，MySQL 模式下必须先手工导入两个 SQL 文件。
3. 管理员表只在仓库根的 `recommendation_system.sql`，不在 `fastapi-app/sql/` 下。
4. 管理员与读者口令均为 pbkdf2 摘要；`recommendation_system.sql` 里那条 `admin/admin` 是可直接导入的摘要值，
   重新生成请跑 `python scripts/gen_sql.py`（勿手改）。
5. 数据库凭据只由 `settings.py` / 环境变量提供（默认 `root` / `root`）；规格书提到的脚手架代码生成器
   `utils/get_db_info.py` 未包含在本实现中，因此不存在两处口令不一致的问题——换库时只需改一处。
6. 封面抓取依赖豆瓣等公开接口，高频请求可能限流；已内置并发 3、每本间隔 0.2s、失败重试一次，结果缓存在 `data/cover_fetch.json`。离线环境设 `COVER_SOURCES=none`。
7. 前端**未启用图标自动导入**，新增 Element Plus 图标需在 `<script>` 中显式 `import`。
8. 静态挂载只剩 `/files/cover/**`，且注册在 API 路由之后，保证 `/files/upload`、`/files/image/{tail}` 等接口优先匹配。
9. 未配 `APP_SECRET_KEY` 时每次启动随机生成密钥：重启后所有人需重新登录，多实例部署会出现互不认账，**生产必须固定密钥**。
10. 限流计数是单进程内存（`common/ratelimit.py`）；uvicorn 多 worker 或横向扩容时上限会相应放宽，需接 Redis。
11. 签名媒体链接依赖 `APP_SECRET_KEY`，换密钥后旧的 `/files/image/...?sig=` 链接立即失效（页面内图片需重新获取）。
12. 管理员账号不再能代读读者数据（`require_reader` 严格拒 admin）：管理端请看 `/user/selectPage` 系列接口。

---

## 十四、评估与运维文档索引

| 文档 | 内容 |
| --- | --- |
| [`docs/PRODUCTION_ASSESSMENT.md`](docs/PRODUCTION_ASSESSMENT.md) | 生产就绪度评估：实测记录、评分矩阵、8 项生产阻断项、适用性建议 |
| [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) | 部署手册：离线演示、MySQL 单机、Nginx 反代、备份恢复、验证清单 |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | 架构文档：分层、LangGraph 状态图、RAG 链路、鉴权模型、13 张表、ADR |
| [`docs/REMEDIATION_PLAN.md`](docs/REMEDIATION_PLAN.md) | 生产整改计划：P0/P1/P2 分级动作与验收标准 |
| [`docs/testing/defects.md`](docs/testing/defects.md) | 原作者 40 条缺陷清单与修复证据 |
| [`docs/testing/test-cases.md`](docs/testing/test-cases.md) | 原作者测试用例与鉴权矩阵 |

