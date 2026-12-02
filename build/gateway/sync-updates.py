#!/usr/bin/env python3
"""
从 GitHub Release 同步安装包到网关的 /opt/rgtg/updates/（供客户端在线升级下载）

用法（在网关上运行，或通过 sync-updates 的 systemd timer 定时跑）：
    python3 sync-updates.py                 # 同步所有已发布 Release 里最新的安装包
    python3 sync-updates.py v0.11.0         # 只同步指定 tag

依赖：/opt/rgtg/data/github.token（PAT，需 repo 读权限），更新目录 /opt/rgtg/updates/
保留策略：只保留最近 3 个安装包（跟 release/ 一致）
"""
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request

REPO = os.environ.get("RGTG_REPO", "czhiw/reagent-project")
TOKEN_FILE = "/opt/rgtg/data/github.token"
DEST = "/opt/rgtg/updates"
KEEP = 3
ASSET_RE = re.compile(r"^Reagent-Setup-(\d+\.\d+\.\d+)-x64\.exe$", re.I)


def token():
    with open(TOKEN_FILE, encoding="utf-8") as fh:
        return fh.read().strip()


def api(path):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}{path}",
        headers={
            "Authorization": f"Bearer {token()}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "reagent-gateway",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def version_key(text):
    return tuple(int(x) for x in text.split("."))


def download(url, dest, size):
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token()}",
            "Accept": "application/octet-stream",
            "User-Agent": "reagent-gateway",
        },
    )
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=600) as resp, open(tmp, "wb") as fh:
        shutil.copyfileobj(resp, fh, 1024 * 1024)
    if size and os.path.getsize(tmp) != size:
        os.unlink(tmp)
        raise RuntimeError(f"大小不匹配：期望 {size}，实际 {os.path.getsize(tmp)}")
    os.replace(tmp, dest)


def main():
    os.makedirs(DEST, exist_ok=True)
    only_tag = sys.argv[1] if len(sys.argv) > 1 else None

    releases = api("/releases?per_page=10")
    targets = []
    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        if only_tag and rel.get("tag_name") != only_tag:
            continue
        for asset in rel.get("assets", []):
            m = ASSET_RE.match(asset["name"])
            if not m:
                continue
            targets.append((version_key(m.group(1)), asset["name"], asset["url"], asset["size"]))

    if not targets:
        print("没有可同步的安装包")
        return 1

    targets.sort(key=lambda item: item[0])
    if only_tag:
        wanted = targets
    else:
        wanted = targets[-KEEP:]

    for ver, name, url, size in wanted:
        dest = os.path.join(DEST, name)
        if os.path.exists(dest) and os.path.getsize(dest) == size:
            print(f"已存在，跳过：{name}")
            continue
        print(f"下载 {name}（{size / 1048576:.1f} MiB）…", flush=True)
        download(url, dest, size)
        print(f"  -> {dest}")

    # 保留最近 KEEP 个
    have = []
    for fname in os.listdir(DEST):
        m = ASSET_RE.match(fname)
        if m:
            have.append((version_key(m.group(1)), fname))
    have.sort()
    for _, fname in have[:-KEEP]:
        os.unlink(os.path.join(DEST, fname))
        print(f"清理旧包：{fname}")

    have.sort()
    print("当前更新目录：")
    for _, fname in have[-KEEP:]:
        print(f"  {fname}  {os.path.getsize(os.path.join(DEST, fname)) / 1048576:.1f} MiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
