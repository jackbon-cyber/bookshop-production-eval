# -*- coding: utf-8 -*-
"""临时端到端校验：配置生效 + Chroma 索引 + Agent 全链路。"""
import json

import httpx

BASE = "http://127.0.0.1:9090"
ok_count = 0
fail = []


def call(method, path, token=None, body=None, label=""):
    global ok_count
    headers = {"token": token} if token else {}
    r = httpx.request(method, BASE + path, headers=headers, json=body, timeout=300)
    try:
        data = r.json()
    except Exception:
        data = {"raw": r.text[:200]}
    good = r.status_code == 200 and str(data.get("code")) == "200"
    if good:
        ok_count += 1
    else:
        fail.append(f"{label or path} -> HTTP {r.status_code} {data.get('code')} {data.get('msg')}")
    print(f"[{'OK ' if good else 'BAD'}] {label or path}")
    return data.get("data") if good else data


def main():
    admin = call("POST", "/login", body={"username": "admin", "password": "admin"}, label="admin 登录")
    at = (admin or {}).get("token", "")
    reader = call("POST", "/login", body={"username": "reader", "password": "123456"}, label="reader 登录")
    rt = (reader or {}).get("token", "")

    status = call("GET", "/agent/status", at, label="Agent 状态")
    print("     llmEnabled:", status.get("llmEnabled"), "| chat:", status.get("chatModel"),
          "| embed:", status.get("embedModel"), "| vision:", status.get("visionModel"))
    print("     vector:", status.get("vector"))

    call("POST", "/llm/test", at, body={}, label="模型连通性测试")
    cfg = call("GET", "/llm/config", at, label="读取生效配置")
    print("     baseUrl:", cfg.get("baseUrl"), "| chat:", cfg.get("chatModel"),
          "| embed:", cfg.get("embedModel"), "| hasKey:", cfg.get("hasKey"))

    vs = call("GET", "/book/vector/stats", label="向量库统计")
    print("     ", vs)

    rec = call("POST", "/recommend/ask", rt, body={"query": "推荐几本类似三体的硬科幻小说"}, label="推荐（语义召回）")
    items = (rec or {}).get("recommendations") or []
    print(f"     召回 {len(items)} 本，engine={(rec or {}).get('engine')}")
    for b in items[:4]:
        print(f"       {b.get('score')} [{b.get('recall')}] {b.get('title')}")

    chat = call("POST", "/chat/ask", rt, body={
        "question": "我想两周读完《人类简史》和《万历十五年》，每天大概40分钟，帮我安排一下",
        "sessionId": "cfg-check",
    }, label="对话 + 阅读计划（全链路）")
    ans = (chat or {}).get("answer") or ""
    print("     intent:", (chat or {}).get("intent"), "| trace 节点:",
          [t.get("node") for t in (chat or {}).get("trace") or []])
    print("     answer 前 160 字:", ans[:160].replace("\n", " "))
    plan = (chat or {}).get("plan")
    print("     plan:", bool(plan), (plan or {}).get("totalDays"), "天" if plan else "")
    if len(ans) < 20:
        fail.append("answer 过短，疑似未走大模型")

    # 单本增删走的向量库 upsert/delete 分支（Chroma 维度校验）
    before = call("GET", "/book/vector/stats").get("docs")
    new = call("POST", "/book/add", at, body={
        "title": "深空回声档案", "author": "QA", "publisher": "TEST", "category": "科幻",
        "tags": "科幻,太空", "isbn": "0000000000000", "pages": 120, "price": 1, "rating": 4.5,
        "difficulty": 3, "description": "一艘世代飞船上反复出现的神秘回声，记录员逐段破译外星信号",
    }, label="新增图书 -> Chroma upsert")
    book_id = (new or {}).get("id")
    print("     vector after add:", call("GET", "/book/vector/stats").get("docs"), "(before %s)" % before)
    hit = call("POST", "/recommend/ask", rt, body={"query": "世代飞船上破译外星信号的科幻新小说"},
               label="新书语义可检索性")
    titles = [b.get("title") for b in (hit or {}).get("recommendations") or []]
    print("     命中:", "深空回声档案" in titles, titles[:3])
    if not book_id:
        fail.append("新增图书未返回 bookId，跳过删除校验")
    else:
        call("DELETE", f"/book/delete/{book_id}", at, label="删除图书 -> Chroma delete")
        left = call("GET", "/book/vector/stats").get("docs")
        print("     vector after delete:", left)
        if left != before:
            fail.append(f"删除后向量库文档数应回到 {before}，实际 {left}")

    logs = call("GET", "/agent/logs?pageNum=1&pageSize=5", at, label="Agent 运行日志")
    rows = (logs or {}).get("list") or (logs or {}).get("records") or []
    print("     最近节点:", [r.get("node") for r in rows])

    print("\n" + "=" * 60)
    print(f"通过 {ok_count} 项")
    print("失败：" if fail else "全部通过 ✅")
    for f in fail:
        print("  -", f)
    print("=" * 60)
    print(json.dumps({"ok": ok_count, "fail": len(fail)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
