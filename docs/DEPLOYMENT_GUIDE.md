# 部署手册（Deployment Guide）

> 适用范围：多 Agent 图书推荐与阅读规划系统（FastAPI + LangGraph + Vue 3）
> **重要前提**：当前仓库**未内置 Dockerfile / Compose / Nginx / Alembic**，本手册给出「可直接执行的本机部署步骤」以及「生产加固所需的补充配置」。在上公网前请先阅读 [`PRODUCTION_ASSESSMENT.md`](./PRODUCTION_ASSESSMENT.md)。

---

## 一、部署形态选型

| 形态 | 适用场景 | 数据库 | 向量库 | 状态/限流 | 是否可用于公网 |
| --- | --- | --- | --- | --- | --- |
| 离线演示（Demo） | 文章复现、本地体验 | SQLite 自动建表灌种子 | Chroma/Numpy 本地 | 进程内 | ❌ 禁止 |
| 单机生产（加固后） | 小团队内部工具 | MySQL 8.0，手工导入 SQL | Chroma 本地持久化 | 进程内（单 worker） | ⚠️ 加固后可 |
| 多实例生产 | 对外服务 | MySQL + 版本化迁移 | Chroma Server / Qdrant | Redis | ❌ 需先重构 |

推荐起步路径：**先按「离线演示」跑通，再切「单机 MySQL」**；多实例属于 P2 阶段。

---

## 二、环境要求

| 组件 | 最低版本 | 说明 |
| --- | --- | --- |
| Python | 3.11+（实测 3.13） | 建议独立 venv |
| Node.js | 18+（实测 npm 11） | 仅构建前端需要 |
| MySQL | 8.0+ | 生产/常规模式；SQLite 仅演示 |
| 磁盘 | ≥ 2 GB | Chroma 索引、封面缓存、上传图片 |
| 网络 | 可选 | 大模型 API；离线模式完全不需要 |

---

## 三、方式 A：零依赖离线演示（5 分钟跑通）

### Windows PowerShell

```powershell
cd fastapi-app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File run_demo.ps1
```

`run_demo.ps1` 会设置：

| 变量 | 值 | 作用 |
| --- | --- | --- |
| `DB_ENGINE` | `tortoise.backends.sqlite` | 免 MySQL |
| `DB_NAME` | `data/demo.sqlite3` | 自动建表 + 灌种子 |
| `COVER_SOURCES` | `none` | 关闭联网抓封面 |

后端监听 `http://127.0.0.1:9090`，首次启动约 40 秒（建表 + 43 本种子书 + 向量索引）。

### 前端

```powershell
cd vue
npm ci          # 或 npm install
npm run dev     # http://localhost:5173
```

验证：

```powershell
Invoke-WebRequest http://127.0.0.1:9090/docs   # 200
Invoke-WebRequest http://127.0.0.1:5173        # 200
```

默认账号（演示）：`admin / admin`、`reader / 123456`。**上线前必须改密。**

---

## 四、方式 B：MySQL 单机部署

### 4.1 初始化数据库

```bash
mysql -u root -p < recommendation_system.sql
```

确认表存在：`sys_admin`、`app_user`、`book`、`book_shelf`、`reading_plan`、`plan_task`、`chat_message`、`agent_run_log`、`memory_record`、`sys_notice`、`llm_config`、`prompt_template`。

> MySQL 模式下 `DB_AUTO_INIT=0`，不会自动建表；schema 演进需自行维护 SQL，仓库暂无 migration 工具。

### 4.2 生成强密钥（必做）

```powershell
# PowerShell
[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
```

```bash
# Linux / macOS
openssl rand -base64 32
```

把生成的字符串写入 `fastapi-app/.env` 的 `APP_SECRET_KEY`。
**不得使用 `.env.example` 中的 `change-me-in-production`**——代码已将其列入占位黑名单，命中即改用随机临时密钥，重启后所有 token 失效。

### 4.3 配置 `fastapi-app/.env`

```ini
# 数据库
DB_ENGINE=tortoise.backends.mysql
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=recommendation_system
DB_USER=bookshop
DB_PASSWORD=<强密码>
DB_AUTO_INIT=0

# 服务（SERVER_HOST 必须填真实对外地址，用于拼封面/图片 URL）
SERVER_HOST=https://bookshop.example.com
SERVER_HOST_BIND=0.0.0.0
SERVER_PORT=9090

# 鉴权（必须 ≥32 位随机串）
APP_SECRET_KEY=<上一步生成>
TOKEN_TTL_DAYS=1
ALLOWED_ORIGINS=https://bookshop.example.com
LOGIN_FAIL_LIMIT=5
LOGIN_FAIL_WINDOW_SEC=300
LOGIN_FAIL_LOCK_SEC=600

# 大模型（不配则自动降级为本地规则引擎）
LLM_API_KEY=<你的 Key>
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_CHAT_MODEL=deepseek-chat
LLM_EMBED_MODEL=text-embedding-3-small
LLM_TIMEOUT=60

# 向量与封面
VECTOR_BACKEND=chroma
CHROMA_DIR=data/chroma
COVER_SOURCES=none          # 生产建议关闭联网抓取
MAX_IMAGE_MB=8
MEDIA_URL_TTL_SEC=604800
```

### 4.4 构建前端并配置接口地址

编辑 `vue/.env.production`：

```ini
VITE_BASE_URL=https://bookshop.example.com
```

```bash
cd vue
npm ci
npm run build
# 产物位于 vue/dist，交给 Nginx 托管
```

### 4.5 启动后端

```bash
cd fastapi-app
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 9090 --workers 1
```

> **务必保持 `--workers 1`**：限流计数与 LangGraph `InMemorySaver` 均为进程内状态，多 worker 会导致行为不一致。多实例扩展前需先完成 Redis 化改造。

### 4.6 Nginx 反向代理示例

```nginx
server {
    listen 80;
    server_name bookshop.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name bookshop.example.com;

    ssl_certificate     /etc/nginx/certs/fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/privkey.pem;

    client_max_body_size 10m;

    # 前端静态资源
    location / {
        root /opt/bookshop/vue/dist;
        try_files $uri $uri/ /index.html;
    }

    # 后端 API
    location / {
        proxy_pass http://127.0.0.1:9090;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;   # LLM 推理可能较慢
    }
}
```

> 注意：`common/ratelimit.py` 取 `X-Forwarded-For` 首段作为客户端 IP；请只在可信反代后设置该头，并让反代覆盖客户端自带的值，避免伪造 IP 绕过限流。

---

## 五、验证清单

| 序号 | 检查项 | 命令 / 预期 |
| --- | --- | --- |
| 1 | 后端存活 | `curl -fsS http://127.0.0.1:9090/docs` → 200 |
| 2 | 前端存活 | `curl -fsS https://bookshop.example.com` → 200 |
| 3 | 密钥非临时 | 启动日志**不出现** `ephemeral` / `APP_SECRET_KEY` 告警 |
| 4 | 管理员登录 | `POST /login {"username":"admin","password":"<新密码>"}` → 200 + token |
| 5 | CORS 正确 | 带合法 Origin 返回精确回显；带非法 Origin 无 `Access-Control-Allow-Origin` |
| 6 | 回归测试 | `python docs/testing/scripts_qa_regress.py` → 35/35（需指向目标环境） |
| 7 | 数据备份 | 定期 `mysqldump` + `data/chroma` + `files/` 一并备份 |

---

## 六、备份与恢复

需同时备份三类数据，缺一不可：

1. **关系库**：`mysqldump -u bookshop -p recommendation_system > backup.sql`
2. **向量数据**：`fastapi-app/data/chroma/`（或 `data/vector_store.json`）
3. **上传文件**：`fastapi-app/files/cover/` 与 `fastapi-app/files/image/`

恢复时按相同目录还原并重启服务；若 `APP_SECRET_KEY` 变更，所有用户需重新登录。

---

## 七、上线前必做加固（当前代码未实现）

请按 [`REMEDIATION_PLAN.md`](./REMEDIATION_PLAN.md) 完成 P0/P1 项后再开放公网访问，至少包括：

- [ ] 容器化与可重复构建（Dockerfile + Compose）
- [ ] 结构化日志落盘 + 轮转 + 请求 ID
- [ ] 健康检查 `/healthz` + 指标采集 + 告警
- [ ] Token 吊销/登出接口
- [ ] pytest 自动化测试 + CI 门禁
- [ ] 修改种子账号默认口令

---

## 八、常见问题

**Q：首次启动很慢（约 40 秒）？**
A：SQLite 演示模式首次启动会建表、灌入 43 本书/16 个书架/5 条公告并重建 Chroma 向量索引，属正常；后续启动会快很多。

**Q：重启后所有账号 token 失效？**
A：说明 `APP_SECRET_KEY` 命中占位黑名单或留空，系统使用了随机临时密钥。配置固定强密钥即可解决。

**Q：前端请求被浏览器 CORS 拦截？**
A：把前端真实源（协议+域名+端口）加入 `ALLOWED_ORIGINS`，并同步设置 `SERVER_HOST`。

**Q：没有大模型 Key 能用吗？**
A：可以。系统自动降级为本地规则引擎 + 本地向量检索，所有接口照常返回有意义的业务结果。
