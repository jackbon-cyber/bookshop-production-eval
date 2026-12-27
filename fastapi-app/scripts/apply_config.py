# -*- coding: utf-8 -*-
"""大模型配置生效状态检查 / 同步工具。

配置优先级：llm_config 表（管理端显式覆盖） > .env / 环境变量（见 agent/llm.py:load_config）。
本脚本用于把两侧对齐，换库或重导 SQL 后可一键重放：

    python scripts/apply_config.py          # 清空 llm_config 覆盖项 -> 让 .env 生效，并打印生效配置
    python scripts/apply_config.py --push   # 反向：把 .env 的值写进 llm_config（管理端页面可见可改）
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import settings  # noqa: E402


def _mask(value: str) -> str:
    value = value or ""
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "*" * (len(value) - 8) + value[-4:]


async def main(push: bool) -> int:
    from tortoise import Tortoise

    from agent import llm as llm_mod
    from models import LlmConfig

    await Tortoise.init(config=settings.TORTOISE_ORM)
    try:
        keys = list(llm_mod.DEFAULT_KEYS)
        for key in keys:
            row = await LlmConfig.filter(key=key).first()
            value = llm_mod.DEFAULT_KEYS[key] if push else ""
            if row:
                row.value = value
                await row.save()
            elif push:
                await LlmConfig.create(
                    key=key, value=value, remark=llm_mod.REMARKS.get(key),
                    secret=1 if key == "apiKey" else 0, editable=1,
                )
        config = await llm_mod.load_config(force=True)
        print("数据库：", settings.DB_URL)
        print("llm_config 覆盖项：", "已写入 .env 值" if push else "已清空（改用 .env / 环境变量）")
        print("-" * 56)
        print("生效配置：")
        for key in keys:
            value = config.get(key) or ""
            print(f"  {key:<12}= {_mask(value) if key == 'apiKey' else value}")
        print("-" * 56)
        print("引擎：", "大模型已启用" if llm_mod.llm_enabled(config) else "未配置 Key -> 本地规则引擎")
        print("向量库后端：", settings.VECTOR_BACKEND)
        return 0
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="同步 / 检查大模型配置生效状态")
    parser.add_argument("--push", action="store_true", help="把 .env 的值写入 llm_config 表")
    raise SystemExit(asyncio.run(main(parser.parse_args().push)))
