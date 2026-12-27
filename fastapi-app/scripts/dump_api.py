# -*- coding: utf-8 -*-
"""打印接口清单（方法 / 路径 / 查询参数 / 请求体），便于前端对齐与写文档。

    python scripts/dump_api.py            # 直接读运行中的 /openapi.json
    python scripts/dump_api.py --file     # 离线导入 app（需要已安装依赖）
"""
import json
import os
import sys

BASE = os.getenv("SMOKE_BASE", "http://127.0.0.1:9090")


def from_server():
    import httpx

    return httpx.get(BASE + "/openapi.json", timeout=30).json()


def main():
    spec = from_server()
    schemas = spec.get("components", {}).get("schemas", {})
    for path, item in sorted(spec.get("paths", {}).items()):
        for method, op in item.items():
            params = []
            for p in op.get("parameters", []) or []:
                params.append("%s(%s)" % (p["name"], p.get("in")))
            body = ""
            ref = (op.get("requestBody", {}).get("content", {}).get("application/json", {})
                   .get("schema", {}).get("$ref", ""))
            if ref:
                name = ref.split("/")[-1]
                props = schemas.get(name, {}).get("properties", {})
                body = "body:" + ",".join(props.keys())
            tags = ",".join(op.get("tags", []))
            print(f"{method.upper():6} {path:34} [{tags}] {(' '.join(params))}{' ' + body if body else ''}")


if __name__ == "__main__":
    sys.exit(main() or 0)
