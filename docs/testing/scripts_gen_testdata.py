# -*- coding: utf-8 -*-
"""按需生成上传边界探针图 testdata/oversize.png。

该文件约 16MB，属可再生的测试产物，不入库（见根目录 .gitignore）；
`scripts_qa_api.py` 的 TC-API-29 与 `scripts_qa_api2.py` 的 TC-API-50 依赖它验证
「超过 MAX_IMAGE_MB 的大图被后端拒绝」，跑回归前先执行本脚本即可：

    python docs/testing/scripts_gen_testdata.py            # 默认 16MB
    python docs/testing/scripts_gen_testdata.py --mb 20    # 自定义大小
    python docs/testing/scripts_gen_testdata.py --force    # 已存在也重新生成

用随机噪声填充，保证 PNG 无法被压缩掉、体积稳定贴近目标值。
"""
import argparse
import os
import random

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "testdata", "oversize.png")
# 边长 1600 的噪声图约 7.7MB，按目标体积线性放大边长
BASE_SIDE, BASE_MB = 1600, 7.7


def build(target_mb: float) -> str:
    side = max(320, int(BASE_SIDE * (target_mb / BASE_MB) ** 0.5))
    rnd = random.Random(20261206)  # 固定种子，多次生成结果一致
    img = Image.new("RGB", (side, side))
    img.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256))
                 for _ in range(side * side)])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img.save(OUT, format="PNG", compress_level=1)
    return OUT


def main():
    parser = argparse.ArgumentParser(description="生成 oversize.png 探针图")
    parser.add_argument("--mb", type=float, default=16.0, help="目标体积（MB），默认 16")
    parser.add_argument("--force", action="store_true", help="已存在时也重新生成")
    args = parser.parse_args()

    if os.path.exists(OUT) and not args.force:
        size_mb = os.path.getsize(OUT) / 1024 / 1024
        print(f"已存在，跳过：{OUT}（{size_mb:.1f} MB）；需重建请加 --force")
        return

    path = build(args.mb)
    print(f"已生成：{path}（{os.path.getsize(path) / 1024 / 1024:.1f} MB）")


if __name__ == "__main__":
    main()
