# -*- coding: utf-8 -*-
"""给 defects.md 每条缺陷补「修复状态」行（幂等：已有标记则替换，不重复插入）。

运行: python docs/testing/scripts_mark_fixed.py
"""
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.join(HERE, "defects.md")
MARK = "🔧 **修复**"

# 状态：FIXED / PART（部分修复）/ DESIGN（修复 + 设计变更）/ NEW（修复过程中新发现）
STATUS = {
    "DEF-001": ("FIXED", "settings.py 把仓库示例值与 `.env.example` 占位值都列入黑名单，命中即改用随机临时密钥并打告警",
                "回归 DEF-001a/b/c：两把仓库明文密钥离线签的 admin token 均 401，服务端自签 token 正常 200"),
    "DEF-002": ("FIXED", "bootstrap.migrate_plaintext_passwords 启动时把 `明文/plain:` 统一升级为 pbkdf2_sha256；新增管理员必须显式给 ≥6 位口令",
                "回归 DEF-002a：sys_admin + app_user 非 pbkdf2 行数 = 0；DEF-002b 空口令 → 400「管理员密码至少 6 位」"),
    "DEF-003": ("FIXED", "游客按 `X-Visitor-Id`（crypto.randomUUID）分桶，`_scope()` 拒绝匿名读他人会话；后端不再落到 userId=0 共享桶",
                "回归 DEF-003：访客 A 读到自己，B 与匿名均读不到（askMs 19s）"),
    "DEF-004": ("FIXED", "`/agent/logs/all` 挂 `require_admin` 且 runId 必填",
                "回归 DEF-004 匿名 401、DEF-004b 管理员按真实 runId 拉到 6 节点全链路"),
    "DEF-005": ("FIXED", "关键词过滤下推到 SQL `filter(...).count()` 之后再分页",
                "回归 DEF-005：total=8/pages=3 与列表一致；DEF-005b 带关键词 total==命中数"),
    "DEF-006": ("DESIGN", "写入口 need_number 直接 400 拒越界；读出口 clamp_float(0,5) 兜底；**取消 `book.rating` 回写**，改为读时把「编辑基线 + 读者均分」按人数加权合成（新增 userRating / userRatingCount 三口径）",
                "数据修复 scripts_data_fix.py 按 seed_data 恢复 23 本（book#3 51.75→4.4，pages 交叉校验，二次 dry-run 全 0 项）；回归 DEF-006a/b/c"),
    "DEF-007": ("FIXED", "MarkdownView 改白名单 sanitize（标签/属性/URL 协议）+ 用户输入按纯文本渲染，不再 v-html 原始串",
                "回归 XSS 探针：`<img onerror>` 不再执行，入库前已被清洗；历史 1 条含标签短评已洗"),
    "DEF-008": ("FIXED", "need_id / need_number 统一收口，异常处理器不再透出 Python 文本",
                "回归 DEF-008：非法 bookId → 400「图书ID不合法」；DEF-026b 路径参数 → 400 带中文 msg"),
    "DEF-009": ("FIXED", "Prompts.vue 重写（模板取值与提交结构对齐后端），管理端新增菜单项",
                "浏览器实测 /manager/prompts：渲染正常，`/prompt/list` + `/prompt/defaults` 各一次，按钮为 刷新/恢复内置内容/保存模板"),
    "DEF-010": ("FIXED", "require_reader 拒绝 admin（提示「管理员账号为只读预览」），token 载荷带 role 并在解析处校验",
                "回归 DEF-010：admin token 用书架接口 → 401"),
    "DEF-011": ("FIXED", "CORS 改 `settings.ALLOWED_ORIGINS` 白名单 + `allow_credentials=False`（凭证走 `token` 头，不用 Cookie）",
                "回归 DEF-011 白名单外 Origin 不回显；DEF-011b 白名单内精确回显（credentials 为 null 属设计选择，非缺陷）"),
    "DEF-012": ("PART", "上传目录不再静态挂载；`/files/**` 走 HMAC 签名（media_sign/media_ok），列表接口返回签名链接。取舍：签名链接有时效，外链复制到其他站点会失效",
                "回归 DEF-012：无签名取原图 → code 403；DEF-012c `/book/vector/stats` 不再匿名可见"),
    "DEF-013": ("FIXED", "save_reading_plan 内 totalMinutes = Σnormalize_tasks(...).minutes，为空才退化 days×dailyMinutes",
                "回归 DEF-013：plan#27 totalMinutes=742 == 14 个任务分钟和 742"),
    "DEF-014": ("FIXED", "路由守卫改为「子路由 roles 优先于父级」，管理员误入读者页时提示并弹回管理端",
                "浏览器实测：admin 访问 /front/shelf、/front/camera 均落回 /manager/dashboard，无 401 踢出"),
    "DEF-015": ("FIXED", "BookDrawer 的 `v-if=\"isReader\"` 补调用括号，条件不再恒真",
                "浏览器实测游客态抽屉只展示只读信息；顺带修掉该文件一处模板缺引号导致的整站构建失败"),
    "DEF-016": ("FIXED", "17 个页面统一 `try/catch/finally`，`ElMessageBox.confirm` 一律 `.then(()=>true).catch(()=>false)` 分离「取消」；AgentLogs/LlmConfig/ManagerLayout 本轮补齐",
                "浏览器实测各页 `__qa.errs` 无 unhandledrejection；Prompts 取消、清空 Key 取消均静默返回"),
    "DEF-017": ("FIXED", "`GET /settings` 暴露 minUsernameLen/minPasswordLen/planMaxDays；新增 utils/rules.js 规则工厂（LIMITS reactive + 幂等 loadLimits）",
                "登录页 labels 显示「账号（≥3 位）／密码（≥6 位）」，填 ab/123 提交被前端标红拦截；回归 DEF-017"),
    "DEF-018": ("FIXED", "refs 持久化 cards/image/plan/engine/costMs/nodes，读取时 _hydrate 还原绝对链接；前端 fromHistory 全量映射，并诚实标注「历史回显（完整节点链路不入库，仅保留结果）」",
                "浏览器实测：真实提问后刷新，卡片 6 张、`耗时 169.95s`、链路行、引擎徽章全部还原（修复前 hasRecs=0/hasTrace=0）"),
    "DEF-019": ("FIXED", "TraceSteps 的 totalMs 与每步耗时统一走 utils/format.fmtMs",
                "实测显示 `· 共 169.92s`，DOM 内不再有 4 位以上裸毫秒数"),
    "DEF-020": ("FIXED", "Plans.vue 目标输入框改 `@keydown.enter.exact.prevent`，与 Assistant 一致",
                "浏览器实测 textarea 内换行不再触发 /plan/generate"),
    "DEF-021": ("FIXED", "去掉 onMounted 内显式 searchBooks 与 remote 首帧的重复调用",
                "网络计数实测：/front/plans、/front/hall、/manager/books 各只发 1 次 `/book/selectPage`"),
    "DEF-022": ("FIXED", "书架 KPI 由后端全量口径返回 total/avgRating/avgProgress/ratedCount，前端只展示",
                "回归 DEF-022 + 实测页面「4.59 我的均分（7 本已评）／58% 平均进度」"),
    "DEF-023": ("FIXED", "大屏「书架状态分布」与「阅读计划状态分布」拆成两张独立饼图，数据源分离",
                "浏览器实测 Dashboard 两张卡并存、6 个 canvas 正常渲染、无 console error"),
    "DEF-024": ("FIXED", "接口文档改 `window.open(BASE_URL + '/docs', '_blank', 'noopener')`",
                "浏览器实测 ManagerLayout.openDocs，不再走前端路由落 404"),
    "DEF-025": ("FIXED", "显式导入 ChatDotRound",
                "构建通过，控制台无「Failed to resolve component」"),
    "DEF-026": ("FIXED", "注册 404/异常处理器，统一返回 `{code:\"404\",msg:\"接口不存在\"}`；前端拦截器不再静默",
                "回归 DEF-026 未知路径 404 统一响应体；前端 /zzz-not-exist 渲染 NotFound 视图"),
    "DEF-027": ("FIXED", "多模态错误文案改业务语言，不回显服务器绝对路径",
                "回归 DEF-027：msg 仅「参数校验失败: file Field required」，正则扫不到盘符路径"),
    "DEF-028": ("FIXED", "新增 common/ratelimit.py，按账号名滑动窗口计数，超限 429",
                "回归 DEF-028（账号名随机后缀，避开上一轮冷却窗口）：codes = 401×5 → 429"),
    "DEF-029": ("FIXED", "改密 / 新增读者 / 管理员重置口令三处统一走 MIN_PASSWORD_LEN；ManagerLayout 改密弹窗接入同一 rules 并补「确认新密码」",
                "回归 DEF-029（1 位新密码 → 400）、DEF-029b（弱口令读者 → 400）"),
    "DEF-030": ("FIXED", "后端 clean_text/truncate 统一清洗入库文本（含 HTML 标签剥离 + 120 字上限），不再只靠前端",
                "回归 DEF-030：超长含标签短评入库后长度 120、值无标签；历史脏数据已清洗"),
    "DEF-031": ("FIXED", "compress_insight 先按内容归一化查重再写，命中则更新而非新增",
                "回归 DEF-031：连续两轮同问题后 `memory_record` 无重复条目"),
    "DEF-032": ("FIXED", "新增 utils/pending.js：已耗时计时、阶段文案、取消（AbortController）；agent 类接口独立 300s 超时",
                "浏览器实测：提问后出现「Agent 协作中（大模型 GLM-5.3）… 已耗时 Ns ／ 取消本次」，169.95s 正常返回"),
    "DEF-033": ("FIXED", "Camera 上传失败清空预览并 revoke objectURL，补「上传中」态",
                "浏览器实测 /front/camera 渲染与按钮态正常，DOM 无失效 img（brokenImgs=0）"),
    "DEF-034": ("FIXED", "封面抓取返回逐本成功/失败与原因列表，前端展示失败计数与原因，不再恒显 100%/空闲",
                "浏览器实测 /manager/files 三块状态卡 + `/book/cover/status`；Files 顶部告警说明 SERVER_HOST 部署风险"),
    "DEF-035": ("DESIGN", "**二次修复**：上一版用 len(books) 覆写正文数字，等于把模型诚实的「推荐 2 本」篡改成「6 本」，比原缺陷更糟。现改为 retriever 用 tools.wanted_book_count() 解析「3 本/两本/五部」并按需裁剪 top_k（大模型重排同用该数量），reviewer.reconcile 反向裁剪卡片，仅候选不足时才下调正文数字",
                "回归 DEF-035（断言已收紧为「卡片数 == 用户请求本数」）；单测 wanted_book_count → [3,2,5,0,10,0]"),
    "DEF-036": ("FIXED", "取消打卡给出「已取消打卡」反馈并同步进度条",
                "浏览器实测 /front/plans 打卡/取消按钮与进度联动"),
    "DEF-037": ("FIXED", "新增 CAPABILITY_TEXT 独立映射，去掉 `INTENT_TEXT[key] || DegradeLabel[key]` 的死分支",
                "浏览器实测降级策略表首行「意图路由 / LLM 结构化输出」，无未定义标签"),
    "DEF-038": ("FIXED", "estimate_tokens 按 CJK 与非 CJK 分别估算，不再把字符数当 token 数",
                "代码级验证 + 回归脚本未再出现 tokens==字符数 的样本"),
    "DEF-039": ("FIXED", "`/chat/trend` 收敛为 require_admin，并改为单条 group by + 补齐整段日期",
                "回归 DEF-039 匿名 401、DEF-039b days=7 返回 7 个数据点"),
    "DEF-040": ("FIXED", "embedding.engine_info() 统一给 display（模型名 · 供应商），AgentStats/Files 都读 embedInfo",
                "浏览器实测显示「Qwen/Qwen3-Embedding-8B · api.siliconflow.cn」+ 远端标签 + 上次模式"),
}

ROW_RE = re.compile(r"^\| (DEF-0\d\d) \|")


def main():
    lines = open(DOC, encoding="utf-8").read().split("\n")
    out, hit, pending = [], 0, set(STATUS)
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^### (DEF-0\d\d)\b", line)
        if m:
            out.append(line)
            # 跳过已存在的标记行（含其后续紧跟的一行）
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if MARK in nxt:
                i += 2
                continue
            cid = m.group(1)
            if cid in STATUS:
                kind, fix, proof = STATUS[cid]
                prefix = {"FIXED": "已修复", "PART": "部分修复", "DESIGN": "已修复（含设计变更）"}[kind]
                out.append(f"> {MARK}：**{prefix}** — {fix}  ")
                out.append(f"> **回归**：{proof}")
                hit += 1
                pending.discard(cid)
            i += 1
            continue
        r = ROW_RE.match(line)
        if r and r.group(1) in STATUS:
            cid = r.group(1)
            kind, fix, proof = STATUS[cid]
            prefix = {"FIXED": "已修复", "PART": "部分修复", "DESIGN": "已修复（含设计变更）"}[kind]
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            cells.append(f"**{prefix}**：{fix}")
            out.append("| " + " | ".join(cells) + " |")
            pending.discard(cid)
            hit += 1
            i += 1
            continue
        out.append(line)
        i += 1

    # P3 表格补表头列
    for idx, ln in enumerate(out):
        if ln.startswith("| ID | 位置 | 问题 | 建议 |"):
            out[idx] = "| ID | 位置 | 问题 | 建议 | 修复状态 |"
        elif ln.startswith("| --- | --- | --- | --- |") and idx > 0 and "修复状态" in out[idx - 1]:
            out[idx] = "| --- | --- | --- | --- | --- |"

    text = "\n".join(out)
    open(DOC, "w", encoding="utf-8").write(text)
    print("已标注条目:", hit)
    print("未匹配到标题的 ID（需人工确认）:", sorted(pending) or "无")


if __name__ == "__main__":
    main()
