# -*- coding: utf-8 -*-
"""通过 GitHub Git Data API 推送本地 HEAD 的树与提交（规避 git smart HTTP pack 协商失败）。

用法：$env:GH_TOKEN = '<PAT>'; python scripts/push_github_api.py
**为什么不用 git push**：本机 Git HTTP 客户端与 GitHub 协商 pack 时曾出现
`remote unpack failed: index-pack failed`，改用 Git Data API 逐 blob 上传可靠。
"""
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

OWNER = "jackbon-cyber"
REPO = "bookshop-production-eval"
API = "https://api.github.com"
TOKEN = os.environ.get("GH_TOKEN", "")
if not TOKEN:
    token_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".gh_token_tmp")
    if os.path.exists(token_file):
        TOKEN = open(token_file, encoding="utf-8").read().strip()
if not TOKEN:
    raise SystemExit("GH_TOKEN is required")


def api(method: str, path: str, body: dict = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{API}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "bookshop-eval-push",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"{method} {path} -> {exc.code}: {exc.read().decode('utf-8')[:400]}")


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").strip()


def main():
    ref = api("GET", f"/repos/{OWNER}/{REPO}/git/ref/heads/master")
    base_commit_sha = ref["object"]["sha"]
    base_commit = api("GET", f"/repos/{OWNER}/{REPO}/git/commits/{base_commit_sha}")
    base_tree_sha = base_commit["tree"]["sha"]
    local_head = git("rev-parse", "HEAD")

    local_head = git("rev-parse", "HEAD")

    # 对比远端基线树与本地 HEAD 树，确保所有本地改动（含多个提交）都同步。
    # 远端基线可能不在本地提交历史中，因此直接比较两棵完整树。
    remote_tree = api("GET", f"/repos/{OWNER}/{REPO}/git/trees/{base_tree_sha}?recursive=1")
    remote_files = {
        item["path"]: item["sha"]
        for item in remote_tree.get("tree", [])
        if item.get("type") == "blob"
    }
    local_tree_lines = git("ls-tree", "-r", "-z", local_head).split("\0")
    local_files = {}
    for line in local_tree_lines:
        if not line:
            continue
        meta, path = line.split("\t", 1)
        mode, _, sha = meta.split(" ")
        local_files[path] = (mode, sha)

    tree_entries = []
    for path, (mode, sha) in local_files.items():
        if remote_files.get(path) == sha:
            continue
        content = subprocess.check_output(["git", "cat-file", "blob", sha])
        blob = api("POST", f"/repos/{OWNER}/{REPO}/git/blobs", {
            "content": base64.b64encode(content).decode("ascii"),
            "encoding": "base64",
        })
        tree_entries.append({"path": path, "mode": mode, "type": "blob", "sha": blob["sha"]})

    # 本地已删除但远端仍存在的文件，显式置空 SHA 以删除
    for path in sorted(set(remote_files) - set(local_files)):
        tree_entries.append({"path": path, "mode": "100644", "type": "blob", "sha": None})

    tree = api("POST", f"/repos/{OWNER}/{REPO}/git/trees", {
        "base_tree": base_tree_sha,
        "tree": tree_entries,
    }) if tree_entries else {"sha": base_tree_sha}

    # 汇总本地相对远端基线的全部提交信息，避免丢失中间提交说明
    base_commit_in_local = None
    try:
        git("merge-base", "--is-ancestor", base_commit_sha, local_head)
        base_commit_in_local = base_commit_sha
    except subprocess.CalledProcessError:
        pass
    if base_commit_in_local:
        msg = git("log", "--format=%h %s", f"{base_commit_in_local}..{local_head}")
        if not msg:
            print("Already up to date")
            return
    else:
        msg = git("log", "-1", "--pretty=%B", local_head)
    commit = api("POST", f"/repos/{OWNER}/{REPO}/git/commits", {
        "message": msg,
        "tree": tree["sha"],
        "parents": [base_commit_sha],
    })
    api("PATCH", f"/repos/{OWNER}/{REPO}/git/refs/heads/master", {"sha": commit["sha"], "force": False})
    print(f"Pushed {len(tree_entries)} entries -> {commit['sha']}")


if __name__ == "__main__":
    main()
