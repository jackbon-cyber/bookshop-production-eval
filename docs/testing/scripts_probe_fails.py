"""【一次性诊断脚本，不属回归基线】回归 FAIL 项定位：明文口令判定、agent 日志条数、计划总时长口径。

保留是为了留下“FAIL 实为断言写错”的证据链，验收请以 scripts_qa_regress.py 为准。
注意：agent_run_log 的时间列是 createTime（见 models.py:AgentRunLog），且按节点逐行存储；
本脚本会真实调 /plan/generate，跑完请跟一次 scripts_cleanup_plans.py 清掉测试计划。
"""
import json
import sqlite3
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:9090"
DB = "data/demo.sqlite3"


def q(sql, args=()):
    con = sqlite3.connect(DB)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def api(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("token", token)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.status, json.loads(resp.read().decode() or "null")
    except urllib.error.HTTPError as e:
        return e.code, {"httpError": e.code, "body": e.read().decode()[:300]}


print("== 1. 口令形态 ==")
print("sys_admin 非 pbkdf2 前缀:", q("select count(1) from sys_admin where password not like 'pbkdf2_sha256$%'"))
print("app_user  非 pbkdf2 前缀:", q("select count(1) from app_user where password not like 'pbkdf2_sha256$%'"))
print("sys_admin 样本:", [(r[0], r[1][:24]) for r in q("select username, password from sys_admin limit 5")])
print("app_user  样本:", [(r[0], r[1][:24]) for r in q("select username, password from app_user limit 8")])

print("\n== 2. agent 日志 ==")
print("agent_run_log 行数:", q("select count(1) from agent_run_log"))
# 修正列名：原写 createdAt，实际是 createTime，当时直接抛 no such column 导致误判“日志为空”
print("最近 3 行（按节点逐行）:", q("select id, runId, node, intent, status, createTime from agent_run_log order by id desc limit 3"))
print("distinct runId 数:", q("select count(distinct runId) from agent_run_log"))
st, body = api("POST", "/login", body={"username": "admin", "password": "admin"})
at = ((body or {}).get("data") or {}).get("token", "")
print("login:", st, (body or {}).get("code"), (body or {}).get("msg"))
st, body = api("GET", "/agent/logs/all", token=at)
print("/agent/logs/all ->", st, json.dumps(body, ensure_ascii=False)[:400])
st, body = api("GET", "/agent/logs/list?page=1&pageSize=5", token=at)
print("/agent/logs/list ->", st, json.dumps(body, ensure_ascii=False)[:400])

print("\n== 3. 计划总时长 ==")
st, body = api("POST", "/login", body={"username": "reader01", "password": "123456"})
rt = ((body or {}).get("data") or {}).get("token", "")
print("reader login:", st, (body or {}).get("code"))
st, body = api("POST", "/plan/generate", token=rt,
               body={"goal": "两周读完《三体》和《人类简史》", "days": 14, "dailyMinutes": 40, "bookIds": "1,13"})
print("/plan/generate ->", st, json.dumps(body, ensure_ascii=False)[:600])
