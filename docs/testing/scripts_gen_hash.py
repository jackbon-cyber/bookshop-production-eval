# -*- coding: utf-8 -*-
"""QA 辅助：生成写入 SQL 种子文件用的 pbkdf2 摘要（与 common/security.py 完全一致）"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "fastapi-app"))

import settings  # noqa: E402
from common.security import hash_password  # noqa: E402

for raw in sys.argv[1:] or ["admin", "123456"]:
    print(f"{raw}\n  {hash_password(raw)}")
print("iterations =", settings.PBKDF2_ITERATIONS)
