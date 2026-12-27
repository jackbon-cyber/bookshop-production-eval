# 测试缺陷清单（defects）

> 被测系统：多 Agent 图书推荐与阅读规划系统（`e:\llm\bookshop`）
> 用例来源：[`test-cases.md`](./test-cases.md)
> 执行方式：前端页面浏览器实测（门户 6 页 + 管理端 10 页）→ 接口契约/越权脚本 → 数据库直查交叉验证
> **一~八章为测试阶段产物，当时未修改任何被测代码；每条缺陷下的「🔧 修复」行与第九章为修复阶段产物。**

---

## 一、执行摘要

| 项目 | 内容 |
| --- | --- |
| 测试环境 | Windows 22H2 / 前端 Vite dev `http://localhost:5173` / 后端 `http://127.0.0.1:9090`（uvicorn，SQLite `data/demo.sqlite3`） |
| 测试账号 | admin/admin（角色 admin）、qa_t1/qa123456（id=8，读者）、qa_t2（id=9，读者）、游客（无 token） |
| LLM 配置 | 硅基流动 `zai-org/GLM-5.3`（推理型）+ `Qwen3-VL-8B-Instruct` + `Qwen3-Embedding-8B`(4096 维)，向量库 Chroma 43 docs |
| 页面覆盖 | 门户 6/6、管理端 10/10、登录/注册页 1/1 → **17/17 全部实测** |
| 接口覆盖 | 鉴权矩阵 33 个接口 + 契约/边界/异常 51 条用例 |
| 证据文件 | `qa_api_log.txt`(A~F)、`qa_api_result2.json`(J~O)、`qa_auth_matrix.json`、`scripts_qa_data.py` 输出 |

### 缺陷统计

| 严重程度 | 数量 | 说明 |
| --- | --- | --- |
| P0 致命 | 3 | 身份可伪造、密码明文、跨访客数据泄露 |
| P1 严重 | 11 | 越权/数据污染/功能不可用/安全防护失效 |
| P2 一般 | 22 | 交互逻辑、一致性、校验缺失、信息泄露 |
| P3 建议 | 4 | 死代码、口径统一、可维护性 |
| **合计** | **40** | 其中 P0/P1 已阻断发布 |

> 补充：`DEF-007`（MarkdownView XSS）在本报告初稿完成后补充验证，已取得**脚本实际执行**证据（`window.__xssHit=2`），叠加 `DEF-003` 的游客共享会话传播面，**建议按 P0 处置**，故上表可读作 P0=4 / P1=10。

### 三条最高优先级结论

1. **仓库里那份默认 `APP_SECRET_KEY` 就是线上正在用的密钥**，任何人 checkout 代码即可签发 admin token，整套 RBAC 形同虚设（DEF-001）。
2. **`require_reader` 放行 admin + admin/reader 共用同一自增 ID 空间**，管理员登录后看到并会改写「同 ID 读者」的数据，数据归属已经混乱（DEF-010，实测两条 token 读到完全相同的 8 条书架）。
3. **游客之间共享同一个 `userId=0` 对话桶，且 `/chat/history` 匿名可读**——不需要任何凭证就能拉到别人的完整提问与推荐结果（DEF-003）；配合已确认执行的 XSS（DEF-007），一个游客注入的载荷会送达所有后续打开助手的游客。

---

## 二、P0 致命缺陷

### DEF-001 使用仓库默认密钥签发任意身份 token，可越权为管理员
> 🔧 **修复**：**已修复** — settings.py 把仓库示例值与 `.env.example` 占位值都列入黑名单，命中即改用随机临时密钥并打告警  
> **回归**：回归 DEF-001a/b/c：两把仓库明文密钥离线签的 admin token 均 401，服务端自签 token 正常 200

- **模块**：后端鉴权 / 配置
- **用例**：TC-SEC-02
- **前置**：仅读取仓库内明文配置，不进行任何爆破
- **复现**
  1. `fastapi-app/settings.py:113` → `APP_SECRET_KEY = _env("APP_SECRET_KEY", "bookshop-agent-secret-key-change-me")`；`.env` 实际使用的正是该默认值。
  2. 按 `common/security.py` 的 `create_token` 算法（`base64(userId.role.exp.nonce)` + `HMAC-SHA256(...)[:43]`）离线构造 `userId=1, role=admin` 的 token。
  3. `GET /user/selectPage?pageNum=1&pageSize=10`，Header `token: <伪造值>`。
  4. 再调写接口 `PUT /user/update`。
- **预期**：返回 401（密钥未配置/无效签名一律拒绝），且启动时若使用默认密钥应拒绝启动或告警。
- **实际**：`{"code":"200","msg":"请求成功","data":{"list":[...],"total":7}}`；写接口同样通过鉴权（仅因 ID 不存在返回 404，而非 401）。
- **根因初判**：密钥硬编码 fallback 且未校验生产环境；token 无签名算法版本、无 kid、无失效列表，一旦密钥泄露即全站沦陷。
- **影响面**：所有需鉴权接口（33 个矩阵项全部可绕过）；可增删管理员、重置任意读者密码、导出全部对话与画像。

### DEF-002 管理员密码明文存储，且新增管理员使用弱默认口令 `admin`
> 🔧 **修复**：**已修复** — bootstrap.migrate_plaintext_passwords 启动时把 `明文/plain:` 统一升级为 pbkdf2_sha256；新增管理员必须显式给 ≥6 位口令  
> **回归**：回归 DEF-002a：sys_admin + app_user 非 pbkdf2 行数 = 0；DEF-002b 空口令 → 400「管理员密码至少 6 位」

- **模块**：后端用户 / 管理端-管理员管理
- **用例**：TC-SEC-01、TC-AUTH-04、TC-API-DB-01
- **复现**
  1. 直查 `fastapi-app/data/demo.sqlite3`：`select id, username, length(password), password from sys_admin`。
  2. 管理端 → 管理员管理 → 新增管理员，密码留空提交。
- **预期**：口令一律加盐慢哈希（pbkdf2/bcrypt/argon2）；新建账号强制设置口令或返回一次性随机口令。
- **实际**
  - `sys_admin.password` 为**明文**（admin 长度 5，即 `admin` 本身）；`common/security.py:verify_password` 对非 `pbkdf2_sha256$` 前缀一律走 `raw == stored` 兜底。
  - `api/user.py:admin_add` → `password=body.get("password") or "admin"`，静默创建 `admin/admin`。
  - 对比：`app_user`（读者）为 pbkdf2，说明改造只做了一半。
  - 管理端页面自己已写明「脚手架沿用明文密码存储，生产需改造」。
- **根因初判**：脚手架代码继承，双表双策略未收敛。
- **影响面**：DB 文件/备份/慢查询日志一旦外泄，全部管理员账号直接可用。

### DEF-003 游客共享 `userId=0` 会话桶，`/chat/history` 匿名可读全部对话内容
> 🔧 **修复**：**已修复** — 游客按 `X-Visitor-Id`（crypto.randomUUID）分桶，`_scope()` 拒绝匿名读他人会话；后端不再落到 userId=0 共享桶  
> **回归**：回归 DEF-003：访客 A 读到自己，B 与匿名均读不到（askMs 19s）

- **模块**：后端对话 / AI 推荐助手
- **用例**：TC-SEC-41、TC-SEC-42、TC-SEC-43
- **复现**：不带任何 token 执行 `GET /chat/history?pageNum=1&pageSize=50`、`GET /chat/sessions?limit=3`、`GET /chat/trend?days=7`。
- **预期**：`/chat/history` 必须鉴权并按当前用户隔离；游客会话应使用浏览器侧隔离的匿名 ID。
- **实际**
  - `/chat/history` → `code 200`，返回 8 条他人（游客）对话，含完整提问与推荐结果正文；`/chat/sessions` → `[{"sessionId":"default","count":8,"title":"按我的书架再推荐 5 本"}]`。
  - `api/chat.py:73-74`：`user_id = me.id if me.role == "reader" else None` → `filter(userId=user_id or 0)`，**所有游客与 admin 全部落到 `userId=0` 同一个桶**。
- **根因初判**：以「无 token」代替「匿名身份」，缺少访客标识（如服务端签发的匿名 session id）。
- **影响面**：任一游客的提问（含书名偏好、阅读画像线索）可被任意第三方抓取；配合 DEF-007 形成存储型 XSS 的跨访客传播链。

---

## 三、P1 严重缺陷

### DEF-004 `/agent/logs/all` 未挂鉴权依赖，匿名可拉取完整 Agent 运行链路
> 🔧 **修复**：**已修复** — `/agent/logs/all` 挂 `require_admin` 且 runId 必填  
> **回归**：回归 DEF-004 匿名 401、DEF-004b 管理员按真实 runId 拉到 6 节点全链路

- **模块**：后端可观测 / 管理端-运行日志
- **用例**：TC-SEC-04、TC-SEC-40
- **复现**：`GET /agent/logs/all?runId=3d65106e513440d3`（runId 可从 `agent_run_log` 表或前端日志页取得），无 token。
- **预期**：401 / 403。
- **实际**：`code 200`，返回 **13166 字节**，字段含 `runId / userId / sessionId / intent / totalMs / steps[] / nodes[]`，`steps` 内含每个节点的 `inputs / outputs / toolCalls`（即 Prompt 与模型原始输入输出）。对照：`/agent/logs` 正确返回 `401 需要管理员权限`，说明是**漏加依赖**。
- **根因初判**：`api/agentops.py` 中该路由未声明 `Depends(require_admin)`（其余路由都有）。
- **影响面**：Prompt 资产、用户提问原文、读者 ID 全量外泄。

### DEF-005 `/shelf/list` 的关键词过滤发生在分页之后，总数与列表互相矛盾
> 🔧 **修复**：**已修复** — 关键词过滤下推到 SQL `filter(...).count()` 之后再分页  
> **回归**：回归 DEF-005：total=8/pages=3 与列表一致；DEF-005b 带关键词 total==命中数

- **模块**：后端书架 / 门户-我的书架
- **用例**：TC-API-21、TC-FE-SHELF-03
- **复现**：qa_t1 账号，`GET /shelf/list?pageNum=1&pageSize=10&keyword=三体`，再翻到第 2 页。
- **预期**：`total` 为命中关键词的条数；翻页结果连续；无命中时显示空态且不残留总数。
- **实际**
  - 接口：`total=14`（全量）而当前页 `list` 只保留命中的 1 条；`pageNum=2` 返回 0 行但 `total` 仍 14。
  - 前端：第 1 页表格显示「三体」1 行、分页器却写「共 12 条」；第 2 页显示「书架还是空的，去图书大厅挑几本吧」同时仍显示「共 12 条」。
  - 对照验证：`/book/selectPage?keyword=三体&pageNum=2&pageSize=5` → `total=1, pages=1, list=[]`（先过滤后分页，行为正确）→ 证明书架是实现错误而非框架限制。
- **根因初判**：`api/shelf.py` 先 `query.count()` + `offset().limit()`，再在内存 `for row in rows: if keyword not in title+author: continue`。
- **影响面**：搜索结果的总数、页数、翻页全部失真；用户会以为书架丢失。

### DEF-006 书架评分/进度无范围校验，越界值反向污染图书平均分
> 🔧 **修复**：**已修复（含设计变更）** — 写入口 need_number 直接 400 拒越界；读出口 clamp_float(0,5) 兜底；**取消 `book.rating` 回写**，改为读时把「编辑基线 + 读者均分」按人数加权合成（新增 userRating / userRatingCount 三口径）  
> **回归**：数据修复 scripts_data_fix.py 按 seed_data 恢复 23 本（book#3 51.75→4.4，pages 交叉校验，二次 dry-run 全 0 项）；回归 DEF-006a/b/c

- **模块**：后端书架 / 图书
- **用例**：TC-API-24、TC-API-25、TC-DATA-01
- **复现**：`PUT /shelf/update` body `{"bookId":3,"rating":99,"progress":9999}`（前端 el-rate 上限 5、进度上限 100，此处直接打接口）。
- **预期**：400 拒绝；`book.rating` 为 0~5 分制且不受越界值影响。
- **实际**
  - `code 200`，`book_shelf.rating=99 / progress=9999` 落库。
  - `api/shelf.py` 随后 `avg = (book.rating*count + rating)/(count+1)` 并 `Book.update(rating=avg)` → **《流浪地球》(book id=3) `rating` 被写成 `51.75`**；管理端图书列表评分列显示 `51.8/2780`。
  - DB 核查：`recommendation_system.sql` 种子数据本身无越界值，越界全部来自 QA 写入。
- **根因初判**：`float(body["rating"])` / `int(body["progress"])` 后未做区间校验；图书均分用「滚动平均」而非从 `book_shelf` 聚合，导致一次污染长期残留。
- **影响面**：评分、热度排序、Dashboard 统计、推荐理由中的「评分 x.x」全部失真，且**不可自动恢复**（需重算）。

### DEF-007 `MarkdownView` 的 sanitize 可被绕过，且 `v-html` 直接渲染用户消息（**建议按 P0 处置**）
> 🔧 **修复**：**已修复** — MarkdownView 改白名单 sanitize（标签/属性/URL 协议）+ 用户输入按纯文本渲染，不再 v-html 原始串  
> **回归**：回归 XSS 探针：`<img onerror>` 不再执行，入库前已被清洗；历史 1 条含标签短评已洗

- **模块**：前端组件 / AI 助手 / 图书大厅 / 拍照搜书
- **用例**：TC-SEC-30、TC-SEC-31
- **复现**
  1. `vue/src/components/MarkdownView.vue:17-22` 的清洗仅三步：删 `<script>`、删 ` on*="..."`、删 ` on*='...'`。
  2. 在浏览器内用同一函数跑 7 个 payload（含一个双引号对照组）。
  3. 检查使用方：`Assistant.vue:49`（渲染 **所有** `m.content`，含 role=user）、`Hall.vue:33`、`Camera.vue:80`。
- **预期**：使用成熟库（DOMPurify/marked + sanitize）或改为纯文本渲染；后端对入库内容做 HTML 转义。
- **实际（已确认脚本执行）**
  - 7 个 payload 逐一过一遍该清洗函数，结果 **5 个绕过、2 个被拦**：

    | payload | 是否被清洗 | 说明 |
    | --- | --- | --- |
    | `<img src=x onerror=window.__xssHit=2>` | ❌ 原样保留 | **无引号属性值**，正则要求成对引号 |
    | `` <img src=x onerror=`window.__xssHit=3`> `` | ❌ 原样保留 | 反引号未被覆盖 |
    | `<svg onload=window.__xssHit=6></svg>` | ❌ 原样保留 | 同上 |
    | `<a href="javascript:window.__xssHit=5">go</a>` | ❌ 原样保留 | 伪协议未处理 |
    | `<iframe src="data:text/html,...">` | ❌ 原样保留 | 标签白名单缺失 |
    | `<img src=x onerror="\nwindow.__xssHit=4">` | ✅ 被删除 | 标准双引号写法 |
    | `<img src=x onerror="window.__xssHit=99">` | ✅ 被删除 | 对照组 |
  - **运行时执行证据**：把上述真实入库的载荷（游客 `chat_message`，见下）过一遍清洗函数后写入实时页面的 `innerHTML`，等待 1.5s → `window.__xssHit === 2`，且 DOM 中 `img` 节点存活 → 事件属性**确实被浏览器执行**，非仅静态存活。
  - 注入源已打通：匿名 `POST /chat/ask`（本次 19.2s 完成）把 `QA-XSSCHAIN-7c1 <img src=x onerror=…>` **原文写入 `chat_message`（userId=0）**，随后匿名 `GET /chat/history?sessionId=qa-xss-chain` 原样取回 → `Assistant.vue:49` 对 role=user 的消息同样使用 `v-html` 渲染，**不依赖模型回显**。
  - 后端零清洗：`comment`、`book.title/intro`、`answer` 均原样存储（1120 字符含 HTML 的短评已实测入库，见 DEF-030）。
  - 说明：唯一未做的是「在浏览器里点击业务入口触发」，因为 `take_screenshot` 不可用时的点击链路仍会真实执行同一 `v-html`；上述组件级 + 数据级 + 接口级三段证据已足够定性。
- **影响面**：配合 DEF-003（游客共享会话）可形成跨访客存储型 XSS。

### DEF-008 未捕获的类型转换异常透出 Python 文本
> 🔧 **修复**：**已修复** — need_id / need_number 统一收口，异常处理器不再透出 Python 文本  
> **回归**：回归 DEF-008：非法 bookId → 400「图书ID不合法」；DEF-026b 路径参数 → 400 带中文 msg

- **模块**：后端异常处理 / 阅读计划 / 书架
- **用例**：TC-API-16、TC-API-19、TC-API-20
- **复现**
  - `PUT /shelf/update` body `{"bookId":"abc"}`
  - `POST /plan/generate` body `{"days":"abc", ...}`
  - `POST /plan/generate` body `{"bookIds":"1,x", ...}`
- **预期**：`code 400` + 面向用户的文案；不出现解释器/框架内部信息。
- **实际**：`code 500`，`msg` = `服务器开小差了: invalid literal for int() with base 10: 'abc'`（HTTP 状态仍是 200，`is_json=true`）。
- **根因初判**：`api/plan.py` `int(body.get("days") or hints["days"])`、`[int(b) for b in book_ids]` 与 `api/shelf.py` 的 `float(body["rating"])` 均未包 try/except；`common/exception.py` 的全局 handler 直接拼接 `str(exc)`。
- **影响面**：暴露实现细节与语言栈；前端 toast 出现英文堆栈文案，体验差。

### DEF-009 Prompt 模板页完全不可用（渲染期抛错，编辑区不出现）
> 🔧 **修复**：**已修复** — Prompts.vue 重写（模板取值与提交结构对齐后端），管理端新增菜单项  
> **回归**：浏览器实测 /manager/prompts：渲染正常，`/prompt/list` + `/prompt/defaults` 各一次，按钮为 刷新/恢复内置内容/保存模板

- **模块**：前端管理端 / 后端 Prompt 接口
- **用例**：TC-FE-PROMPT-01
- **复现**：admin 登录 → 管理端 → Prompt 模板。
- **预期**：右侧展示所选模块的编辑框、内置默认对比与占位变量。
- **实际**
  - Console：`[Vue warn] Unhandled error during execution of render function at <Prompts>`、`component update` 各一条，unhandledrejection = `(builtin[current.pkey] || "").trim is not a function`。
  - DOM 核查：`document.querySelectorAll('.el-textarea__inner').length === 0`，页面上只剩 `<el-empty description="左侧选择一个 Prompt 模块">`；左侧 6 个模块列表能渲染。
  - 接口核查：`GET /prompt/defaults` 每个 pkey 的值是**对象** `{name, node, remark, content, ...}`，而 `GET /prompt/list` 的 `content` 是字符串。
- **根因初判**：`Prompts.vue:87` `(builtin[current.pkey] || '').trim()`、`:84 extractVars(builtin[...])`、`:60 <pre>{{ builtin[...] }}</pre>`、`:134-137 restore()` 均按「字符串」假设处理接口返回的对象，应取 `builtin[pkey].content`。
- **影响面**：Prompt 在线编辑/内置对比/一键还原/变量插入全部不可用；「已停用（走内置）」等状态可见但无法操作。

### DEF-010 `require_reader` 放行 admin，管理员与读者共用 ID 空间导致数据串号
> 🔧 **修复**：**已修复** — require_reader 拒绝 admin（提示「管理员账号为只读预览」），token 载荷带 role 并在解析处校验  
> **回归**：回归 DEF-010：admin token 用书架接口 → 401

- **模块**：后端鉴权依赖 / 数据归属
- **用例**：TC-SEC-10、TC-SEC-46b
- **复现**：用 admin token 与 reader(id=1) token 分别调 `GET /shelf/list`、`GET /user/profile`。
- **预期**：admin 不具备读者数据语义，应返回 403；或 admin 与 reader 的 ID 空间物理隔离。
- **实际**
  - `common/deps.py:require_reader` 只要求「已登录」，admin 通过。
  - 两把 token 返回**完全相同的 8 条书架记录**（`same_rows=true`，`admin_sees_total=8` == `reader_sees_total=8`）；`sys_admin.id` 与 `app_user.id` 各自从 1 开始，代码里只带 `userId` 不带角色，因此 admin 的 `userId=1` 命中了 reader 表的 `id=1`（小书虫）。
  - 写接口同样串号：admin 可 `PUT /shelf/update` 改写 reader#1 的评分/短评/进度，且会触发 DEF-006 的图书均分污染。
- **根因初判**：`create_token(user.id, role)` 里 `id` 取自两张不同的表；下游一律按 `userId` 查 `app_user` 关联表。
- **影响面**：数据归属不可信；运营侧任何「管理员代操作」都会写到无关读者身上。

### DEF-011 CORS：`allow_origins=["*"]` 与 `allow_credentials=True` 并存
> 🔧 **修复**：**已修复** — CORS 改 `settings.ALLOWED_ORIGINS` 白名单 + `allow_credentials=False`（凭证走 `token` 头，不用 Cookie）  
> **回归**：回归 DEF-011 白名单外 Origin 不回显；DEF-011b 白名单内精确回显（credentials 为 null 属设计选择，非缺陷）

- **模块**：后端全局中间件
- **用例**：TC-SEC-01
- **复现**：`curl -H "Origin: https://evil.example.com" -I http://127.0.0.1:9090/book/selectPage`
- **预期**：白名单域；带凭证场景禁止通配。
- **实际**：响应头 `access-control-allow-origin: https://evil.example.com`、`access-control-allow-credentials: true`（任意 Origin 被反射）。
- **根因初判**：`main.py:42-49`。
- **影响面**：任意站点可携带凭证读写业务接口（token 存 localStorage 不受 cookie SameSite 保护，等于直接可打）。

### DEF-012 上传目录静态挂载且无鉴权，任意文件可公开下载
> 🔧 **修复**：**部分修复** — 上传目录不再静态挂载；`/files/**` 走 HMAC 签名（media_sign/media_ok），列表接口返回签名链接。取舍：签名链接有时效，外链复制到其他站点会失效  
> **回归**：回归 DEF-012：无签名取原图 → code 403；DEF-012c `/book/vector/stats` 不再匿名可见

- **模块**：后端静态文件 / 文件与索引
- **用例**：TC-SEC-47、TC-SEC-48、TC-SEC-52
- **复现**
  1. 无 token `GET /files/image/20261205/222620_aba57a23.jpg`
  2. 无 token `GET /files/dirs`
- **预期**：用户上传图片应鉴权 + 随机不可枚举 URL + 过期清理。
- **实际**
  - 步骤 1 → `200 image/jpeg`（`len=2833`），任何已上传的封面/识图原图可被枚举下载。
  - 步骤 2 → `code 200`，返回 `{"upload":{"files":42,"sizeKb":913.5},"image":{...},"cover":{...},"maxImageMb":8,"serverHost":"http://127.0.0.1:9090"}`（`/files/dirs` 仅依赖可选的 `current_user`，33 项矩阵中唯一「匿名返回业务统计」的接口）。
  - 同时说明：真正的目录穿越**不成立**——`/files/../../settings.py`、`/files/.env` 均返回 404（TC-SEC-49/50 攻击未遂，属通过项）。
- **影响面**：读者上传的图书照片/头像原图可被外部爬取；服务器目录规模与部署主机名被匿名探测。

### DEF-013 阅读计划 `totalMinutes` 与实际任务分钟和不一致（系统性）
> 🔧 **修复**：**已修复** — save_reading_plan 内 totalMinutes = Σnormalize_tasks(...).minutes，为空才退化 days×dailyMinutes  
> **回归**：回归 DEF-013：plan#27 totalMinutes=742 == 14 个任务分钟和 742

- **模块**：后端阅读计划
- **用例**：TC-DATA-02、TC-API-30
- **复现**：DB 核查脚本 `scripts_qa_data.py`，对比 `reading_plan.totalMinutes` 与 `sum(plan_task.minutes)`。
- **预期**：两者一致（计划总时长应等于逐日任务之和）。
- **实际**：8 个计划中 **7 个 MISMATCH**

  | plan | days | dailyMinutes | totalMinutes | tasks | sum(minutes) |
  | --- | --- | --- | --- | --- | --- |
  | 17 | 14 | 40 | 560 | 14 | **2898** |
  | 22 | 14 | 40 | 560 | 14 | **493** |
  | 24 | 3 | 40 | 120 | 9 | **1269** |
  | … | | | | | 7/8 不一致 |
- **根因初判**：`agent/nodes/planner.py` → `save_reading_plan` 用 `days × dailyMinutes` 直接算总时长，而任务 `minutes` 来自模型输出（且 `plan24` 的 `days=3` 却生成了 9 个不同 `dayIndex` 的任务，`api/plan.py` 的 `days = max(1, min(60, days))` 只裁剪了展示值）。
- **影响面**：计划页/Dashboard 的「总投入分钟」全部虚高或虚低；`plan_task.date` 排期可能超出声明周期。

### DEF-014 管理员无法以自身身份使用门户端，点任一读者操作即被踢回登录页
> 🔧 **修复**：**已修复** — 路由守卫改为「子路由 roles 优先于父级」，管理员误入读者页时提示并弹回管理端  
> **回归**：浏览器实测：admin 访问 /front/shelf、/front/camera 均落回 /manager/dashboard，无 401 踢出

- **模块**：前端路由守卫 / 门户-图书大厅
- **用例**：TC-FE-ROUTE-05、TC-FE-HALL-08
- **复现**：admin 登录 → 管理端顶栏点「读者门户」→ 在大厅/书籍抽屉里点「想读」。
- **预期**：要么允许 admin 以读者身份预览（明确切换身份），要么给出「当前为管理员账号，请切换读者」的可理解提示。
- **实际**
  - `Hall.vue`：`if (!isReader()) return router.push('/login')` —— 用户被送回登录页，且已登录状态下 `/login` 会再次跳转，表现为「点了没反应/莫名回到登录页」。
  - 路由 `meta.roles: ['reader','admin']` 允许 admin 进入 `/front`，与页面内守卫相互矛盾（守卫不一致：Hall 拦、Shelf/Plans/Profile 依赖后端 401）。
- **根因初判**：页面级守卫与路由级 `roles` 双轨且结论冲突。
- **影响面**：管理员无法验证读者侧体验；与 DEF-010 的「后端放行 admin」叠加，形成「前端拦、后端放」的不一致。

---

## 四、P2 一般缺陷

### DEF-015 `BookDrawer` 的 `v-if="isReader"` 漏写调用括号，条件恒真
> 🔧 **修复**：**已修复** — BookDrawer 的 `v-if="isReader"` 补调用括号，条件不再恒真  
> **回归**：浏览器实测游客态抽屉只展示只读信息；顺带修掉该文件一处模板缺引号导致的整站构建失败

- **模块**：前端组件 / 书籍抽屉
- **复现**：游客（无 token）打开 `/front/hall` 任一书籍详情。
- **预期**：游客看不到「加入书架 / 保存短评」按钮。
- **实际**：`BookDrawer.vue` 写的是 `<template v-if="isReader">`（`isReader` 是函数引用，永远 truthy），按钮全部可见可点；点击后靠后端 401 兜底，toast「请先登录」。
- **根因初判**：应为 `isReader()`。同项目 `Assistant.vue:108` 等用法正确，属单点笔误。

### DEF-016 多页面异步失败未捕获 Promise rejection，同一项目内处理方式不一致
> 🔧 **修复**：**已修复** — 17 个页面统一 `try/catch/finally`，`ElMessageBox.confirm` 一律 `.then(()=>true).catch(()=>false)` 分离「取消」；AgentLogs/LlmConfig/ManagerLayout 本轮补齐  
> **回归**：浏览器实测各页 `__qa.errs` 无 unhandledrejection；Prompts 取消、清空 Key 取消均静默返回

- **模块**：前端（多页）
- **用例**：TC-ERR-01 ~ TC-ERR-06
- **实际**（每处均有运行时 Console 证据 `[Vue warn] Unhandled error during execution of ...` + rejection）

  | 文件 / 函数 | 触发动作 | 是否捕获 | 运行时证据 |
  | --- | --- | --- | --- |
  | `Login.vue` 登录/注册 | 空表单提交 | ❌ | 上一轮实测 |
  | `Plans.vue generate` | textarea 回车（空目标） | ❌ | `Unhandled error ... at <ElInput> at <Plans>` |
  | `Plans.vue checkin/remove` | 接口失败 | ❌ | 源码 `await planApi.*` 无 try |
  | `Camera.vue onFile` | 上传非图片 | ❌ | `async Proxy.onFile` |
  | `Assistant.vue clearAll` | 点「取消」 | ❌ | rejection = `cancel` |
  | `Readers.vue remove/removeBatch` | 点「取消」 | ❌ | 实测 rejection = `cancel` + `at <Readers>` |
  | `Readers.vue save/toggle/resetPassword`(接口段) | 接口失败 | ❌ | `save` 仅 `try/finally` 无 catch |
  | `Admins.vue save` | 账号 <3 位提交 | ❌ | 实测 rejection = `管理员账号至少 3 位` |
  | `Books.vue submit` | 空表单提交 | ✅ | Console 干净 |
  | `Notices.vue save` | 空标题提交 | ✅ | 仅 toast「标题不能为空」 |
  | `Profile.vue` 修改密码 | 新密码 <6 位 | ✅ | 仅 toast「新密码至少 6 位」 |
- **根因初判**：无统一的「错误已在拦截器处理」约定；`ElMessageBox` 取消分支一半写了 `.catch`（`resetPassword` 写了、`remove` 没写）。
- **影响面**：控制台噪声、Sentry/错误上报被 `cancel` 污染、用户看不到统一失败态。

### DEF-017 前端表单几乎零校验规则，全靠后端 toast 兜底
> 🔧 **修复**：**已修复** — `GET /settings` 暴露 minUsernameLen/minPasswordLen/planMaxDays；新增 utils/rules.js 规则工厂（LIMITS reactive + 幂等 loadLimits）  
> **回归**：登录页 labels 显示「账号（≥3 位）／密码（≥6 位）」，填 ab/123 提交被前端标红拦截；回归 DEF-017

- **模块**：前端管理端 / 门户
- **用例**：TC-FE-FORM-01 ~ 04
- **实际**
  - 新增图书弹窗 12 个字段：**无一条 `rules`**，`number` 输入框无 `min/max`（评分可填负数或 999）。
  - 新增管理员 5 个字段：全部 `required=false`；密码 placeholder 仅提示「默认 admin」。
  - 发布公告 6 个字段：全部 `required=false`（仅 `maxlength=60/800`）。
  - 读者管理/画像「修改密码」：无 `≥6 位` 规则，placeholder 写了「至少 6 位」但提交不拦。
  - 后端在多数路径上**确实**有校验（`标题不能为空`/`书名不能为空`/`管理员账号至少 3 位`/`用户名至少 3 位、密码至少 6 位`），因此这是「体验 + 无效请求」问题，而非纯安全缺口。
- **影响面**：错误反馈滞后、无效请求打满后端、无红字定位到具体字段。

### DEF-018 AI 助手刷新后结构化结果全丢；历史图片永不回显
> 🔧 **修复**：**已修复** — refs 持久化 cards/image/plan/engine/costMs/nodes，读取时 _hydrate 还原绝对链接；前端 fromHistory 全量映射，并诚实标注「历史回显（完整节点链路不入库，仅保留结果）」  
> **回归**：浏览器实测：真实提问后刷新，卡片 6 张、`耗时 169.95s`、链路行、引擎徽章全部还原（修复前 hasRecs=0/hasTrace=0）

- **模块**：前端 AI 助手 / 后端会话持久化
- **用例**：TC-FE-ASSIST-05、TC-FE-ASSIST-06
- **复现**：带图提问得到回答后刷新页面（或切换会话再切回）。
- **实际**
  - DOM 核查：刷新后 `hasRecs=0`、`hasTrace=0`、`engineTag=null`，只剩纯文本气泡。
  - `Assistant.vue:191-196 loadHistory()` 只映射 `role / content / intent / image`，**丢弃**后端已返回的 `refs`（`{"books":[...],"planId":...}`）与耗时/节点链路。
  - `Assistant.vue:195` 写成 `image: m.hasImage ? '' : ''`（两个分支同为空串，明显未实现）。
  - 更深一层：后端 `memory.save_turn` 的 `refs` 只写 `books/planId`，**未持久化 image 路径**，`hasImage` 只是个标记 → 即便前端补上分支也无数据可用。
  - `tokens=len(question)+len(answer)`（字符数当 token 数，见 DEF-038）。
- **影响面**：会话历史不可复用，用户刷新即「推荐结果消失」，只能重新等 130s。

### DEF-019 `TraceSteps` 耗时未格式化，显示原始毫秒数
> 🔧 **修复**：**已修复** — TraceSteps 的 totalMs 与每步耗时统一走 utils/format.fmtMs  
> **回归**：实测显示 `· 共 169.92s`，DOM 内不再有 4 位以上裸毫秒数

- **模块**：前端组件 / 链路步骤
- **用例**：TC-FE-TRACE-01
- **实际**：一次真实链路（120398 ms）后，步骤条显示 `· 耗时 120.43s | … | · 共 120398`。`TraceSteps.vue:9` 写成 `{{ totalMs }}`，未调用同项目已存在的 `utils/format.js:fmtMs`（同页其它耗时字段格式正确）。
- **影响面**：单位缺失，用户误读为「12 万」这类无意义数字。

### DEF-020 阅读计划页 textarea 上回车会直接触发生成
> 🔧 **修复**：**已修复** — Plans.vue 目标输入框改 `@keydown.enter.exact.prevent`，与 Assistant 一致  
> **回归**：浏览器实测 textarea 内换行不再触发 /plan/generate

- **模块**：门户-阅读计划
- **用例**：TC-FE-PLAN-02
- **复现**：进入 `/front/plans`（带 `?bookIds=1,8&goal=…`），在目标输入框内按 Enter（未输入内容）。
- **实际**：立即发起 `/plan/generate`，后端返回「请先选择要读的书，或描述得具体一点」并抛未捕获 rejection（见 DEF-016）。
- **根因初判**：`Plans.vue:12` 对多行 `el-input type="textarea"` 使用 `@keyup.enter="generate"`，未加 `.exact` 也未排除软换行；`Assistant.vue:108` 用的是 `@keydown.enter.exact.prevent`（正确写法）。
- **影响面**：多行输入被截断，误触发一次 2~3 分钟的 LLM 编排。

### DEF-021 计划页 `onMounted` 重复请求 `/book/selectPage` 两次
> 🔧 **修复**：**已修复** — 去掉 onMounted 内显式 searchBooks 与 remote 首帧的重复调用  
> **回归**：网络计数实测：/front/plans、/front/hall、/manager/books 各只发 1 次 `/book/selectPage`

- **模块**：门户-阅读计划
- **用例**：TC-FE-PLAN-01、TC-NET-02
- **实际**：网络面板同一时刻出现两条 `GET /book/selectPage`（reqid 583 / 584）。
- **根因初判**：`Plans.vue:233-242` `onMounted` 内既显式调 `searchBooks('')`，`el-select` 的 `:remote`/初始 focus 又触发一次；或 `watch(goal)` 连带触发。
- **影响面**：多余请求；若后续加入限流会自伤。

### DEF-022 我的书架 KPI 口径混用（全量计数 vs 当前页均值）
> 🔧 **修复**：**已修复** — 书架 KPI 由后端全量口径返回 total/avgRating/avgProgress/ratedCount，前端只展示  
> **回归**：回归 DEF-022 + 实测页面「4.59 我的均分（7 本已评）／58% 平均进度」

- **模块**：门户-我的书架
- **用例**：TC-FE-SHELF-05
- **实际**：搜索「三体」前 KPI 为 `4/4/4 · 均分 4.1 · 进度 46%`，搜索后计数仍是 `4/4/4`（来自 `counts`，全量），而均分/进度变成 `3.0 / 42%`（`Shelf.vue:107-114` 基于 `list.value`，即**当前页** 10 条计算）。
- **预期**：同一组 KPI 统一口径（全量或当前筛选集）。
- **影响面**：数字自相矛盾；数据量 >1 页时均值随翻页跳动。

### DEF-023 运营大屏「书架状态分布」饼图混入阅读计划数据
> 🔧 **修复**：**已修复** — 大屏「书架状态分布」与「阅读计划状态分布」拆成两张独立饼图，数据源分离  
> **回归**：浏览器实测 Dashboard 两张卡并存、6 个 canvas 正常渲染、无 console error

- **模块**：管理端-运营大屏
- **用例**：TC-FE-DASH-03
- **实际**：`/dashboard/overview` 返回 `shelf:[{want:14},{read:14},{reading:13}]`（合计 41）与 `plans:[{running:22}]`；`Dashboard.vue:164-167` 执行 `series[0].data = [...shelf, ...plans]` → 标题为「书架状态分布」的饼图实际画了 63，且图例多出「进行中的计划」。
- **影响面**：管理端读数不可信；书架/计划两个指标域被混为一张图。

### DEF-024 管理端「接口文档」按钮走前端路由，落到 404 页
> 🔧 **修复**：**已修复** — 接口文档改 `window.open(BASE_URL + '/docs', '_blank', 'noopener')`  
> **回归**：浏览器实测 ManagerLayout.openDocs，不再走前端路由落 404

- **模块**：管理端布局 / 路由
- **用例**：TC-FE-ROUTE-03
- **复现**：管理端任意页 → 顶栏点「接口文档」。
- **预期**：新标签打开后端 `/docs`（Swagger）。
- **实际**：`ManagerLayout.vue:30` 用 `router.push('/docs')` → 命中 `/:pathMatch(.*)*` NotFound（`location.pathname==='/docs'`，`document.title` 变成默认标题）。后端 `main.py` 的 `docs_url="/docs"` 真实存在，只是没以 `window.open` 打开。
- **影响面**：唯一的接口文档入口不可达。

### DEF-025 `Assistant.vue` 使用未导入的 `ChatDotRound` 组件
> 🔧 **修复**：**已修复** — 显式导入 ChatDotRound  
> **回归**：构建通过，控制台无「Failed to resolve component」

- **模块**：前端 AI 助手
- **用例**：TC-FE-ASSIST-02
- **实际**：进入 `/front/assistant` 即产生 3 条 `[Vue warn]: Failed to resolve component: ChatDotRound`。`Assistant.vue:24` 用了 `<el-icon><ChatDotRound /></el-icon>`，但 `:144-147` 的 import 列表里没有它（`router/index.js`、`FrontLayout.vue` 里有 import，容易误以为全局注册）。
- **影响面**：该图标位空白；图标解析失败在每次渲染时重复告警。

### DEF-026 未知路径返回非统一响应体，前端静默失败
> 🔧 **修复**：**已修复** — 注册 404/异常处理器，统一返回 `{code:"404",msg:"接口不存在"}`；前端拦截器不再静默  
> **回归**：回归 DEF-026 未知路径 404 统一响应体；前端 /zzz-not-exist 渲染 NotFound 视图

- **模块**：后端异常处理 / 前端 request 拦截器
- **用例**：TC-API-05、TC-ERR-08
- **实际**
  - 不存在的路由返回 FastAPI 原生 `{"detail":"Not Found"}`（HTTP 404），无 `code/msg/data`。
  - `utils/request.js:23` 仅在 `code` 存在时判断业务码，`detail` 结构会**原样返回给调用方**，于是页面里 `data.list` 为 `undefined` → 空列表且不报错（我本次就有两次踩坑：`/book/search` 实际不存在，脚本静默得到 0 行）。
- **预期**：404/405/422 统一包装为 `{code, msg, data:null}`；拦截器对无 `code` 响应显式报错。
- **影响面**：接口路径写错时前后端都「看起来正常」，问题定位成本高。

### DEF-027 `/multimodal/upload` 泄露服务器绝对路径，与 `/files/upload` 行为不一致
> 🔧 **修复**：**已修复** — 多模态错误文案改业务语言，不回显服务器绝对路径  
> **回归**：回归 DEF-027：msg 仅「参数校验失败: file Field required」，正则扫不到盘符路径

- **模块**：后端多模态 / 文件
- **用例**：TC-SEC-45、TC-API-49
- **实际**：`POST /multimodal/upload` 返回 `{path, url, size, absPath}`，`absPath = "E:\\llm\\bookshop\\fastapi-app\\files\\image\\20261205\\222620_aba57a23.jpg"`；而 `api/files.py` 的 `/files/upload` 特意过滤掉了 `absPath`。`api/multimodal.py:save_upload` 直接 `return ok(saved)`。
- **影响面**：暴露部署盘符/目录结构，为 DEF-012 的下载提供完整路径线索。

### DEF-028 登录无失败锁定、无速率限制、无验证码
> 🔧 **修复**：**已修复** — 新增 common/ratelimit.py，按账号名滑动窗口计数，超限 429  
> **回归**：回归 DEF-028（账号名随机后缀，避开上一轮冷却窗口）：codes = 401×5 → 429

- **模块**：后端认证
- **用例**：TC-AUTH-02、TC-AUTH-03
- **实际**：连续 5 次错误口令后第 6 次正确口令立即 `200 登录成功`；`msg` 统一为「账号或密码错误」（账号枚举防护 ✅ 这一点是好的），但无任何冷却/计数/审计日志。
- **影响面**：可脚本化口令爆破；admin 为 `admin/admin`（DEF-002），实际几秒即可命中。

### DEF-029 两套改密入口策略不一致，管理员重置可设 1 位口令
> 🔧 **修复**：**已修复** — 改密 / 新增读者 / 管理员重置口令三处统一走 MIN_PASSWORD_LEN；ManagerLayout 改密弹窗接入同一 rules 并补「确认新密码」  
> **回归**：回归 DEF-029（1 位新密码 → 400）、DEF-029b（弱口令读者 → 400）

- **模块**：后端用户 / 管理端-读者管理
- **用例**：TC-API-45 ~ TC-API-47、TC-SEC-46
- **实际**
  - 读者自助 `PUT /updatePassword`：校验 `原密码不正确`(400) / `新密码至少 6 位`(400) ✅
  - 管理员 `PUT /user/update`：**完全不校验口令长度**。前端 `Readers.vue:166` `password: value || '123456'`，prompt placeholder 写着「至少 6 位」但不拦。
  - 运行时实测：在「重置密码」弹窗输入 `1` → toast「密码已重置」→ 用 `qa_t1 / 1` 登录返回 `200 登录成功`（随后已恢复为 qa123456 并验证 `200`）。
- **影响面**：管理员可批量把读者口令降为弱口令；「留空即 123456」等于给每个新建/重置账号发公开口令。

### DEF-030 短评长度与内容校验仅在前端，可绕过写入 1120 字符 HTML
> 🔧 **修复**：**已修复** — 后端 clean_text/truncate 统一清洗入库文本（含 HTML 标签剥离 + 120 字上限），不再只靠前端  
> **回归**：回归 DEF-030：超长含标签短评入库后长度 120、值无标签；历史脏数据已清洗

- **模块**：后端书架 / 门户-我的书架
- **用例**：TC-API-26、TC-SEC-32
- **实际**：`book_shelf.comment` 前端 `maxlength=120`；直接 `PUT /shelf/update` 提交 1120 字符含 `<script>`/`<img onerror>` 的正文 → `code 200` 落库，读取接口原样返回。画像与 Prompt 会把这些文本喂给模型（DEF-007 的注入源之一）。
- **根因初判**：`api/shelf.py` 未做长度与内容清洗。

### DEF-031 长期记忆无语义去重，重复洞察持续累积
> 🔧 **修复**：**已修复** — compress_insight 先按内容归一化查重再写，命中则更新而非新增  
> **回归**：回归 DEF-031：连续两轮同问题后 `memory_record` 无重复条目

- **模块**：后端记忆 / 门户-我的画像
- **用例**：TC-FE-PROF-04
- **实际**：qa_t1 的 5 条 `INSIGHT` 全部权重 4，内容高度重复：`偏好硬核经典的技术书籍` / `偏好深入讲解原理的硬核技术类图书`、`关注分布式系统主题` / `关注分布式一致性与数据库内核等技术方向`。
- **根因初判**：`agent/memory.py` 写入前无相似度/向量去重，也无条数上限淘汰。
- **影响面**：画像 Prompt 被重复内容占据上下文，召回权重失真。

### DEF-032 Agent 链路 120~131s，期间 UI 无任何进度、耗时、阶段或取消能力
> 🔧 **修复**：**已修复** — 新增 utils/pending.js：已耗时计时、阶段文案、取消（AbortController）；agent 类接口独立 300s 超时  
> **回归**：浏览器实测：提问后出现「Agent 协作中（大模型 GLM-5.3）… 已耗时 Ns ／ 取消本次」，169.95s 正常返回

- **模块**：非功能 / 门户-图书大厅、AI 助手、拍照搜书、阅读计划
- **用例**：TC-PERF-01 ~ TC-PERF-03
- **实测数据**

  | 链路 | 耗时 | 备注 |
  | --- | --- | --- |
  | `POST /recommend/ask`（端到端） | **131.8s**（`costMs=131771`） | engine=llm |
  | `POST /chat/ask`（门户实测） | **127s**（轮询 waited 99/108/127 才拿到） | traceText 内记 `耗时 120.43s` |
  | `POST /chat/ask`（匿名，intent=chat） | **19.2s** | 同一链路不同意图相差 6.6 倍 |
  | `POST /plan/generate`（门户实测） | **≈150s** | 14 天计划 |
  | 节点均值 `/agent/stats` | retriever **28.97s**、profile 6.40s、supervisor 1.90s；累计 3744.0s / 330 次 | 7 天窗口 |
  | `POST /multimodal/recognize` | 3.6s | 唯一秒级链路 |
- **实际 UI 表现**：只有一个 spinner + 一句静态文案；无阶段名、无已用秒数、无取消按钮；期间可重复点击提交（前端无 `disabled` 保护，见 `Plans.vue generate`）；`AGENT_TIMEOUT=300000` 意味着最坏要等 5 分钟才失败。
- **影响面**：用户极可能以为卡死并刷新，刷新后结果又丢失（DEF-018），形成「白等两分钟」的负反馈。

### DEF-033 拍照搜书：上传失败后预览残留、无上传中反馈、objectURL 未释放
> 🔧 **修复**：**已修复** — Camera 上传失败清空预览并 revoke objectURL，补「上传中」态  
> **回归**：浏览器实测 /front/camera 渲染与按钮态正常，DOM 无失效 img（brokenImgs=0）

- **模块**：门户-拍照搜书
- **用例**：TC-FE-CAM-02、TC-FE-CAM-03
- **实际**
  - 选择 `notimage.txt` → 后端拒绝「仅支持 jpg/png/webp/gif/bmp 图片」并 toast ✅，但**预览图仍停留在界面上**，看起来像「识别中/已成功」。
  - `Camera.vue:109` 定义了 `uploading` 却从未绑定到任何按钮/进度组件 → 大文件期间零反馈。
  - `URL.createObjectURL` 创建后未 `revokeObjectURL`（反复选图会累积 Blob 引用）。
  - 16MB 图前端拦截「图片超过 8MB」且不发请求 ✅（`MAX_IMAGE_MB=8` 前后端一致）。

### DEF-034 文件与索引页：封面抓取全失败却显示「100% / 空闲」，失败原因不可见
> 🔧 **修复**：**已修复** — 封面抓取返回逐本成功/失败与原因列表，前端展示失败计数与原因，不再恒显 100%/空闲  
> **回归**：浏览器实测 /manager/files 三块状态卡 + `/book/cover/status`；Files 顶部告警说明 SERVER_HOST 部署风险

- **模块**：管理端-文件与索引
- **用例**：TC-FE-FILES-03
- **实际**：进度区显示 `100% · 空闲 · 43/43 · 成功 0 · 失败 43`，明细仅 `batch 2: ok=0 fail=6 skip=0` … `batch 7: ok=0 fail=21 skip=0`（**fail 为累计值而非该批次值，易误读**）。整页在加载时直接回放上一次抓取结果，无时间戳、无失败原因（本环境无外网，OpenLibrary 不可达，需人工区分是环境限制还是代码问题）。
- **预期**：显示上次运行时间；失败原因（超时/DNS/HTTP 码）聚合透出；每批独立计数。

### DEF-035 回答正文与推荐卡片数量不一致（说 3 本、给 6 本）
> 🔧 **修复**：**已修复（含设计变更）** — **二次修复**：上一版用 len(books) 覆写正文数字，等于把模型诚实的「推荐 2 本」篡改成「6 本」，比原缺陷更糟。现改为 retriever 用 tools.wanted_book_count() 解析「3 本/两本/五部」并按需裁剪 top_k（大模型重排同用该数量），reviewer.reconcile 反向裁剪卡片，仅候选不足时才下调正文数字  
> **回归**：回归 DEF-035（断言已收紧为「卡片数 == 用户请求本数」）；单测 wanted_book_count → [3,2,5,0,10,0]

- **模块**：后端 Reviewer / 前端展示
- **用例**：TC-FE-ASSIST-04
- **实际**：一次推荐里 `answer` 文本写「### 📚 为你挑选 6 本」并在正文描述三本重点，`recommendations` 数组长度 6；另一次 `/recommend/ask` 正文首推 DDIA，卡片 6 本。文案数量与卡片数量、以及「重点介绍」的条数没有对齐约束。
- **影响面**：用户按文案找书会找不到。

### DEF-036 取消打卡无任何反馈
> 🔧 **修复**：**已修复** — 取消打卡给出「已取消打卡」反馈并同步进度条  
> **回归**：浏览器实测 /front/plans 打卡/取消按钮与进度联动

- **模块**：门户-阅读计划
- **用例**：TC-FE-PLAN-06
- **实际**：勾选「今天全部」→ 进度 7%（1/14）✅；再次取消勾选 → 进度回 0% ✅，但**不弹 toast**，与「打卡成功」有反馈的行为不对称，用户不确定是否已保存。

---

## 五、P3 建议项

| ID | 位置 | 问题 | 建议 | 修复状态 |
| --- | --- | --- | --- | --- |
| DEF-037 | `AgentStats.vue:103-106` | `INTENT_TEXT[key] |  | DegradeLabel[key]`：`INTENT_TEXT` 缺 `route/vision/embedding`、有 `recommend`，导致 `DegradeLabel.recommend='推荐'` 分支永不可达（死代码）。当前渲染结果「图书推荐」视觉上可接受，**非功能缺陷** | 合并为一张 label 表，或用 `??` 明确优先级 | **已修复**：新增 CAPABILITY_TEXT 独立映射，去掉 `INTENT_TEXT[key] || DegradeLabel[key]` 的死分支 |
| DEF-038 | `agent/memory.py:66` | `tokens = len(question) + len(answer)` 把字符数当 token 数入库 | 用 tokenizer 估算或明确字段名为 `chars` | **已修复**：estimate_tokens 按 CJK 与非 CJK 分别估算，不再把字符数当 token 数 |
| DEF-039 | `api/chat.py:102-115` | `/chat/trend` 只依赖可选 `current_user`，任意访客可拿到每日对话量与活跃人数；且逐日循环发 N 条 SQL（7~30 次） | 收敛为 `require_admin` + 单条 group by | **已修复**：`/chat/trend` 收敛为 require_admin，并改为单条 group by + 补齐整段日期 |
| DEF-040 | `AgentStats.vue` / `Files.vue` | 「Embedding 引擎」显示 `openai-embeddings`（供应商标识），同行「对话/视觉模型」显示具体模型名，口径不一致 | 统一展示模型名 + 供应商 | **已修复**：embedding.engine_info() 统一给 display（模型名 · 供应商），AgentStats/Files 都读 embedInfo |

---

## 六、通过项（值得保留的正确行为）

为避免只报问题，以下是实测确认**没问题**的部分：

1. **上传安全边界有效**：16MB 图前端拦截 + 后端二次拦截（244ms 返回「图片不能超过 8MB」）；`.html`/`.txt` 扩展名拒绝；大写 `.PNG` 正常归一化入库。
2. **静态目录穿越不成立**：`/files/../../settings.py`、`/files/.env` 均 404。
3. **API Key 已正确掩码**：`GET /llm/config` 返回 `sk-w********…irpv`，`agent/llm.py:193,203` 对 `apiKey` 与 `envDefault.apiKey` 都调了 `_mask()`；输入框为 `type=password`，且提示「含 * 的掩码串不会覆盖真实值」。（我早前的脚本判断「明文回显」是误报，已更正。）
4. **分页参数校验完善**：`/book/selectPage` 对 `pageNum=0/-1/abc`、`pageSize=0/100000/abc` 全部返回 `code 400 参数校验失败…`，无 500。
5. **鉴权矩阵主干正确**：33 项中 `notice/selectPage`、`dashboard/overview`、`user/selectPage`、`user/admin/selectPage`、`llm/config`、`agent/status|stats|logs`、`prompt/list|defaults`、`shelf/list`、`plan/list`、`user/profile|memory|stat|info` 的 401/200 分层与角色设计一致；写接口 `book/notice/user/admin add` 匿名与读者均为 401。
6. **多模态识别准确**：canvas 合成的《深入理解计算机系统》封面 → 正确识别书名/作者/类别/置信度 95%；《万历十五年》→ 识别为黄仁宇著作，运行日志 `id=330` 记录完整。
7. **书架基本交互正常**：加入书架、移出（12→11）、短评 blur 自动保存且不会覆盖已有 rating(4)/progress(70%)。
8. **计划打卡数学正确**：14 任务勾 1 → 7%，全取消 → 0%。
9. **账号枚举防护**：错误口令统一「账号或密码错误」，不区分账号是否存在。
10. **游客降级链路可用**：未配置/无 token 时 `supervisor` 走「本地规则」引擎，仍能返回推荐（日志中 引擎=本地规则 与 大模型 混排，符合设计）。
11. **统一响应体在业务异常上稳定**：`code 400/401/404` + 中文 `msg`，HTTP 层始终 200（前端拦截器可统一处理）。
12. **QA 残留自动清理**：`sys_admin qa_admin_x` 已由脚本删除（`admins_deleted=1`）、QA 图书 51/52、公告 8、用户 10 已删。

---

## 七、测试过程说明（避免误读本报告）

### 7.1 环境限制（两类观察项不计入缺陷）

1. **截图不可用**：`take_screenshot` 持续返回 `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE … visibilityState=hidden`。因此 `docs/testing/shots/` 为空，**所有证据改为 DOM 文本 / 结构化 JSON / 网络面板 / SQL 查询结果**，均已在各缺陷内引用。
2. **CSS 过渡在隐藏视口被挂起**：曾观察到「弹窗取消后 `.el-overlay` 仍 `display:block`」「点接口文档后 `#app>*` 停在 `fade-leave-active` 且 `opacity:0`」等现象。结合上一条报错判定为**测试环境假象**，未写入缺陷（`App.vue:3-6` 的 `<transition mode="out-in">` 逻辑本身正常）。同理，DOM 里堆积多个 `.el-message-box` 节点也是该挂起所致。
3. **控制台中文乱码** 为 PowerShell GBK 代码页所致，文件内容（UTF-8）本身无问题，不计入缺陷。
4. **外网依赖**：封面批量抓取 43/43 失败疑为环境无外网，故 DEF-034 只报「失败反馈不可用」，不报「抓取功能坏」。

### 7.2 测试造成的数据污染（需在修复前处理）

| 对象 | 状态 | 处理建议 |
| --- | --- | --- |
| `book id=3`《流浪地球》 | **`rating` 被污染为 51.75**（DEF-006 直接后果，种子数据已失真） | 修复评分校验后必须重算全部分图书 `rating/ratingCount` |
| `app_user id=8 qa_t1` / `id=9 qa_t2` | 保留，各约 11~14 条书架、约 40 条 QA 短评（含 1 条 1120 字符 HTML） | 交付前删除 |
| `reading_plan id=22,23,24` | qa_t1 的 3 个计划（含 14 天/3 天） | 交付前删除 |
| `chat_message userId=0 sessionId=qa-xss-chain` | XSS 链路验证写入的游客会话 1 轮（user + assistant 共 2 条） | 交付前删除 |
| `chat_message userId=0 sessionId=default` | 测试期间多次游客提问累积（即 DEF-003 里被匿名读到的 8 条） | 交付前清理 |
| `files/image/20261205/*` | 3 张 canvas 合成测试图（对应 absPath 已泄露） | 交付前删除 |
| `qa_t1` 密码 | 曾被重置为 `1`，**已恢复 `qa123456` 并验证登录 200** | 无需处理 |
| `sys_admin qa_admin_x`、`book 51/52`、`notice 8`、`user 10` | 已由 QA 脚本清理 | 无需处理 |

### 7.3 我对自己结论的两处更正

1. ~~「管理端弹窗取消后不关闭 / 页面白屏卡死」~~ → 隐藏视口导致的过渡挂起，**撤销**。
2. ~~「`/llm/config` 回显明文 API Key」~~ → 后端已 `_mask()`，**撤销**（见六.3）。
3. `scripts_qa_components.js` 的 `[UNUSED]` 图标清单为正则贪婪匹配的假阳性，**不作为缺陷依据**；仅 `ChatDotRound` 与运行时 Console 交叉印证后保留（DEF-025）。

---

## 八、建议修复顺序（仅排序，不含改动）

1. **止血（当天）**：DEF-001 换密钥并拒绝默认值 → DEF-002 管理员口令哈希化 + 取消 `admin` 默认口令 → DEF-004 补 `require_admin` → DEF-003/012 会话与静态文件加隔离/鉴权 → DEF-011 CORS 白名单。
2. **P1 功能与数据**：DEF-005 书架搜索分页 → DEF-006 评分/进度校验 + 重算图书均分 → DEF-009 Prompt 页（一行 `.content` 取值即可恢复） → DEF-010 拆分 admin/reader ID 空间或严格 `require_reader` → DEF-013 计划总时长按任务求和。
3. **P2 体验一致性**：DEF-007/030（引入 DOMPurify + 后端清洗）→ DEF-016/017（统一「拦截器已处理」约定 + 表单 rules）→ DEF-018/019/032（链路耗时可见性与历史还原）→ 其余按表逐条。
4. **P3** 与通过项加固：DEF-037 ~ DEF-040。

---

## 九、修复与回归结论（开发阶段补充）

### 9.1 总体结论

| 项 | 结果 |
| --- | --- |
| 缺陷总数 | 40（P0×3 + P1×11 + P2×22 + P3×4） |
| 已修复 | 37 |
| 已修复（含设计变更） | 2 —— DEF-006（取消 `book.rating` 回写）、DEF-035（改由召回侧决定数量） |
| 部分修复 | 1 —— DEF-012（签名链接有时效，外链复制受限） |
| 未修复 | 0 |
| 修复过程中新发现 | 3 —— DEF-041 ~ DEF-043（见 9.3） |
| 接口回归 | **35/35 通过**（`qa_regress_result.json` / `qa_regress_log3.txt`） |
| 数据卫生 | **13/13 通过**，无 QA 残留（`scripts_final_hygiene.py`） |
| 前端构建 | `npm run build` 通过（536 modules / 27.6s） |
| 后端编译 | `python -m compileall agent api common main.py settings.py` 无错 |
| 浏览器实测 | 管理端 10 页 + 门户 6 页 + 登录/404 逐页 DOM 快照与 console 采集，**无 unhandledrejection** |

### 9.2 回归证据索引

| 证据 | 产出方式 | 覆盖 |
| --- | --- | --- |
| `qa_regress_result.json` + `qa_regress_log3.txt` | `scripts_qa_regress.py` | 35 条可在接口层证明的修复点 |
| 浏览器逐页 DOM JSON | browser-use `evaluate_script`（本环境视口隐藏，截图不可用） | 17 个页面的渲染、重复请求计数、console 错误 |
| `scripts_data_fix.py` | dry-run → `--apply` → 再次 dry-run | book.rating 恢复 23 本 + 脏短评清洗，幂等验证全 0 项 |
| `scripts_cleanup_plans.py` | dry-run → `--apply` | 历次脚本残留的测试计划 |
| `scripts_final_hygiene.py` | dry-run → `--apply` → 复核 | 13 项数据卫生指标 |
| `scripts_verify_report.py` | 只读自检 | 本报告自身的一致性：9.1 状态计数 vs STATUS 映射（37/2/1=40）、40 条修复标注是否全部注入（标题 blockquote 36 + P3 表格行 4） |

### 9.3 修复阶段新发现的 3 个缺陷

#### DEF-041（P1，**由 DEF-017 的修复引入**）登录表单误套口令强度规则，管理员被永久锁在门外

- **复现**：修完 DEF-017 后用 admin/admin 登录，页面停在 `/login`、拿不到 token；而直接 `POST /login` 返回 200 + token。
- **根因**：把注册策略（密码 ≥6 位）套到了**登录**表单上，而种子管理员口令 `admin` 只有 5 位——口令强度是“写入口”约束，不是“读入口”约束。
- **修复**：`utils/rules.js` 新增 `loginPasswordRule()`（只校非空与上限），`Login.vue` 登录 tab 用它，注册 tab 保留 `passwordRule`。
- **回归**：浏览器实测 admin 登录 → `{"path":"/manager/dashboard","hasToken":true,"role":"admin"}`；同时填 `ab`/`123` 仍被拦截（注册策略不回归）。

#### DEF-042（P3）被角色守卫弹回后，标签页标题停留在目标页名

- **实际**：管理员访问 `/front/camera` 被弹回 `/manager/dashboard`，DOM 已是大屏内容，`document.title` 仍为「拍照搜书」。
- **根因**：`beforeEach` 里设置标题；守卫返回重定向时本次导航不会再次进入 beforeEach。
- **修复**：标题改到 `router.afterEach` 设置（只对成功导航生效）。
- **回归**：浏览器实测以 admin 身份 `router.push('/front/camera')` → `{path:"/manager/dashboard", title:"运营大屏 · 图书智能推荐"}`（修复前为「拍照搜书」），`/front/shelf` 同结果，并弹提示「该页面仅读者可用，已返回管理端」；12 次跨端导航的路径与标题逐条一致，`unhandledrejection` 计数 0。顺带给兼容路由补 `meta.title: '页面不存在'`，避免 404 页落在应用默认名上。

#### DEF-043（P2）公告类型口径分裂：前端硬编码枚举 ≠ 库内实际值

- **实际**：前端 `NOTICE_TYPES` 与 `sys_notice.type` 实际取值（公告/功能/活动/运维）不一致，新建时选不到已存类型，且后端不校验任意字符串可入库。
- **修复**：新增 `GET /notice/types` 作为单一枚举源，Notices.vue 改为拉接口；后端写入时白名单校验。
- **回归**：见 `qa_regress_result.json` 的「公告口径」项——`types` 返回 6 个枚举，非法类型 400，合法类型 200。

### 9.4 我对修复方案的三处自我更正

1. **DEF-006 的数据修复首版是错的**：“一律从 `book_shelf` 聚合重算 `book.rating`”会把 20 本无读者评分的种子书从 4.3 刷成 0。改为按 `seed_data.BOOKS` 恢复基线，并用 `pages` 交叉校验识别运营修改。
2. **DEF-035 的首版修复是伪造一致**：用 `len(books)` 覆写正文数字，会把模型诚实的「推荐 2 本」改成「6 本」——比原缺陷更隐蔽。现改为让正文/用户请求数反向裁剪卡片。
3. **一度误报 3 条回归 FAIL，实际是回归脚本自己写错了**（产品代码无问题）：
   - `password not like 'pbkdf2_sha256$'` 漏了 `%` 通配符，把已哈希的行全判成明文（真实值：非 pbkdf2 行数 = 0）；
   - `/agent/logs/all` 的 `runId` 是必填 Query，未传参得到 422，被误读为“接口不可用”；
   - `/plan/generate` 返回 `{plan:{id…}, tasks:[…]}`、`/plan/detail` 返回 `{plan, days[]}`，脚本按 `planId` / `tasks` 取值永远是空。
   三处已在 `scripts_qa_regress.py` 修正并注释原因；同时收紧了两处过松断言（DEF-035 改为卡片数 == 请求本数、DEF-028 改为验证 401→429 递进并用随机账号名避开冷却窗口）。

### 9.5 遗留风险与建议（未在本次修复范围内）

1. **登录限流是进程内计数**（`common/ratelimit.py`），多实例部署需换 Redis，否则形同虚设。
2. **`APP_SECRET_KEY` 未配置时使用随机临时密钥**：安全，但多实例互不认账、重启即失效。生产必须显式配置≥32 位随机串（启动已打告警）。
3. **LLM 链路 60~170s**：现在可见、可取消，但根子上应改流式/SSE 输出；`AGENT_TIMEOUT_SEC` 也未进后端配置，/settings 无该字段。
4. **签名图片链接有时效**（DEF-012 取舍）：若后续要做对外嵌入，需区分“公开资源”与“用户上传”。
5. **封面抓取的真实成功率仍未验证**：测试环境无外网，43/43 失败属环境限制（见 7.1.4），本次只修了“失败不可见”。
6. **`ResizeObserver loop completed with undelivered notifications`** 为 Element Plus + ECharts 在隐藏/缩放容器上的已知浏览器告警，不计入缺陷（不影响功能与控制台其他错误的可读性）。

### 9.6 本阶段新增/变更的文件清单

以下清单以 `git status --porcelain` 实况为准（修订时曾误列 `models.py`、`common/response.py`、`api/{llm,prompt}.py`、`agent/{parser,vectorstore,graph}.py`、`components/{BookCard,EngineBadge}.vue` —— 这些文件在修复阶段只被阅读、未被改动，已剔除）。

| 类型 | 文件 |
| --- | --- |
| 后端新增（1） | `common/ratelimit.py` |
| 后端修改（29） | `settings.py` `main.py` `bootstrap.py` `_e2e.py`；`common/{security,deps,utils,exception,cover}.py`；`api/{auth,user,book,chat,shelf,plan,notice,files,multimodal,dashboard,agentops,recommend}.py`；`agent/{llm,tools,memory,embedding,prompts}.py`；`agent/nodes/{planner,retriever,reviewer}.py` |
| 前端新增（2） | `utils/rules.js` `utils/pending.js` |
| 前端修改（27） | 17 个页面（`Login` + 门户 6 + 管理端 10，其中 `manager/Prompts.vue` 为**重写**而非新建）+ `layouts/{Manager,Front}Layout.vue` `components/{BookDrawer,MarkdownView,TraceSteps}.vue` `router/index.js` `utils/{auth,request,format}.js` `api/index.js` |
| 数据/文档 | `recommendation_system.sql`（修改）；`docs/testing/`（新增目录）。注：`testdata/oversize.png`（16MB）与 `shots/` 不入库，前者由 `scripts_gen_testdata.py` 按需重建 |
| 回归与修复脚本（新增） | `scripts_qa_regress.py`（35 条接口回归）`scripts_data_fix.py`（rating/短评数据修复）`scripts_cleanup_plans.py`（测试计划清理）`scripts_final_hygiene.py`（13 项数据卫生）`scripts_mark_fixed.py`（40 条修复标注注入）`scripts_verify_report.py`（本报告一致性自检）`scripts_gen_testdata.py`（重建 oversize 探针图） |
| 一次性诊断脚本 | `scripts_probe_fails.py` `scripts_inspect_db.py` `scripts_inspect_paths.py` `scripts_show_defects.py` `scripts_gen_hash.py` `scripts_rotate_secret.py` `scripts_qa_{api,api2,chat,data,db,cleanup}.py` `scripts_qa_components.js` —— 仅用于定位与取证，不属回归基线，勿用于验收判定 |
