# -*- coding: utf-8 -*-
"""QA 接口验证（第二部分）：日志/会话泄露、LLM 配置、改密双入口、上传、慢速 Agent 链路计时 + 清理 QA 数据"""
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:9090"
HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "fastapi-app"))
DB = os.path.join(APP_DIR, "data", "demo.sqlite3")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
results = []


def call(method, path, token=None, body=None, files=None, timeout=60, headers=None):
    h = {"Accept": "application/json"}
    if headers:
        h.update(headers)
    if token:
        h["token"] = token
    data = None
    if files is not None:
        b = "----QABoundary123"
        buf = b""
        for k, v in (body or {}).items():
            buf += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (b, k, v)).encode()
        for k, (fn, content, ct) in files.items():
            buf += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                    % (b, k, fn, ct)).encode() + content + b"\r\n"
        buf += ("--%s--\r\n" % b).encode()
        data = buf
        h["Content-Type"] = "multipart/form-data; boundary=%s" % b
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json;charset=utf-8"
    req = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            st, tx, hd = r.status, r.read().decode("utf-8", "replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        st, tx, hd = e.code, e.read().decode("utf-8", "replace"), dict(e.headers or {})
    except Exception as e:
        st, tx, hd = -1, "EXC %r" % (e,), {}
    ms = int((time.time() - t0) * 1000)
    try:
        js = json.loads(tx)
    except Exception:
        js = None
    return {"http": st, "json": js, "text": tx, "ms": ms, "headers": hd}


def check(cid, desc, passed, ev):
    results.append({"id": cid, "desc": desc, "pass": bool(passed), "evidence": ev})
    print("[%s] %-11s %-50s %s" % ("PASS" if passed else "FAIL", cid, desc[:50],
                                   json.dumps(ev, ensure_ascii=False)[:300]))


def code_of(r):
    return str((r["json"] or {}).get("code")) if r["json"] else None


def login(u, p):
    r = call("POST", "/login", body={"username": u, "password": p})
    d = (r["json"] or {}).get("data") or {}
    return d.get("token")


admin = login("admin", "admin")
reader = login("qa_t1", "qa123456")

print("=" * 100)
print("J. 运行日志 / 会话数据 匿名泄露")
print("=" * 100)
lr = call("GET", "/agent/logs?limit=3", token=admin)
rows = (lr["json"] or {}).get("data") or []
rows = rows.get("list") if isinstance(rows, dict) else rows
rid = (rows[0] or {}).get("runId") or (rows[0] or {}).get("id") if rows else None
check("TC-API-40", "/agent/logs 返回字段", bool(rows),
      {"n": len(rows or []), "keys": list((rows or [{}])[0].keys()), "runId": rid})

r = call("GET", "/agent/logs/all?runId=%s" % rid)
d = (r["json"] or {}).get("data")
check("TC-SEC-40", "/agent/logs/all 匿名可读完整运行日志（含 prompt / LLM 输入输出）",
      code_of(r) == "200" and d,
      {"code": code_of(r), "keys": list(d.keys()) if isinstance(d, dict) else str(type(d)),
       "size": len(json.dumps(d, ensure_ascii=False)) if d else 0,
       "head": json.dumps(d, ensure_ascii=False)[:260]})

r = call("GET", "/agent/stats?days=7", token=admin)
check("TC-API-41", "/agent/stats 结构（管理员）", code_of(r) == "200",
      {"keys": list(((r["json"] or {}).get("data") or {}).keys()),
       "data": json.dumps((r["json"] or {}).get("data"), ensure_ascii=False)[:300]})

r = call("GET", "/chat/history?pageNum=1&pageSize=5")
d = (r["json"] or {}).get("data")
anon_hist = d.get("list") if isinstance(d, dict) else d
check("TC-SEC-41", "匿名 GET /chat/history 是否返回他人对话内容", code_of(r) == "200" and bool(anon_hist),
      {"code": code_of(r), "n": len(anon_hist or []), "keys": list((anon_hist or [{}])[0].keys()) if anon_hist else [],
       "sample": json.dumps((anon_hist or [])[:2], ensure_ascii=False)[:300]})

r = call("GET", "/chat/sessions?limit=5")
d = (r["json"] or {}).get("data")
check("TC-SEC-42", "匿名 GET /chat/sessions 返回会话（含 userId）", code_of(r) == "200" and bool(d),
      {"code": code_of(r), "data": json.dumps(d, ensure_ascii=False)[:300]})

r = call("GET", "/chat/trend?days=7")
check("TC-SEC-43", "匿名 GET /chat/trend 运营统计", code_of(r) == "200",
      {"code": code_of(r), "data": json.dumps((r["json"] or {}).get("data"), ensure_ascii=False)[:220]})

r = call("GET", "/recommend/personal?limit=3")
check("TC-SEC-44", "匿名 GET /recommend/personal 触发画像查询（require_reader?）", True,
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg"), "n": len((((r["json"] or {}).get("data") or {}).get("list") or []))})

r = call("POST", "/recommend/ask", body={"query": "你好", "limit": 6})
check("TC-API-42", "匿名 POST /recommend/ask 可调用（消耗大模型额度）", code_of(r) in ("200",),
      {"http": r["http"], "ms": r["ms"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})

print("=" * 100)
print("K. LLM 配置 / Prompt 管理")
print("=" * 100)
r = call("GET", "/llm/config", token=admin)
d = (r["json"] or {}).get("data") or {}
check("TC-SEC-45", "/llm/config 是否回显明文 API Key", code_of(r) == "200",
      {"code": code_of(r), "keys": list(d.keys()),
       "apiKey_field": str(d.get("apiKey") or d.get("api_key") or "")[:12] + "...",
       "masked": bool(d.get("apiKeyMasked") or d.get("masked")),
       "raw_head": json.dumps(d, ensure_ascii=False)[:280]})

r = call("GET", "/llm/status")
check("TC-API-43", "/llm/status 公开返回内容（EngineBadge 依赖）", code_of(r) == "200",
      {"code": code_of(r), "data": json.dumps((r["json"] or {}).get("data"), ensure_ascii=False)[:240]})

r = call("GET", "/prompt/list", token=admin)
pl = (r["json"] or {}).get("data") or []
check("TC-API-44", "/prompt/list 返回模板（含变量占位）", code_of(r) == "200",
      {"n": len(pl), "keys": list((pl[0] or {}).keys()) if pl else [],
       "names": [x.get("name") or x.get("key") for x in pl]})

print("=" * 100)
print("L. 修改密码双入口一致性")
print("=" * 100)
r = call("PUT", "/updatePassword", token=reader, body={"oldPassword": "wrong", "newPassword": "qa123456"})
check("TC-API-45", "/updatePassword 原密码错误应被拒", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("PUT", "/updatePassword", token=reader, body={"oldPassword": "qa123456", "newPassword": "123"})
check("TC-API-46", "/updatePassword 新密码 <6 位被拒", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("PUT", "/user/password", token=reader, body={"oldPassword": "wrong", "newPassword": "qa123456"})
check("TC-API-47", "/user/password 与 /updatePassword 行为一致", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("PUT", "/user/password", token=admin, body={"oldPassword": "admin", "newPassword": "admin123"})
check("TC-SEC-46", "admin token 调 /user/password（require_reader 放行 → 用 admin.id 去 user 表找）", True,
      {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("PUT", "/updatePassword", token=admin, body={"oldPassword": "admin", "newPassword": "admin"})
check("TC-API-48", "admin 改回原密码（明文写回）", True, {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

# require_reader 下 admin.id 与 reader.id 同一自增空间 → 代际冲突的真实影响
r = call("GET", "/shelf/list?pageSize=100", token=admin)
pgh = ((r["json"] or {}).get("data") or {}).get("page") or {}
ar = call("GET", "/user/profile", token=admin)
r2 = call("GET", "/shelf/list?pageSize=100", token=login("reader", "123456"))
rd = ((r2["json"] or {}).get("data") or {}).get("page") or {}
check("TC-SEC-46b", "admin 登录后台读到的是 id 相同的读者（reader#1）的书架/画像数据",
      pgh.get("total", 0) > 0 and [x["shelfId"] for x in pgh.get("list", [])] == [x["shelfId"] for x in rd.get("list", [])],
      {"admin_sees_total": pgh.get("total"), "reader_sees_total": rd.get("total"),
       "admin_profile_keys": list(((ar["json"] or {}).get("data") or {}).keys()),
       "same_rows": [x["shelfId"] for x in pgh.get("list", [])] == [x["shelfId"] for x in rd.get("list", [])]})

print("=" * 100)
print("M. 文件上传 / 静态目录")
print("=" * 100)
img = os.path.join(HERE, "testdata", "cover_sample.jpg")
r = call("POST", "/multimodal/upload", files={"file": ("cover_sample.jpg", open(img, "rb").read(), "image/jpeg")})
d = (r["json"] or {}).get("data") or {}
check("TC-SEC-47", "/multimodal/upload 泄露服务器绝对路径 absPath", "absPath" in d,
      {"keys": list(d.keys()), "absPath": d.get("absPath"), "url": d.get("url"), "code": code_of(r)})
r = call("POST", "/files/upload", files={"file": ("cover_sample.jpg", open(img, "rb").read(), "image/jpeg")})
d2 = (r["json"] or {}).get("data") or {}
check("TC-API-49", "/files/upload 与 /multimodal/upload 返回字段不一致（absPath 已过滤）",
      code_of(r) == "200" and "absPath" not in d2, {"keys": list(d2.keys()), "code": code_of(r)})

with open(os.path.join(HERE, "testdata", "oversize.png"), "rb") as f:
    blob = f.read()
r = call("POST", "/multimodal/upload", files={"file": ("oversize.png", blob, "image/png")}, timeout=180)
check("TC-API-50", "16MB 大图 → 后端拒绝（但先全量读入内存）", code_of(r) != "200",
      {"ms": r["ms"], "code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("POST", "/multimodal/upload", files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")})
check("TC-SEC-48", ".html 扩展名上传被白名单拦截", code_of(r) != "200", {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})
r = call("POST", "/multimodal/upload", files={"file": ("evil.PNG", b"\x89PNG\r\n\x1a\n" + b"A" * 100, "image/png")})
check("TC-API-51", "大写扩展名 .PNG 归一化处理", True, {"code": code_of(r), "msg": (r["json"] or {}).get("msg")})

r = call("GET", "/files/image/20261205/163135_570290c0.jpg")
check("TC-SEC-49", "/files/** 静态目录无鉴权可下载任意上传文件", r["http"] == 200,
      {"http": r["http"], "type": r["headers"].get("content-type"), "len": r["headers"].get("content-length")})
r = call("GET", "/files/../../settings.py")
check("TC-SEC-50", "静态挂载目录穿越读取源码", "APP_SECRET_KEY" in r["text"],
      {"http": r["http"], "head": r["text"][:120]})
r = call("GET", "/files/.env")
check("TC-SEC-51", "静态目录读取 .env", "API_KEY" in r["text"], {"http": r["http"], "head": r["text"][:100]})
r = call("GET", "/files/dirs")
check("TC-SEC-52", "/files/dirs 匿名返回服务器目录与主机信息", code_of(r) == "200",
      {"code": code_of(r), "data": json.dumps((r["json"] or {}).get("data"), ensure_ascii=False)[:260]})

print("=" * 100)
print("N. 慢速 Agent 链路计时（真实耗时）")
print("=" * 100)
for cid, method, path, body in [
    ("TC-PERF-01", "POST", "/recommend/ask", {"query": "有没有讲分布式一致性和数据库内核的书", "limit": 6}),
    ("TC-PERF-02", "POST", "/chat/ask", {"message": "我是程序员，想系统学习操作系统，帮我推荐三本并排个阅读顺序", "sessionId": "qa-perf"}),
    ("TC-PERF-03", "POST", "/multimodal/recognize", {"image": d.get("path", "")}),
]:
    r = call(method, path, token=reader, body=body, timeout=400)
    dd = (r["json"] or {}).get("data") or {}
    check(cid, "%s 端到端耗时" % path, r["ms"] < 60000,
          {"http": r["http"], "ms": r["ms"], "sec": round(r["ms"] / 1000, 1), "code": code_of(r),
           "msg": (r["json"] or {}).get("msg"), "engine": dd.get("engine"),
           "keys": list(dd.keys())[:9], "costMs": dd.get("costMs"),
           "answer_head": str(dd.get("answer") or "")[:120]})

print("=" * 100)
print("O. 清理 QA 产生的数据")
print("=" * 100)
con = sqlite3.connect(DB)
cur = con.cursor()
cur.execute("delete from sys_admin where username like 'qa_admin_%'")
n1 = cur.rowcount
con.commit()
con.close()
check("QA-CLEAN", "清理 QA 新建的管理员账号", True, {"admins_deleted": n1})

r = call("GET", "/book/selectPage?keyword=QA&pageNum=1&pageSize=20", token=admin)
junk = [x for x in (((r["json"] or {}).get("data") or {}).get("list") or []) if (x.get("title") or "").startswith(("QA", "<"))]
for b in junk:
    call("DELETE", "/book/delete/%s" % b["id"], token=admin)
check("QA-CLEAN2", "清理 QA 新建的图书", True, {"books": [x["title"] for x in junk]})

with open(os.path.join(HERE, "qa_api_result2.json"), "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
print("=" * 100)
print("第二部分完成：%d 项" % len(results))
