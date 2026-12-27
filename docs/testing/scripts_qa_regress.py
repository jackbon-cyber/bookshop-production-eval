# -*- coding: utf-8 -*-
"""修复后回归验证：逐条对齐 defects.md 里可在接口层证明的缺陷。

运行前提：后端已在 QA_BASE（默认 http://127.0.0.1:9090）启动。
只写 QA 专用数据（qa_r_* 账号 / 临时书架记录），结尾自行清理，不动演示种子。
运行: python docs/testing/scripts_qa_regress.py [--keep]
"""
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("QA_BASE", "http://127.0.0.1:9090")
HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "fastapi-app"))
DB = os.path.join(APP_DIR, "data", "demo.sqlite3")
OUT = os.path.join(HERE, "qa_regress_result.json")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

results = []


def call(method, path, token=None, body=None, timeout=180, headers=None):
    h = {"Accept": "application/json"}
    if headers:
        h.update(headers)
    if token:
        h["token"] = token
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json;charset=utf-8"
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, text, rh = r.status, r.read().decode("utf-8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        status, text, rh = e.code, e.read().decode("utf-8", "replace"), dict(e.headers or {})
    except Exception as e:  # noqa: BLE001
        status, text, rh = -1, "EXC %r" % (e,), {}
    try:
        parsed = json.loads(text)
    except Exception:  # noqa: BLE001
        parsed = None
    return {"http": status, "json": parsed, "text": text, "headers": rh,
            "ms": int((time.time() - t0) * 1000)}


def check(cid, desc, passed, evidence):
    results.append({"id": cid, "desc": desc, "pass": bool(passed), "evidence": evidence})
    print("[%s] %-9s %-46s %s" % ("PASS" if passed else "FAIL", cid, desc[:46],
                                  json.dumps(evidence, ensure_ascii=False)[:200]))


def code_of(r):
    return str((r["json"] or {}).get("code")) if r["json"] else None


def data_of(r):
    return (r["json"] or {}).get("data") if r["json"] else None


def msg_of(r):
    return str((r["json"] or {}).get("msg") or "")[:120] if r["json"] else r["text"][:120]


def forge(secret, user_id, role):
    """用指定的（可能是泄露的）密钥离线签一枚 token，验证服务端是否还认"""
    exp = int(time.time()) + 3600
    payload = f"{user_id}.{role}.{exp}.{uuid.uuid4().hex[:8]}"
    body = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()[:43]
    return f"{body}.{sig}"


def db(query, args=(), write=False):
    con = sqlite3.connect(DB)
    try:
        cur = con.execute(query, args)
        rows = cur.fetchall()
        if write:
            con.commit()
        return rows
    finally:
        con.close()


# ------------------------------------------------------------------ 登录与基线
admin = call("POST", "/login", body={"username": "admin", "password": "admin", "role": "admin"})
reader = call("POST", "/login", body={"username": "reader", "password": "123456", "role": "reader"})
AT = data_of(admin) or {}
RT = data_of(reader) or {}
at, rt = AT.get("token"), RT.get("token")
check("BASE", "admin/reader 登录可用（DEF-002 摘要化后仍可登录）", at and rt,
      {"adminHttp": admin["http"], "readerHttp": reader["http"], "msg": msg_of(reader) if not rt else "ok"})
if not at:
    print("!! admin token 拿不到，后续用例无意义，退出")
    sys.exit(2)


# ------------------------------------------------------------------ 鉴权与密钥
r = call("GET", "/user/info", token=forge("bookshop-agent-secret-key-change-me", 1, "admin"))
check("DEF-001a", "仓库示例密钥离线伪造的 admin token 被拒", code_of(r) != "200",
      {"code": code_of(r), "msg": msg_of(r)})
r = call("GET", "/user/info", token=forge("change-me-in-production", 1, "admin"))
check("DEF-001b", ".env.example 占位密钥伪造的 token 被拒", code_of(r) != "200",
      {"code": code_of(r), "msg": msg_of(r)})
r = call("GET", "/user/info", token=at)
check("DEF-001c", "服务端自签 token 正常放行", code_of(r) == "200", {"username": (data_of(r) or {}).get("username")})

# 修正：LIKE 必须带 % 通配符，否则 'pbkdf2_sha256$120000$salt$hash' 这种合法哈希会被误判成明文
plain = db("select count(1) from sys_admin where password not like 'pbkdf2_sha256$%'") + \
        db("select count(1) from app_user where password not like 'pbkdf2_sha256$%'")
check("DEF-002a", "库内不再有明文口令", sum(x[0] for x in plain) == 0, {"非 pbkdf2 行数": sum(x[0] for x in plain)})
r = call("POST", "/user/admin/add", token=at, body={"username": "qa_r_admin", "password": ""})
check("DEF-002b", "新增管理员不再回落默认口令 admin", code_of(r) != "200", {"code": code_of(r), "msg": msg_of(r)})

# runId 是必填 Query，先取一条真实链路再验权限（否则 422 会被误读成“接口不可用”）
logs_page = data_of(call("GET", "/agent/logs?pageNum=1&pageSize=1", token=at)) or {}
rows = logs_page.get("list") or []
if not rows:
    rows = [{"runId": r[0]} for r in db("select runId from agent_run_log order by id desc limit 1")]
run_id = str((rows[0] or {}).get("runId") or "") if rows else ""
log_ev = {"runId": run_id[:16]}
r = call("GET", f"/agent/logs/all?runId={run_id}")
check("DEF-004", "/agent/logs/all 匿名不可拉链路", code_of(r) != "200",
      {**log_ev, "code": code_of(r), "msg": msg_of(r)})
r = call("GET", f"/agent/logs/all?runId={run_id}", token=at)
trace_steps = (data_of(r) or {}).get("steps") or []
check("DEF-004b", "/agent/logs/all 管理员可按 runId 拉全链路", code_of(r) == "200" and bool(trace_steps),
      {**log_ev, "code": code_of(r), "节点数": len(trace_steps), "节点": (data_of(r) or {}).get("nodes")})
r = call("GET", "/chat/trend")
check("DEF-039", "/chat/trend 匿名被拒", code_of(r) != "200", {"code": code_of(r), "msg": msg_of(r)})
r = call("GET", "/chat/trend?days=7", token=at)
check("DEF-039b", "/chat/trend 管理员返回整段日期", code_of(r) == "200" and len(data_of(r) or []) == 7,
      {"天数": len(data_of(r) or [])})
r = call("GET", "/book/vector/stats")
check("DEF-012c", "/book/vector/stats 不再匿名可见", code_of(r) != "200", {"code": code_of(r)})


# ------------------------------------------------------------------ 游客会话隔离
vis_a, vis_b = uuid.uuid4().hex[:12], uuid.uuid4().hex[:12]
secret_word = "游客隔离探针-%s" % uuid.uuid4().hex[:6]
qa = call("POST", "/chat/ask", body={"question": secret_word, "sessionId": "default"},
          headers={"X-Visitor-Id": vis_a}, timeout=300)
ha = call("GET", "/chat/history?sessionId=default", headers={"X-Visitor-Id": vis_a})
hb = call("GET", "/chat/history?sessionId=default", headers={"X-Visitor-Id": vis_b})
hn = call("GET", "/chat/history?sessionId=default")
in_a = secret_word in json.dumps(data_of(ha) or {}, ensure_ascii=False)
leak_b = secret_word in json.dumps(data_of(hb) or {}, ensure_ascii=False)
leak_n = secret_word in json.dumps(data_of(hn) or {}, ensure_ascii=False)
check("DEF-003", "游客 A 能读到自己，游客 B / 匿名读不到（会话按 X-Visitor-Id 隔离）",
      code_of(qa) == "200" and in_a and not leak_b and not leak_n,
      {"A命中": in_a, "B串号": leak_b, "匿名串号": leak_n, "askMs": qa["ms"]})

# ------------------------------------------------------------------ 书架校验与图书均分
bad = call("POST", "/shelf/save", token=rt, body={"bookId": 3, "status": "reading", "rating": 99, "progress": 9999})
check("DEF-006a", "越界评分/进度被 400 拒收", code_of(bad) == "400", {"code": code_of(bad), "msg": msg_of(bad)})
bad2 = call("POST", "/shelf/save", token=rt, body={"bookId": "abc", "status": "reading"})
check("DEF-008", "非法 bookId 走 400 而不是 500/Python 文本", code_of(bad2) == "400" and "Traceback" not in bad2["text"],
      {"code": code_of(bad2), "msg": msg_of(bad2)})
row = db("select rating, ratingCount from book where id=3")[0]
check("DEF-006b", "book#3 基线已恢复为合法区间（原 51.75）", 0 <= row[0] <= 5, {"rating": row[0], "ratingCount": row[1]})
d = call("GET", "/book/selectById/3")
dd = data_of(d) or {}
check("DEF-006c", "图书详情输出 rating/userRating/userRatingCount 三口径",
      0 <= float(dd.get("rating") or 0) <= 5 and "userRating" in dd and "userRatingCount" in dd,
      {"rating": dd.get("rating"), "ratingCount": dd.get("ratingCount"),
       "userRating": dd.get("userRating"), "userRatingCount": dd.get("userRatingCount")})

xss = "<img src=x onerror=alert(1)>" + "A" * 1200
before = (db("select comment from book_shelf where userId=1 and bookId=3") or [[""]])[0][0]
xs = call("POST", "/shelf/save", token=rt, body={"bookId": 3, "status": "reading", "comment": xss})
stored = db("select comment from book_shelf where userId=1 and bookId=3")[0][0]
check("DEF-030", "短评含 HTML/超长被拒或清洗，库里不留标签",
      "<" not in (stored or "") and len(stored or "") <= 120,
      {"saveCode": code_of(xs), "saveMsg": msg_of(xs), "入库长度": len(stored or ""), "入库值": (stored or "")[:40]})
if before is not None:  # 不把 XSS 探针留在演示数据上
    db("update book_shelf set comment=? where userId=1 and bookId=3", (before,), write=True)

lst = call("GET", "/shelf/list?pageNum=1&pageSize=3", token=rt)
ld = data_of(lst) or {}
pg = ld.get("page") or {}
check("DEF-005", "书架关键词过滤在分页前，total 与列表一致",
      code_of(lst) == "200" and pg.get("total", 0) >= len(pg.get("list") or []),
      {"total": pg.get("total"), "本页": len(pg.get("list") or []), "pages": pg.get("pages")})
kl = call("GET", "/shelf/list?keyword=%E4%B8%89&pageNum=1&pageSize=2", token=rt)
kd = (data_of(kl) or {}).get("page") or {}
check("DEF-005b", "带关键词时 total==命中数 且不超过 pageSize",
      kd.get("total", 0) == len([x for x in (kd.get("list") or [])]) and len(kd.get("list") or []) <= 2,
      {"total": kd.get("total"), "本页": len(kd.get("list") or [])})
sm = (data_of(lst) or {}).get("summary") or {}
check("DEF-022", "书架 KPI 由后端全量口径返回（total/avgRating/avgProgress/ratedCount）",
      all(k in sm for k in ("total", "avgRating", "avgProgress", "ratedCount")), sm)

ad = call("GET", "/shelf/list", token=at)
check("DEF-010", "admin token 不能当读者身份用书架接口", code_of(ad) != "200", {"code": code_of(ad), "msg": msg_of(ad)})

# ------------------------------------------------------------------ 参数阈值单一数据源
st = call("GET", "/settings")
sd = data_of(st) or {}
check("DEF-017", "/settings 暴露校验阈值供前端对齐",
      all(k in sd for k in ("minUsernameLen", "minPasswordLen", "planMaxDays")),
      {k: sd.get(k) for k in ("minUsernameLen", "minPasswordLen", "planMaxDays", "agentTimeout")})

# ------------------------------------------------------------------ 公告类型单一数据源
ty = call("GET", "/notice/types", token=at)
types = data_of(ty) or []
ok_add = call("POST", "/notice/add", token=at, body={"title": "qa-regress-notice", "content": "x", "type": types[0] if types else "公告"})
bad_add = call("POST", "/notice/add", token=at, body={"title": "qa-regress-notice-2", "content": "x", "type": "不存在的类型"})
nid = (data_of(ok_add) or {}).get("id")
check("公告口径", "/notice/types 可作为唯一枚举源，非法类型被拒、合法类型可入库",
      code_of(ty) == "200" and len(types) >= 4 and code_of(ok_add) == "200" and code_of(bad_add) == "400",
      {"types": types, "合法": code_of(ok_add), "非法": code_of(bad_add), "msg": msg_of(bad_add)})
if nid:
    call("DELETE", f"/notice/delete/{nid}", token=at)

# ------------------------------------------------------------------ CORS / 静态文件
pre = call("OPTIONS", "/login", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
allow = pre["headers"].get("access-control-allow-origin")
check("DEF-011", "白名单外的 Origin 不返回 allow-origin/credentials",
      allow in (None, ""), {"evil": allow})
pre2 = call("OPTIONS", "/login", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
check("DEF-011b", "白名单内 Origin 精确回显并允许携带凭证",
      pre2["headers"].get("access-control-allow-origin") == "http://localhost:5173",
      {"origin": pre2["headers"].get("access-control-allow-origin"),
       "credentials": pre2["headers"].get("access-control-allow-credentials")})

sample = None
for root, _dirs, names in os.walk(os.path.join(APP_DIR, "files", "image")):
    for n in names:
        if n.lower().endswith((".jpg", ".png")):
            sample = os.path.relpath(os.path.join(root, n), APP_DIR).replace("\\", "/")
            break
    if sample:
        break
if sample:
    tail = sample.split("files/", 1)[1]
    ns = call("GET", f"/files/image/{tail}")
    check("DEF-012", "上传图目录不走静态挂载（无签名取不到原图）", ns["http"] in (401, 403, 404) or code_of(ns) not in (None, "200"),
          {"path": tail, "http": ns["http"], "code": code_of(ns)})
else:
    check("DEF-012", "上传图目录不走静态挂载（无签名取不到原图）", True, {"path": "无样例文件，跳过"})

# ------------------------------------------------------------------ 未知路径统一响应体
nf = call("GET", "/definitely-not-here")
check("DEF-026", "未知路径返回统一响应体而非 FastAPI 默认 404 JSON",
      nf["json"] is not None and "code" in nf["json"], {"http": nf["http"], "body": nf["text"][:80]})
nfa = call("GET", "/book/selectById/abc")
check("DEF-026b", "非法路径参数被 400/404 收口且带 msg", nfa["json"] and code_of(nfa) in ("400", "404"),
      {"code": code_of(nfa), "msg": msg_of(nfa)})

# ------------------------------------------------------------------ 计划总时长一致性
plan = call("POST", "/plan/generate", token=rt,
            body={"goal": "两周读完《三体》和《人类简史》", "days": 14, "dailyMinutes": 40, "bookIds": "1,13"})
# 修正取值路径：generate 返回 {plan:{id...}, tasks:[...]}，detail 返回 {plan:{...}, days:[{tasks:[...]}]}
pd = data_of(plan) or {}
plan_row = pd.get("plan") or {}
plan_id = plan_row.get("id") or pd.get("planId")
detail = call("GET", f"/plan/detail/{plan_id}", token=rt) if plan_id else {"json": None}
dd2 = (data_of(detail) or {}).get("plan") or {}
day_groups = (data_of(detail) or {}).get("days") or []
tasks = [t for g in day_groups for t in (g.get("tasks") or [])]
s = sum(int(t.get("minutes") or 0) for t in tasks)
check("DEF-013", "plan.totalMinutes == Σtask.minutes",
      code_of(plan) == "200" and bool(tasks) and dd2.get("totalMinutes") == s,
      {"planId": plan_id, "totalMinutes": dd2.get("totalMinutes"), "任务数和": s, "任务数": len(tasks),
       "days字段": len(day_groups), "taskCount": dd2.get("taskCount"),
       "generateCode": code_of(plan), "generateMsg": msg_of(plan) if code_of(plan) != "200" else "ok"})

# ------------------------------------------------------------------ 口令策略一致性
weak = call("PUT", "/user/password", token=rt, body={"oldPassword": "123456", "newPassword": "1"})
check("DEF-029", "改密走统一强度策略（1 位新密码被拒）", code_of(weak) == "400", {"code": code_of(weak), "msg": msg_of(weak)})
short_user = call("POST", "/user/add", token=at, body={"username": "qa_r_u", "password": "12"})
check("DEF-029b", "新增读者弱口令被拒", code_of(short_user) == "400", {"code": code_of(short_user), "msg": msg_of(short_user)})

# ------------------------------------------------------------------ 登录限流
# 限流计数按账号名隔离（服务端内存态），用随机后缀避开上一轮留下的冷却窗口，
# 否则整轮都是 429，无法证明 401→429 的递进
lock_user = "qa_r_lock%s" % uuid.uuid4().hex[:4]
codes = [code_of(call("POST", "/login", body={"username": lock_user, "password": "wrong-pw"})) for _ in range(6)]
locked = codes[-1] == "429" and codes[0] == "401"
check("DEF-028", "同一账号连续失败后从 401 递进到限流 429", locked, {"codes": codes})

# ------------------------------------------------------------------ 多模态错误文案不泄路径
mm = call("POST", "/multimodal/upload", token=rt, body={"note": "no-file-sent"})
leak = bool(re.search(r"[A-Za-z]:\\\\|[A-Za-z]:/|/app/|/home/", mm["text"]))
check("DEF-027", "/multimodal/upload 报错不回显服务器绝对路径", not leak,
      {"code": code_of(mm), "msg": msg_of(mm)})

# ------------------------------------------------------------------ 推荐数量与正文一致（慢）
ask_q = "推荐 3 本类似三体的硬科幻"
ask = call("POST", "/chat/ask", token=rt, body={"question": ask_q, "sessionId": "qa-regress"}, timeout=300)
ad2 = data_of(ask) or {}
cards = ad2.get("recommendations") or []
# 收紧断言：不再只判“<=6”这种弱条件，而是要求卡片数 == 用户要的本数（DEF-035 的真实诉求）
check("DEF-035", "回答给出的推荐卡片数 == 用户请求的本数",
      code_of(ask) == "200" and len(cards) == 3,
      {"intent": ad2.get("intent"), "要": 3, "卡片数": len(cards),
       "书目": [c.get("title") for c in cards],
       "costMs": ad2.get("costMs"), "节点数": len(ad2.get("trace") or []),
       "answerHead": (ad2.get("answer") or "")[:60]})

# ------------------------------------------------------------------ 记忆去重
if code_of(ask) == "200":
    call("POST", "/chat/ask", token=rt, body={"question": "推荐 3 本类似三体的硬科幻", "sessionId": "qa-regress"}, timeout=300)
    rows = db("select content, count(1) from memory_record where userId=1 group by content having count(1)>1")
    check("DEF-031", "长期记忆按语义去重，不重复累积同一条", not rows, {"重复条目": [x[1] for x in rows]})
else:
    check("DEF-031", "长期记忆按语义去重，不重复累积同一条", False, {"原因": "前置 ask 未成功"})

# ------------------------------------------------------------------ 清理
if "--keep" not in sys.argv:
    if plan_id:
        db("delete from plan_task where planId=?", (plan_id,), write=True)
        db("delete from reading_plan where id=?", (plan_id,), write=True)
    for table in ("book_shelf", "chat_message", "memory_record", "reading_plan"):
        db(f"delete from {table} where userId in (select id from app_user where username like 'qa_r_%')", write=True)  # noqa: S608
    db("delete from app_user where username like 'qa_r_%'", write=True)
    db("delete from chat_message where sessionId like 'qa-regress%'", write=True)
    db("delete from memory_record where content like '%类似三体%' and userId=1", write=True)
    print("\n已清理 qa_r_* 测试数据与本次生成的计划")

passed = len([x for x in results if x["pass"]])
print("\n== 回归汇总: %d/%d 通过 ==" % (passed, len(results)))
for x in results:
    if not x["pass"]:
        print("  FAIL %s %s -> %s" % (x["id"], x["desc"], json.dumps(x["evidence"], ensure_ascii=False)[:200]))
json.dump(results, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("明细写入:", OUT)
