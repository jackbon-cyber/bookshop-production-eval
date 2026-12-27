# -*- coding: utf-8 -*-
"""QA 运维：为 fastapi-app/.env 轮换 APP_SECRET_KEY 并补齐安全相关配置项。

安全修复 DEF-001 / DEF-011 / DEF-028：
  - APP_SECRET_KEY 换成 48 位随机串（原来用的是仓库示例值，任何人可离线伪造 admin token）
  - 追加 ALLOWED_ORIGINS / LOGIN_FAIL_* / MIN_PASSWORD_LEN 注释项
脚本幂等：已存在的键只替换值，不重复追加。
"""
import os
import re
import secrets
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app", ".env")
PLACEHOLDER = "bookshop-agent-secret-key-change-me"

with open(ENV, encoding="utf-8") as f:
    text = f.read()

secret = secrets.token_urlsafe(32)
lines = text.splitlines()
replaced = []

if re.search(r"^APP_SECRET_KEY=", text, re.M):
    lines = [f"APP_SECRET_KEY={secret}" if ln.startswith("APP_SECRET_KEY=") else ln for ln in lines]
    replaced.append("APP_SECRET_KEY")

EXTRA = [
    ("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"),
    ("LOGIN_FAIL_LIMIT", "5"),
    ("LOGIN_FAIL_LOCK_SEC", "600"),
    ("MIN_PASSWORD_LEN", "6"),
]
appended = []
for key, value in EXTRA:
    if re.search(rf"^{key}=", text, re.M):
        lines = [f"{key}={value}" if ln.startswith(f"{key}=") else ln for ln in lines]
        replaced.append(key)
    else:
        appended.append(f"{key}={value}")

header = (
    "# 安全修复 DEF-001：APP_SECRET_KEY 已轮换为随机值；轮换后旧 token 全部失效（需重新登录）。\n"
    "# 多实例部署时请固定这一份密钥，否则各实例签发的 token 互不认账。\n"
)
body = "\n".join(lines)
if appended:
    body += "\n\n" + header + "\n".join(appended) + "\n"
elif "安全修复 DEF-001" not in body:
    body += "\n\n" + header

with open(ENV, "w", encoding="utf-8", newline="\n") as f:
    f.write(body if body.endswith("\n") else body + "\n")

print("replaced:", replaced)
print("appended:", appended)
print("old placeholder present:", PLACEHOLDER in body)
print("secret length:", len(secret))
