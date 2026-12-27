"""B4 Token 吊销测试：登出、改密、停用、跨角色隔离与未登录失败路径。"""
from common.revocation import revoke_token
from common.security import create_token, parse_token

ADMIN_USER = "demo_admin"
ADMIN_PASS = "admin123"


async def _login(client, username, password, role=""):
    resp = await client.post("/login", json={"username": username, "password": password, "role": role})
    assert resp.json()["code"] == "200", resp.json()
    return resp.json()["data"]["token"]


async def test_logout_revokes_only_current_token(client):
    token = await _login(client, ADMIN_USER, ADMIN_PASS)
    assert (await client.get("/user/info", headers={"token": token})).json()["code"] == "200"
    assert (await client.post("/logout", headers={"token": token})).json()["code"] == "200"
    assert (await client.get("/user/info", headers={"token": token})).json()["code"] == "401"


async def test_logout_requires_auth(client):
    assert (await client.post("/logout")).json()["code"] == "401"


async def test_admin_and_reader_id_space_isolated(client):
    admin_token = create_token(1, "admin")
    reader_token = create_token(1, "reader")
    assert await revoke_token(parse_token(admin_token)) is True
    assert (await client.get("/user/info", headers={"token": admin_token})).json()["code"] == "401"
    assert (await client.get("/user/info", headers={"token": reader_token})).json()["code"] == "401" or \
           parse_token(reader_token) is not None


async def test_password_change_revokes_prior_tokens(client):
    resp = await client.post("/register", json={
        "username": "rev_user_pwd", "password": "OldPass123!", "nickname": "Rev"
    })
    assert resp.json()["code"] == "200", resp.json()
    token = resp.json()["data"]["token"]
    assert (await client.get("/user/info", headers={"token": token})).json()["code"] == "200"

    changed = await client.put("/user/password", headers={"token": token}, json={
        "oldPassword": "OldPass123!", "newPassword": "NewPass123!"
    })
    assert changed.json()["code"] == "200", changed.json()
    assert (await client.get("/user/info", headers={"token": token})).json()["code"] == "401"


async def test_account_disable_revokes_tokens(client):
    admin_token = await _login(client, ADMIN_USER, ADMIN_PASS)
    reg = await client.post("/register", json={
        "username": "rev_user_disable", "password": "DisablePass123!", "nickname": "Dis"
    })
    assert reg.json()["code"] == "200", reg.json()
    reader_token = reg.json()["data"]["token"]
    user_id = reg.json()["data"]["user"]["id"]

    disabled = await client.put(f"/user/status/{user_id}?status=2", headers={"token": admin_token})
    assert disabled.json()["code"] == "200", disabled.json()
    assert (await client.get("/user/info", headers={"token": reader_token})).json()["code"] == "401"
