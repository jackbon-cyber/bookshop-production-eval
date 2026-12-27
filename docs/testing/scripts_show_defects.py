# -*- coding: utf-8 -*-
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "defects.md")
text = open(path, encoding="utf-8").read()
blocks = re.split(r"(?m)^(?=### DEF-)", text)
want = sys.argv[1:] or ["DEF-006", "DEF-030"]
for b in blocks:
    head = b[:14]
    if any(w in head for w in want):
        print(b.rstrip()[:1800])
        print("-" * 70)
