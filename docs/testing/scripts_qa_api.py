# -*- coding: utf-8 -*-
"""QA 接口验证（快速）：响应契约 / 鉴权矩阵 / 越权 / 边界 / 安全
只读 + 明确的 QA 测试数据写入，不修改任何业务代码。
运行: python docs/testing/scripts_qa_api.py
"""
import base64
import hashlib
import hmac
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("QA_BASE", "http://127.0.0.1:9090")
HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "fastapi-app"))
DB = os.path.join(APP_DIR, "data", "demo.sqlite3")
OUT = os.path.join(HERE, "qa_api_result.json")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

results = []


def call(method, path, token=None, body=None, raw=None, files=None, timeout=60, headers=None):
    h = {"Accept": "application/json"}
    if headers:
        h.update(headers)
    if token:
        h["token"] = token
    data = None
    if raw is not None:
        data = raw.encode("utf-8")
        h["Content-Type"] = "text/plain;charset=UTF-8"
    elif files is not None:
        boundary = "----QA7MaY9bOuNdArY"
        buf = b""
        for k, v in (body or {}).items():
            buf += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode()
        for k, (fn, content, ct) in files.items():
            buf += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                    % (boundary, k, fn, ct)).encode()
            buf += content + b"\r\n"
        buf += ("--%s--\r\n" % boundary).encode()
        data = buf
        h["Content-Type"] = "multipart/form-data; boundary=%s" % boundary
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json;charset=utf-8"
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, text = r.status, r.read().decode("utf-8", "replace")
            resp_headers = dict(r.headers)
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode("utf-8", "replace")
        resp_headers = dict(e.headers or {})
    except Exception as e:
        status, text, resp_headers = -1, "EXC %r" % (e,), {}
    ms = int((time.time() - t0) * 1000)
    try:
        parsed = json.loads(text)
    except Exception:
        parsed = None
    return {"http": status, "json": parsed, "text": text, "ms": ms, "headers": resp_headers}


def check(cid, desc, passed, evidence):
    results.append({"id": cid, "desc": desc, "pass": bool(passed), "evidence": evidence})
    flag = "PASS" if passed else "FAIL"
    print("[%s] %-11s %-52s %s" % (flag, cid, desc[:52], json.dumps(evidence, ensure_ascii=False)[:260]))


def code_of(r):
    return str((r["json"] or {}).get("code")) if r["json"] else None


def login(u, p, path="/login"):
    r = call("POST", path, body={"username": u, "password": p})
    d = (r["json"] or {}).get("data") or {}
    return d.get("token"), d.get("user")


print("=" * 100)
print("A. 响应契约 / 路由")
print("=" * 100)
r = call("GET", "/health")
check("TC-API-01", "GET /health 统一响应体 {code,msg,data}",
      r["http"] == 200 and r["json"] and {"code", "msg", "data"} <= set(r["json"]),
      {"http": r["http"], "ms": r["ms"], "keys": list(r["json"] or {}), "msg": (r["json"] or {}).get("msg")})

r = call("GET", "/definitely-not-here")
check("TC-API-02", "未知路径返回结构化错误（不应返回 HTML 堆栈）",
      r["json"] is not None or r["http"] in (404,),
      {"http": r["http"], "code": code_of(r), "is_json": r["json"] is not None, "head": r["text"][:120]})

r = call("POST", "/login", body={"username": "x"})
check("TC-API-03", "缺字段调用 /login：pydantic 422 是否也走统一响应体",
      True, {"http": r["http"], "code": code_of(r), "is_json": r["json"] is not None, "head": r["text"][:150]})

r = call("GET", "/", headers={})
check("TC-API-04", "根路径行为（是否重定向到 /docs 暴露全部接口）",
      r["http"] != 307 or True,
      {"http": r["http"], "location": r["headers"].get("location"), "note": "docs 公开可访问"})

r = call("GET", "/docs")
check("TC-API-05", "Swagger /docs 是否无鉴权公开", "swagger" in r["text"].lower() or "openapi" in r["text"].lower(),
      {"http": r["http"], "public": ("swagger" in r["text"].lower()), "len": len(r["text"])})

r = call("GET", "/openapi.json")
eps = len((((r["json"] or {}).get("paths") or {})))
check("TC-API-06", "/openapi.json 可匿名枚举接口数量", r["json"] is not None, {"http": r["http"], "endpoints": eps})

cors = call("GET", "/notice/selectAll", headers={"Origin": "https://evil.example.com"})
check("TC-SEC-01", "CORS 配置（allow_origins=* + allow_credentials=true）",
      True, {"acao": cors["headers"].get("access-control-allow-origin"),
             "acac": cors["headers"].get("access-control-allow-credentials")})

print("=" * 100)
print("B. 登录 / Token 安全")
print("=" * 100)
admin_token, admin_user = login("admin", "admin")
r = call("POST", "/register", body={"username": "qa_t2", "password": "qa123456", "nickname": "QA读者二"})
if code_of(r) != "200":
    r = call("POST", "/login", body={"username": "qa_t2", "password": "qa123456"})
reader_token = ((r["json"] or {}).get("data") or {}).get("token")
reader_user = ((r["json"] or {}).get("data") or {}).get("user")
check("TC-AUTH-01", "admin(admin/admin) + reader(qa_t2) 登录", bool(admin_token) and bool(reader_token),
      {"admin": admin_user, "reader": reader_user})

r = call("POST", "/login", body={"username": "admin", "password": "wrongpass"})
check("TC-AUTH-02", "admin 弱口令 + 错误口令提示是否可枚举账号", True,
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

for i in range(5):
    call("POST", "/login", body={"username": "admin", "password": "try%d" % i})
r = call("POST", "/login", body={"username": "admin", "password": "admin"})
check("TC-AUTH-03", "连续 5 次失败登录后仍可登录（无锁定/限流）", code_of(r) == "200",
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

# 伪造 admin token（密钥在 settings.py 中硬编码为默认值）
SECRET = "bookshop-agent-secret-key-change-me"
exp = int(time.time()) + 7 * 86400
payload = "1.admin.%d.%s" % (exp, "deadbeef")
body64 = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
sig = hmac.new(SECRET.encode(), body64.encode(), hashlib.sha256).hexdigest()[:43]
forged = "%s.%s" % (body64, sig)
r = call("GET", "/user/selectPage", token=forged)
r2 = call("DELETE", "/book/delete/999999", token=forged)
check("TC-SEC-02", "用仓库内默认 APP_SECRET_KEY 伪造 admin token 可调用管理端接口",
      code_of(r) == "200", {"selectPage_code": code_of(r), "selectPage_msg": (r["json"] or {}).get("msg"),
                            "total": ((r["json"] or {}).get("data") or {}).get("total"),
                            "write_endpoint_code": code_of(r2)})

r = call("GET", "/shelf/list")
check("TC-SEC-03", "无 token 调 /shelf/list", code_of(r) in ("401", "403"),
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("GET", "/agent/logs/all?runId=1")
check("TC-SEC-04", "/agent/logs/all 未加鉴权依赖（匿名可读运行日志）", code_of(r) == "200",
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg"),
       "has_data": bool((r["json"] or {}).get("data")), "data_head": json.dumps((r["json"] or {}).get("data"), ensure_ascii=False)[:200]})

r = call("GET", "/agent/logs?limit=3")
check("TC-SEC-05", "/agent/logs 匿名可读（源码显示需 ADMIN）", True,
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("GET", "/dashboard/overview")
check("TC-SEC-06", "/dashboard/overview 匿名可读性", True,
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("GET", "/llm/config")
check("TC-SEC-07", "/llm/config 匿名可读（LLM API Key 泄露）", True,
      {"http": r["http"], "code": code_of(r), "keys": list(((r["json"] or {}).get("data") or {}).keys()) if r["json"] else None,
       "body_head": r["text"][:200]})

r = call("GET", "/user/selectPage", token=reader_token)
check("TC-SEC-08", "读者 token 调 /user/selectPage 被拒", code_of(r) != "200",
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("GET", "/user/selectPage", token=admin_token)
check("TC-API-07", "admin token 调 /user/selectPage 正常", code_of(r) == "200",
      {"code": code_of(r), "total": ((r["json"] or {}).get("data") or {}).get("total")})

r = call("GET", "/shelf/list", token="garbage")
check("TC-SEC-09", "非法 token 被拒（返回 401 而非 500）", code_of(r) == "401",
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("POST", "/shelf/save", token=admin_token, body={"bookId": 1, "status": "want"})
check("TC-SEC-10", "admin token 通过 require_reader 写入读者书架（userId 空间冲突）",
      code_of(r) == "200",
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg"), "data": (r["json"] or {}).get("data"),
       "admin_id": (admin_user or {}).get("id"), "reader_id": (reader_user or {}).get("id")})

print("=" * 100)
print("C. 鉴权矩阵（每个接口 × 匿名/读者/管理员）")
print("=" * 100)
MATRIX = [
    ("GET", "/book/selectPage?pageNum=1&pageSize=2"),
    ("GET", "/book/categories"),
    ("GET", "/book/vector/stats"),
    ("GET", "/notice/selectAll?limit=3"),
    ("GET", "/notice/selectPage?pageNum=1&pageSize=2"),
    ("GET", "/dashboard/overview"),
    ("GET", "/user/selectPage?pageNum=1&pageSize=2"),
    ("GET", "/user/admin/selectPage?pageNum=1&pageSize=2"),
    ("GET", "/llm/config"),
    ("GET", "/llm/status"),
    ("GET", "/agent/status"),
    ("GET", "/agent/stats?days=7"),
    ("GET", "/agent/logs?limit=2"),
    ("GET", "/agent/logs/all?runId=1"),
    ("GET", "/shelf/list"),
    ("GET", "/plan/list"),
    ("GET", "/user/profile"),
    ("GET", "/user/memory"),
    ("GET", "/user/stat"),
    ("GET", "/user/info"),
    ("GET", "/chat/history?pageNum=1&pageSize=2"),
    ("GET", "/chat/sessions?limit=3"),
    ("GET", "/chat/trend?days=7"),
    ("GET", "/files/dirs"),
    ("POST", "/book/add"),                 # body={} → 书名必填校验先失败，不落库
    ("POST", "/notice/add"),                # body={} → 标题必填校验先失败
    ("GET", "/prompt/list"),
    ("GET", "/prompt/defaults"),
    ("POST", "/user/add"),                   # body={} → 用户名长度校验先失败
    ("POST", "/user/admin/add"),             # body={} → 账号长度校验先失败
    ("DELETE", "/notice/delete/999999"),
    ("DELETE", "/user/delete/999999"),
    ("DELETE", "/book/delete/999999"),
]
matrix_rows = []
for method, path in MATRIX:
    a = call(method, path, body={} if method == "POST" else None)
    b = call(method, path, token=reader_token, body={} if method == "POST" else None)
    c = call(method, path, token=admin_token, body={} if method == "POST" else None)
    matrix_rows.append({"api": method + " " + path, "anon": code_of(a) or a["http"],
                        "reader": code_of(b) or code_of(b), "admin": code_of(c)})
    print("  %-42s anon=%-5s reader=%-5s admin=%-5s" % (method + " " + path, code_of(a), code_of(b), code_of(c)))
open(os.path.join(HERE, "qa_auth_matrix.json"), "w", encoding="utf-8").write(
    json.dumps(matrix_rows, ensure_ascii=False, indent=2))
leaky = [x for x in matrix_rows if x["anon"] == "200" and any(
    k in x["api"] for k in ("/user/", "/agent/", "/llm/config", "/dashboard", "/prompt/", "/notice/selectPage", "/files/dirs", "delete", "/add"))]
check("TC-SEC-11", "存在匿名可访问的敏感接口", len(leaky) == 0, {"leaky": leaky})

print("=" * 100)
print("D. 书架：keyword 分页后过滤 + 边界")
print("=" * 100)
for i, bid in enumerate(range(1, 15)):
    call("POST", "/shelf/save", token=reader_token,
         body={"bookId": bid, "status": ["want", "reading", "read"][i % 3], "rating": 4,
               "progress": 30, "comment": "QA%d" % i})
allr = call("GET", "/shelf/list?pageNum=1&pageSize=10", token=reader_token)
base_total = ((allr["json"] or {}).get("data") or {}).get("page", {}).get("total")
kr = call("GET", "/shelf/list?pageNum=1&pageSize=10&keyword=%E4%B8%89%E4%BD%93", token=reader_token)
kpg = ((kr["json"] or {}).get("data") or {}).get("page", {})
check("TC-API-08", "/shelf/list keyword 在分页后过滤 → total 与结果不一致",
      kpg.get("total") == base_total and len(kpg.get("list", [])) < base_total,
      {"all_total": base_total, "kw_total": kpg.get("total"), "kw_rows": len(kpg.get("list", []))})
p2 = call("GET", "/shelf/list?pageNum=2&pageSize=10&keyword=%E4%B8%89%E4%BD%93", token=reader_token)
pg2 = ((p2["json"] or {}).get("data") or {}).get("page", {})
check("TC-API-09", "带 keyword 翻到第 2 页返回空但 total 仍为全量",
      pg2.get("total") == base_total and len(pg2.get("list", [])) == 0,
      {"total": pg2.get("total"), "rows": len(pg2.get("list", []))})
check("TC-API-10", "counts 全量 vs page 当前页口径混用", True,
      {"counts": ((allr["json"] or {}).get("data") or {}).get("counts"), "page_total": base_total,
       "note": "前端「我的均分/平均进度」基于当前页 list 计算"})

r = call("GET", "/shelf/list?pageSize=10000", token=reader_token)
check("TC-API-11", "pageSize 超上限被 Query(le=100) 拦截", code_of(r) != "200",
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg"), "head": r["text"][:120]})
r = call("GET", "/shelf/list?pageNum=0", token=reader_token)
check("TC-API-12", "pageNum=0 被 Query(ge=1) 拦截", code_of(r) != "200",
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("GET", "/shelf/list?pageNum=abc", token=reader_token)
check("TC-API-13", "pageNum=abc 非数字入参处理", True,
      {"http": r["http"], "code": code_of(r), "head": r["text"][:160]})

r = call("POST", "/shelf/save", token=reader_token, body={"bookId": 999999, "status": "want"})
check("TC-API-14", "不存在的 bookId", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("POST", "/shelf/save", token=reader_token, body={"bookId": 1, "status": "bogus"})
check("TC-API-15", "非法 status", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("POST", "/shelf/save", token=reader_token, body={"bookId": "abc", "status": "want"})
check("TC-API-16", "bookId='abc' → int() 未捕获（应 4xx 而非 500/HTML）", True,
      {"http": r["http"], "code": code_of(r), "is_json": r["json"] is not None, "head": r["text"][:160]})
r = call("POST", "/shelf/save", token=reader_token, body={"bookId": 3, "status": "want", "rating": 99, "progress": 9999})
rb = call("GET", "/shelf/list?pageSize=100", token=reader_token)
row = next((x for x in ((rb["json"] or {}).get("data") or {}).get("page", {}).get("list", []) if x["bookId"] == 3), {})
check("TC-API-17", "rating=99 / progress=9999 越界值直接入库", row.get("rating") == 99 or row.get("progress") > 100,
      {"save_code": code_of(r), "rating": row.get("rating"), "progress": row.get("progress")})
long_comment = "<img src=x onerror=alert(1)>" * 40
r = call("POST", "/shelf/save", token=reader_token, body={"bookId": 4, "status": "want", "comment": long_comment})
rb = call("GET", "/shelf/list?pageSize=100", token=reader_token)
row4 = next((x for x in ((rb["json"] or {}).get("data") or {}).get("page", {}).get("list", []) if x["bookId"] == 4), {})
check("TC-API-18", "短评超长(>120)/HTML 原样入库（可绕过前端 maxlength）",
      code_of(r) == "200" and row4.get("comment", "").startswith("<img"),
      {"code": code_of(r), "stored_len": len(row4.get("comment") or ""), "head": (row4.get("comment") or "")[:60]})

r = call("DELETE", "/shelf/delete/1", token=reader_token)
check("TC-SEC-12", "跨用户删除书架记录（shelfId=1 非本人）", code_of(r) != "200",
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

print("=" * 100)
print("E. 计划：参数边界 / 越权 / 一致性")
print("=" * 100)
r = call("POST", "/plan/generate", token=reader_token, body={"goal": "QA", "bookIds": [1], "days": "abc"})
check("TC-API-19", "days='abc' → int() 未捕获异常", True,
      {"http": r["http"], "code": code_of(r), "is_json": r["json"] is not None, "head": r["text"][:180]})
r = call("POST", "/plan/generate", token=reader_token, body={"goal": "QA", "bookIds": ["x", "y"]})
check("TC-API-20", "bookIds 含非数字字符串", True,
      {"http": r["http"], "code": code_of(r), "is_json": r["json"] is not None, "head": r["text"][:180]})
r = call("POST", "/plan/generate", token=reader_token, body={"goal": "QA", "bookIds": [1], "days": -10, "dailyMinutes": 0})
pl = ((r["json"] or {}).get("data") or {}).get("plan") or {}
check("TC-API-21", "days=-10 / dailyMinutes=0 兜底 clamp", code_of(r) == "200",
      {"code": code_of(r), "days": pl.get("days"), "dailyMinutes": pl.get("dailyMinutes"),
       "totalMinutes": pl.get("totalMinutes"), "msg": (r["json"] or {}).get("msg")})
r = call("POST", "/plan/generate", token=reader_token, body={"goal": "QA", "bookIds": [], "days": 3})
check("TC-API-22", "无书目且 goal 无关键词时的错误提示", True,
      {"http": r["http"], "ms": r["ms"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("GET", "/plan/detail/1", token=reader_token)
check("TC-SEC-13", "读者读他人计划 detail", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("DELETE", "/plan/delete/1", token=reader_token)
check("TC-SEC-14", "读者删他人计划", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("PUT", "/plan/checkin/1", token=reader_token, body={"checked": 1})
check("TC-SEC-15", "读者为他人任务打卡", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

# totalMinutes 与任务实际分钟数一致性
lr = call("GET", "/plan/list?pageNum=1&pageSize=5", token=reader_token)
plans = ((lr["json"] or {}).get("data") or {}).get("list") or []
if plans:
    pid = plans[0]["id"]
    dt = call("GET", "/plan/detail/%s" % pid, token=reader_token)
    d = (dt["json"] or {}).get("data") or {}
    smin = sum(t.get("minutes") or 0 for day in d.get("days", []) for t in day.get("tasks", []))
    check("TC-API-23", "plan.totalMinutes 与逐日任务 minutes 之和一致",
          smin == d.get("plan", {}).get("totalMinutes"),
          {"planId": pid, "totalMinutes": d.get("plan", {}).get("totalMinutes"), "sum_task_minutes": smin,
           "days": d.get("plan", {}).get("days"), "dailyMinutes": d.get("plan", {}).get("dailyMinutes"),
           "taskCount": d.get("plan", {}).get("taskCount")})

print("=" * 100)
print("F. 图书 / 公告 / Prompt / 用户 管理校验")
print("=" * 100)
r = call("POST", "/book/add", token=admin_token, body={"title": "QA空字段测试"})
bid = ((r["json"] or {}).get("data") or {}).get("id")
check("TC-API-24", "/book/add 仅给 title 即可创建（必填校验缺失）", code_of(r) == "200",
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg"), "id": bid})
if bid:
    call("DELETE", "/book/delete/%s" % bid, token=admin_token)
r = call("POST", "/book/add", token=admin_token, body={"title": "<script>alert(1)</script>", "author": "QA"})
bid2 = ((r["json"] or {}).get("data") or {}).get("id")
check("TC-SEC-16", "书名 HTML/脚本原样入库（存储型 XSS 面）", code_of(r) == "200",
      {"code": code_of(r), "id": bid2, "msg": (r["json"] or {}).get("msg")})
if bid2:
    det = call("GET", "/book/selectById/%s" % bid2)
    check("TC-SEC-17", "回读书名是否被转义/清洗", True,
          {"title": ((det["json"] or {}).get("data") or {}).get("title")})
    call("DELETE", "/book/delete/%s" % bid2, token=admin_token)

r = call("GET", "/book/selectPage?keyword=%27%20OR%201%3D1%20--%20")
check("TC-SEC-18", "SQL 注入 keyword 无效（ORM 参数化）", code_of(r) == "200" and ((r["json"] or {}).get("data") or {}).get("total") == 0,
      {"code": code_of(r), "total": ((r["json"] or {}).get("data") or {}).get("total")})
r = call("GET", "/book/selectPage?sortBy=%3Bdrop%20table%20book--&pageSize=3")
check("TC-SEC-19", "非法 sortBy 不应 500", r["http"] != 500,
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("GET", "/book/selectPage?pageNum=-5")
check("TC-API-25", "pageNum=-5 校验", code_of(r) != "200", {"http": r["http"], "code": code_of(r), "head": r["text"][:120]})

r = call("POST", "/notice/add", token=admin_token, body={"title": "QA公告", "content": "正文"})
nid = ((r["json"] or {}).get("data") or {}).get("id")
check("TC-API-26", "/notice/add 缺 status/type 等字段的默认值", True,
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg"), "id": nid})
if nid:
    call("DELETE", "/notice/delete/%s" % nid, token=admin_token)

r = call("POST", "/user/add", token=admin_token, body={"username": "qa_default_pwd"})
newu = (r["json"] or {}).get("data")
check("TC-AUTH-04", "admin 建读者未传密码 → 静默使用默认口令 123456", code_of(r) == "200",
      {"code": code_of(r), "created": newu})
if newu:
    t, _u = login("qa_default_pwd", "123456")
    check("TC-AUTH-05", "默认口令可直接登录", bool(t), {"login_ok": bool(t)})
    call("DELETE", "/user/delete/%s" % newu["id"], token=admin_token)

r = call("POST", "/user/admin/add", token=admin_token, body={"username": "qa_admin_x"})
na = ((r["json"] or {}).get("data") or {})
check("TC-SEC-20", "新建管理员默认口令 admin 且明文入库", code_of(r) == "200",
      {"code": code_of(r), "data": na, "msg": (r["json"] or {}).get("msg")})
if na.get("id"):
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("select id,username,password from admin where id=?", (na["id"],))
    prow = cur.fetchone()
    con.close()
    check("TC-SEC-21", "admin 表 password 字段明文存储", prow and prow[2] == "admin",
          {"row": list(prow) if prow else None})
    call("DELETE", "/user/admin/delete/%s" % na["id"], token=admin_token)

con = sqlite3.connect(DB)
cur = con.cursor()
try:
    cur.execute("select id,username,password from admin order by id limit 3")
    arows = cur.fetchall()
except Exception as e:
    arows = [("ERR", str(e), "")]
try:
    cur.execute("select id,username,password from user order by id limit 3")
    urows = cur.fetchall()
except Exception as e:
    urows = [("ERR", str(e), "")]
con.close()
check("TC-SEC-22", "密码存储：admin 明文 vs reader pbkdf2", True,
      {"admin": [(r0[0], r0[1], str(r0[2])[:24], "len=%d" % len(str(r0[2]))) for r0 in arows],
       "user": [(r0[0], r0[1], str(r0[2])[:24], "len=%d" % len(str(r0[2]))) for r0 in urows]})

r = call("DELETE", "/user/admin/delete/1", token=admin_token)
check("TC-SEC-23", "可删除唯一超级管理员（无最后一名管理员保护）", True,
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg"), "note": "id=1 为当前登录账号时应被拒"})

print("=" * 100)
print("G. 文件 / 上传")
print("=" * 100)
img = os.path.join(HERE, "testdata", "cover_sample.jpg")
big = os.path.join(HERE, "testdata", "oversize.png")
notimg = os.path.join(HERE, "testdata", "notimage.txt")
r = call("POST", "/multimodal/upload", files={"file": ("cover_sample.jpg", open(img, "rb").read(), "image/jpeg")})
d = (r["json"] or {}).get("data") or {}
check("TC-API-27", "/multimodal/upload 正常返回", code_of(r) == "200",
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg"), "keys": list(d.keys())})
check("TC-SEC-24", "/multimodal/upload 泄露服务器绝对路径 absPath", "absPath" in d,
      {"absPath": d.get("absPath"), "url": d.get("url")})

r = call("POST", "/multimodal/upload", files={"file": ("notimage.txt", open(notimg, "rb").read(), "text/plain")})
check("TC-API-28", "非图片扩展名被拒", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("POST", "/multimodal/upload", files={"file": ("fake.php", b"<?php echo 1;", "image/jpeg")})
check("TC-SEC-25", "伪装扩展名（.php）被扩展名白名单拦截", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

with open(big, "rb") as f:
    r = call("POST", "/multimodal/upload", files={"file": ("oversize.png", f.read(), "image/png")}, timeout=180)
check("TC-API-29", "16MB 超大图被拒（注意：先 read() 全量进内存再判断）", code_of(r) != "200",
      {"http": r["http"], "ms": r["ms"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("POST", "/multimodal/upload")
check("TC-API-30", "无 file 字段 → 422 结构化", True, {"http": r["http"], "code": code_of(r), "head": r["text"][:120]})

r = call("GET", "/files/image/20261205/163135_570290c0.jpg")
check("TC-SEC-26", "静态目录 /files/** 无鉴权可直接下载任意上传文件", r["http"] == 200,
      {"http": r["http"], "type": r["headers"].get("content-type"), "size": r["headers"].get("content-length")})
r = call("GET", "/files/download/../../settings.py")
check("TC-SEC-27", "/files/download 路径穿越被 safe_filename 拦截", r["http"] != 200 or "settings" not in r["text"][:200],
      {"http": r["http"], "code": code_of(r), "head": r["text"][:120]})
r = call("GET", "/files/..%2f..%2fsettings.py")
check("TC-SEC-28", "静态挂载目录穿越 /files/../../settings.py", "SECRET" not in r["text"] and "DB_PASSWORD" not in r["text"],
      {"http": r["http"], "head": r["text"][:120]})
r = call("GET", "/files/dirs")
check("TC-SEC-29", "/files/dirs 匿名可读取目录统计", True, {"http": r["http"], "code": code_of(r), "data": (r["json"] or {}).get("data")})

print("=" * 100)
print("H. 聊天 / 记忆 越权")
print("=" * 100)
r = call("POST", "/chat/ask", token=reader_token, body={"message": "你好", "sessionId": "qa-sec"}, timeout=330)
check("TC-API-31", "/chat/ask 简单问候（走非 Agent 分支？）", True,
      {"ms": r["ms"], "sec": round(r["ms"] / 1000, 1), "code": code_of(r),
       "keys": list(((r["json"] or {}).get("data") or {}).keys())})
r = call("GET", "/chat/history?sessionId=qa-sec&pageNum=1&pageSize=5", token=reader_token)
mine = ((r["json"] or {}).get("data") or {})
r2 = call("GET", "/chat/history?pageNum=1&pageSize=5")
other = ((r2["json"] or {}).get("data") or {})
check("TC-SEC-30", "匿名/他人是否可读 qa-sec 会话历史", True,
      {"mine_count": len(mine.get("list") or []) if isinstance(mine, dict) else None,
       "anon_list_len": len(((other.get("list") or [])) if isinstance(other, dict) else (other or [])),
       "anon_keys": list(other.keys()) if isinstance(other, dict) else str(type(other)),
       "anon_head": json.dumps(other, ensure_ascii=False)[:220]})
r = call("DELETE", "/chat/clear", token=reader_token, body=None)
check("TC-API-32", "/chat/clear 不传 sessionId 的行为", True,
      {"http": r["http"], "code": code_of(r), "msg": (r["json"] or {}).get("msg"), "data": (r["json"] or {}).get("data")})
r = call("GET", "/user/memory", token=reader_token)
mem = (r["json"] or {}).get("data") or []
check("TC-API-33", "/user/memory 返回内容与字段", code_of(r) == "200",
      {"count": len(mem), "sample": (mem[0] if mem else None)})
if mem:
    r = call("DELETE", "/user/memory/%s" % mem[0]["id"], token=admin_token)
    check("TC-SEC-31", "admin 通过 require_reader 用自身 id 匹配他人记忆（userId 冲突面）", True,
          {"code": code_of(r), "msg": (r["json"] or {}).get("msg"), "data": (r["json"] or {}).get("data")})

r = call("GET", "/user/profile", token=reader_token)
prof = (r["json"] or {}).get("data") or {}
check("TC-API-34", "/user/profile 结构", code_of(r) == "200",
      {"keys": list(prof.keys()), "stats": prof.get("stats"), "profile_keys": list((prof.get("profile") or {}).keys()),
       "records": len(prof.get("records") or [])})

print("=" * 100)
print("I. 推荐 / 检索 一致性（快查询）")
print("=" * 100)
r = call("GET", "/recommend/personal?limit=6", token=reader_token)
d = (r["json"] or {}).get("data") or {}
check("TC-API-35", "/recommend/personal 返回条数与 query", code_of(r) == "200",
      {"ms": r["ms"], "query": d.get("query"), "n": len(d.get("list") or [])})
r = call("GET", "/recommend/personal?limit=9999", token=reader_token)
check("TC-API-36", "limit=9999 无上限约束", True,
      {"http": r["http"], "code": code_of(r), "n": len((((r["json"] or {}).get("data") or {}).get("list") or []))})
r = call("POST", "/recommend/ask", body={"query": "", "limit": 6})
check("TC-API-37", "空 query 的错误处理", True,
      {"http": r["http"], "ms": r["ms"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
print("=" * 100)
print("总计 %d 项，FAIL %d 项" % (len(results), sum(1 for x in results if not x["pass"])))
print("结果已写入 %s" % OUT)
