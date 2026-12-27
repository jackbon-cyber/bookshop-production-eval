# -*- coding: utf-8 -*-
"""接口冒烟测试：覆盖门户端与管理端主要链路（离线降级模式）。

    python scripts/smoke_test.py            # 默认 http://127.0.0.1:9090
"""
import io
import json
import os
import sys
import time

import httpx

BASE = os.getenv("SMOKE_BASE", "http://127.0.0.1:9090")
PASSED, FAILED = [], []


def check(name, cond, extra=""):
    (PASSED if cond else FAILED).append(name)
    print(("[ OK ] " if cond else "[FAIL] ") + name + (f"  -> {extra}" if extra else ""))


def call(method, path, token=None, **kw):
    headers = {"token": token} if token else {}
    try:
        resp = httpx.request(method, BASE + path, headers=headers, timeout=180, **kw)
    except Exception as exc:
        return {"code": "ERR", "msg": str(exc)[:200], "data": None}
    try:
        return resp.json()
    except Exception:
        return {"code": "HTTP%s" % resp.status_code, "msg": resp.text[:200], "data": None}


def g(body, path, default=None):
    """安全取值：g(resp, 'data/list')"""
    cur = body
    for key in path.split("/"):
        if isinstance(cur, dict):
            cur = cur.get(key)
        elif isinstance(cur, list) and key.isdigit() and int(key) < len(cur):
            cur = cur[int(key)]
        else:
            return default
    return default if cur is None else cur


def dumps(obj, limit=200):
    return json.dumps(obj, ensure_ascii=False, default=str)[:limit]


def main():
    # ------------------------------------------------ 认证
    admin = call("POST", "/login", json={"username": "admin", "password": "admin"})
    check("管理员登录", admin.get("code") == "200", dumps(admin, 120))
    at = g(admin, "data/token")

    reader = call("POST", "/login", json={"username": "reader", "password": "123456"})
    check("读者登录（pbkdf2/明文升级）", reader.get("code") == "200", dumps(reader, 120))
    rt = g(reader, "data/token")

    alice = call("POST", "/user/login", json={"username": "alice", "password": "123456"})
    check("读者备用登录入口", alice.get("code") == "200")
    bad = call("POST", "/login", json={"username": "reader", "password": "wrong"})
    check("错误口令被拒", bad.get("code") != "200", dumps(bad, 80))

    reg = call("POST", "/register", json={"username": "smoke_%d" % int(time.time()),
                                          "password": "123456", "nickname": "冒烟用户"})
    check("注册新用户", reg.get("code") == "200", dumps(reg, 120))
    new_token = g(reg, "data/token")

    check("获取当前用户", call("GET", "/user/info", new_token).get("code") == "200")
    check("修改密码", call("PUT", "/updatePassword", new_token,
                          json={"oldPassword": "123456", "newPassword": "654321"}).get("code") == "200")

    # ------------------------------------------------ 图书大厅
    books = call("GET", "/book/selectPage", params={"pageNum": 1, "pageSize": 12, "sortBy": "heat"})
    check("图书分页", len(g(books, "data/list", [])) == 12, "total=%s" % g(books, "data/total"))
    hot = call("GET", "/book/hot", params={"limit": 8})
    check("热门图书", len(g(hot, "data", [])) == 8, "n=%d" % len(g(hot, "data", [])))
    cats = g(call("GET", "/book/categories"), "data", [])
    check("分类聚合", len(cats) >= 6, dumps(cats, 120))
    detail = call("GET", "/book/selectById/1")
    check("图书详情(含相似书/短评)", "similar" in (g(detail, "data", {}) or {}),
          "similar=%d" % len(g(detail, "data/similar", [])))

    # ------------------------------------------------ 书架
    save = call("POST", "/shelf/save", rt, json={"bookId": 3, "status": "reading", "rating": 4.5,
                                                 "progress": 40, "comment": "冒烟测试短评"})
    check("保存书架", save.get("code") == "200", dumps(save, 100))
    shelf = call("GET", "/shelf/list", rt)
    check("书架列表", g(shelf, "data/counts/reading", 0) >= 1, dumps(g(shelf, "data/counts"), 120))

    # ------------------------------------------------ Agent 对话（核心链路）
    ask = call("POST", "/chat/ask", rt, json={"question": "推荐几本类似三体的硬科幻", "sessionId": "smoke"})
    data = g(ask, "data", {})
    check("AI 对话-推荐意图", ask.get("code") == "200" and g(data, "intent") in ("recommend", "search"),
          "intent=%s books=%d nodes=%s" % (g(data, "intent"), len(g(data, "recommendations", [])),
                                           [t.get("node") for t in g(data, "trace", [])]))
    first = g(data, "recommendations/0", {})
    check("推荐结果带理由", bool(g(first, "reason")), dumps(first, 160))
    check("回答为 Markdown", "《" in (g(data, "answer") or ""), dumps(g(data, "answer"), 120))

    plan = call("POST", "/chat/ask", rt, json={"question": "我想两周读完这 3 本书，每天读 40 分钟，帮我安排阅读计划",
                                               "sessionId": "smoke"})
    pdata = g(plan, "data", {})
    plan_obj = g(pdata, "plan", {})
    check("AI 对话-规划意图", g(pdata, "intent") == "plan", "intent=%s msg=%s" % (g(pdata, "intent"), plan.get("msg")))
    check("自动生成逐日任务", len(g(plan_obj, "tasks", [])) > 0,
          "planId=%s days=%s tasks=%d" % (g(plan_obj, "planId"), g(plan_obj, "days"), len(g(plan_obj, "tasks", []))))
    check("计划天数=14(clamp 生效)", g(plan_obj, "days") == 14, str(g(plan_obj, "days")))
    check("聚焦不超过 3 本", len(g(plan_obj, "books", [])) <= 3, str(len(g(plan_obj, "books", []))))

    profile = call("POST", "/chat/ask", rt, json={"question": "分析一下我的阅读画像和偏好", "sessionId": "smoke"})
    pd2 = g(profile, "data", {})
    check("AI 对话-画像意图", g(pd2, "intent") == "profile" and g(pd2, "profile/style"),
          dumps(g(pd2, "profile/topCategories"), 80))

    guest = call("POST", "/chat/ask", None, json={"question": "有什么入门经济学的书"})
    check("游客提问可用", guest.get("code") == "200" and len(g(guest, "data/recommendations", [])) >= 1,
          "books=%d" % len(g(guest, "data/recommendations", [])))

    hist = call("GET", "/chat/history", rt, params={"sessionId": "smoke"})
    check("对话历史落库", len(g(hist, "data/list", [])) >= 6, "msgs=%d" % len(g(hist, "data/list", [])))
    sess = call("GET", "/chat/sessions", rt)
    check("会话列表", any(s.get("sessionId") == "smoke" for s in g(sess, "data", [])), dumps(g(sess, "data"), 120))
    check("清除会话", call("DELETE", "/chat/clear", rt, params={"sessionId": "smoke-cam"}).get("code") == "200")

    # ------------------------------------------------ 推荐 / 计划 / 检索
    personal = call("GET", "/recommend/personal", rt, params={"limit": 6})
    check("个性化推荐", len(g(personal, "data/list", [])) >= 3,
          "query=%s n=%d" % (g(personal, "data/query"), len(g(personal, "data/list", []))))
    once = call("POST", "/recommend/ask", rt, json={"query": "帮我选几本讲认知偏差的书"})
    check("一次性推荐(不落会话)", bool(g(once, "data/recommendations")),
          "engine=%s cost=%sms" % (g(once, "data/engine"), g(once, "data/costMs")))

    gen = call("POST", "/plan/generate", rt, json={"goal": "三天读完《活着》", "bookIds": [8], "days": 3})
    gdata = g(gen, "data", {})
    check("手工生成计划", bool(gdata.get("tasks")),
          "planId=%s tasks=%d engine=%s" % (g(gdata, "plan/id"), len(g(gdata, "tasks", [])), g(gdata, "engine")))
    plan_id = g(gdata, "plan/id")
    plist = call("GET", "/plan/list", rt)
    check("计划列表", g(plist, "data/total", 0) >= 1, "total=%s" % g(plist, "data/total"))
    pdetail = call("GET", f"/plan/detail/{plan_id}", rt)
    days_list = g(pdetail, "data/days", [])
    check("计划详情按天分组", len(days_list) == 3, "days=%d" % len(days_list))
    task_id = g(days_list, "0/tasks/0/id")
    ck = call("PUT", f"/plan/checkin/{task_id}", rt, json={}) if task_id else {"code": "no-task"}
    check("每日打卡", ck.get("code") == "200" and g(ck, "data/checked") == 1, dumps(ck, 100))
    check("删除计划", call("DELETE", f"/plan/delete/{plan_id}", rt).get("code") == "200")

    # ------------------------------------------------ 多模态
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (300, 450), (40, 90, 160)).save(buf, "JPEG")
    up = call("POST", "/multimodal/upload", rt, files={"file": ("cover.jpg", buf.getvalue(), "image/jpeg")})
    check("图片上传", up.get("code") == "200", dumps(up, 120))
    image_path = g(up, "data/path")
    rec = call("POST", "/multimodal/recognize", rt, json={"image": image_path})
    rdata = g(rec, "data", {})
    check("识图降级(PIL 弱标签)", g(rdata, "engine") == "rule" and g(rdata, "recognized/keywords"),
          dumps(g(rdata, "recognized"), 160))
    search = call("POST", "/multimodal/search", rt, data={"image": image_path, "question": "这本封面是什么书",
                                                          "sessionId": "smoke-cam"})
    sdata = g(search, "data", {})
    check("拍照搜书全链路", search.get("code") == "200" and g(sdata, "intent") == "image_search",
          "intent=%s trace=%s" % (g(sdata, "intent"), [t.get("node") for t in g(sdata, "trace", [])]))

    # ------------------------------------------------ 公告
    notices = call("GET", "/notice/selectAll")
    check("公告列表", len(g(notices, "data", [])) >= 5, "n=%d" % len(g(notices, "data", [])))
    npage = call("GET", "/notice/selectPage", at, params={"pageNum": 1, "pageSize": 3})
    check("公告分页", len(g(npage, "data/list", [])) == 3, "total=%s" % g(npage, "data/total"))
    add = call("POST", "/notice/add", at, json={"title": "冒烟测试公告", "content": "内容", "type": "公告", "top": 0})
    nid = g(add, "data/id")
    check("新增公告", add.get("code") == "200" and nid)
    check("更新公告", call("PUT", "/notice/update", at, json={"id": nid, "title": "冒烟公告-改"}).get("code") == "200")
    check("批量删除公告", call("DELETE", "/notice/delete/batch", at, json={"ids": [nid]}).get("code") == "200")

    # ------------------------------------------------ 管理端
    dash = call("GET", "/dashboard/overview", at)
    kpi = g(dash, "data/kpi", {})
    check("运营大屏", dash.get("code") == "200" and (kpi.get("books") or 0) >= 43, dumps(kpi, 160))
    check("无 token 访问管理端被拒", call("GET", "/dashboard/overview").get("code") == "401")
    upage = call("GET", "/user/selectPage", at, params={"keyword": "reader"})
    check("读者分页", g(upage, "data/total", 0) >= 1, "total=%s" % g(upage, "data/total"))
    ua = call("POST", "/user/add", at, json={"username": "smoke_u_%d" % int(time.time()), "password": "123456",
                                             "nickname": "冒烟读者"})
    uid = g(ua, "data/id")
    check("管理端新增读者", ua.get("code") == "200" and uid)
    check("启停读者", call("PUT", f"/user/status/{uid}", at, params={"status": 2}).get("code") == "200")
    check("级联批量删除", call("DELETE", "/user/deleteBatch", at, json={"ids": [uid]}).get("code") == "200")
    check("读者画像", bool(g(call("GET", "/user/profile", rt), "data/profile/topCategories")))
    check("读者统计", call("GET", "/user/stat", rt).get("code") == "200")
    check("记忆条目", isinstance(g(call("GET", "/user/memory", rt), "data", []), list))

    abook = call("POST", "/book/add", at, json={"title": "冒烟测试书", "author": "测试者", "category": "科幻",
                                                "tags": "测试", "pages": 200, "rating": 4.0, "difficulty": 2,
                                                "description": "冒烟"})
    bid = g(abook, "data/id")
    check("新增图书", abook.get("code") == "200" and bid)
    check("更新图书", call("PUT", "/book/update", at, json={"id": bid, "rating": 4.6}).get("code") == "200")
    check("删除图书", call("DELETE", f"/book/delete/{bid}", at).get("code") == "200")
    reindex = call("POST", "/book/reindex", at)
    check("重建向量索引", (g(reindex, "data/indexed") or 0) >= 43, dumps(g(reindex, "data"), 140))

    status = call("GET", "/agent/status", at)
    sd = g(status, "data", {})
    check("Agent 状态(llmEnabled=False)", sd.get("llmEnabled") is False and sd.get("nodes"),
          "engine=%s tools=%d" % (sd.get("chatModel"), len(sd.get("tools") or [])))
    logs = call("GET", "/agent/logs", at, params={"pageSize": 10})
    check("Agent 运行日志", (g(logs, "data/total") or 0) >= 20, "total=%s" % g(logs, "data/total"))
    run_id = g(logs, "data/list/0/runId")
    one_run = call("GET", "/agent/logs/all", at, params={"runId": run_id})
    check("按 runId 查轨迹", bool(g(one_run, "data/steps")),
          "steps=%d nodes=%s" % (len(g(one_run, "data/steps", [])), g(one_run, "data/nodes")))
    stats = call("GET", "/agent/stats", at)
    check("节点调用统计", bool(g(stats, "data/nodes")),
          dumps([(n.get("node"), n.get("count")) for n in g(stats, "data/nodes", [])], 160))

    llm_cfg = call("GET", "/llm/config", at)
    check("模型配置读取", llm_cfg.get("code") == "200" and g(llm_cfg, "data/llmEnabled") is False)
    check("保存模型配置(掩码不覆盖)", call("POST", "/llm/config", at,
                                          json={"chatModel": "deepseek-chat", "apiKey": g(llm_cfg, "data/apiKey", "")}).get("code") == "200")
    test = call("POST", "/llm/test", at, json={})
    check("无 Key 时连接测试返回降级说明", g(test, "data/engine") == "rule", dumps(g(test, "data"), 160))
    check("llm/status 公开", call("GET", "/llm/status").get("code") == "200")

    prompts = call("GET", "/prompt/list", at)
    prows = g(prompts, "data", [])
    check("Prompt 模板列表(6 个)", len(prows) == 6, dumps([p.get("pkey") for p in prows], 160))
    row = prows[0] if prows else {}
    save_p = call("POST", "/prompt/save", at,
                  json={"pkey": row.get("pkey"), "content": (row.get("content") or "") + "\n（冒烟测试追加）"})
    pid = g(save_p, "data/id")
    check("保存 Prompt", save_p.get("code") == "200" and pid)
    check("Prompt 开关", call("PUT", "/prompt/toggle", at, json={"id": pid}).get("code") == "200")
    call("PUT", "/prompt/toggle", at, json={"id": pid})
    check("恢复 Prompt", call("POST", "/prompt/save", at,
                             json={"pkey": row.get("pkey"), "content": row.get("content")}).get("code") == "200")

    check("文件目录统计", call("GET", "/files/dirs", at).get("code") == "200")
    cover = httpx.get(BASE + "/files/cover/1", timeout=60)
    check("封面实时生成(jpg)", cover.status_code == 200 and cover.content[:2] == b"\xff\xd8",
          "bytes=%d" % len(cover.content))
    if image_path:
        url = g(up, "data/url") or (BASE + "/" + image_path.lstrip("/"))
        dl = httpx.get(url, timeout=60, follow_redirects=True)
        ok_dl, detail_dl = dl.status_code == 200 and len(dl.content) > 100, "url=%s bytes=%d" % (url, len(dl.content))
    else:
        ok_dl, detail_dl = False, "no image"
    check("上传文件可访问", ok_dl, detail_dl)

    check("统一响应体结构", set(admin.keys()) == {"code", "msg", "data"} if isinstance(admin, dict) else False)

    print("\n===== 结果 =====")
    print(f"通过 {len(PASSED)} / 失败 {len(FAILED)}")
    if FAILED:
        print("失败项：\n - " + "\n - ".join(FAILED))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
