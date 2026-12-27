"""B7 API 契约测试：合法载荷与缺字段/错类型失败路径。"""
from common.validation import BookWriteBody, LoginBody, NoticeBody


async def test_login_contract(client):
    ok = await client.post("/login", json={"username": "demo_admin", "password": "admin123", "extraField": "ignored"})
    assert ok.json()["code"] == "200"

    bad = await client.post("/login", json={"username": 12345})
    body = bad.json()
    assert body["code"] == "400"
    assert "参数校验失败" in body["msg"]
    assert {"code", "msg", "data"} == set(body.keys())


def test_validation_models_enforce_types():
    assert LoginBody(username="a", password="b").role == ""
    assert NoticeBody(id=1, title=None, type=None).title is None  # 更新接口允许部分字段
    assert BookWriteBody(id=1, rating=4.6).rating == 4.6
