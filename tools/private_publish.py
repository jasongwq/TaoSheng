#!/usr/bin/env python3
"""把私人版 debug APK 与 update.json 发布到 jasongwq/TaoSheng 的正式通道。

只依赖 gh CLI。先传安装包与设备卡，最后传 update.json，
保证手机在任何时刻拿到的清单都指向已存在的安装包。
"""
import argparse
import base64
import datetime
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

REPO = "jasongwq/TaoSheng"
TAG = "private-channel"
STATE_PATH = ".github/private-channel/state.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def gh(*args: str, check: bool = True) -> str:
    result = subprocess.run(["gh", *args, "-R", REPO], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise SystemExit(f"gh {' '.join(args)} 失败：{result.stderr.strip()}")
    return result.stdout.strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", type=Path, required=True)
    ap.add_argument("--version-code", type=int, required=True)
    ap.add_argument("--version-name", required=True)
    ap.add_argument("--build-seq", type=int, default=1)
    ap.add_argument("--upstream-tag", required=True)
    ap.add_argument("--state", type=Path, required=True, help="fork main 上的 state.json")
    ap.add_argument("--device-cards", type=Path, default=Path("."), help="含 device-cards.json 与 .sig 的目录")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    apk_name = f"TaoSheng-v{a.version_name}-arm64.apk"
    notes = f"自动构建自上游 {a.upstream_tag}"
    manifest = {
        "versionCode": a.version_code,
        "versionName": a.version_name,
        "notes": notes,
        "apk": {"file": apk_name, "sha256": sha256(a.apk), "size": a.apk.stat().st_size},
        "patches": [],
    }
    state = {
        "upstreamTag": a.upstream_tag,
        "lastVersionCode": a.version_code,
        "lastVersionName": a.version_name,
        "buildSeq": a.build_seq,
        "builtAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    work = Path(tempfile.mkdtemp(prefix="taosheng-private-"))
    staged = work / apk_name
    shutil.copyfile(a.apk, staged)
    update = work / "update.json"
    update.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    state_file = work / "state.json"
    state_file.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")

    cards = a.device_cards / "device-cards.json"
    cards_sig = a.device_cards / "device-cards.json.sig"
    if not cards.is_file() or not cards_sig.is_file():
        raise SystemExit(f"设备卡文件缺失：{cards} / {cards_sig}")

    if a.dry_run:
        print(update.read_text())
        print(state_file.read_text())
        return

    if gh("release", "view", TAG, check=False) == "":
        gh("release", "create", TAG, "--title", "涛声私人版", "--notes", "由 CI 自动更新，使用正式通道", "--latest")
    else:
        gh("release", "edit", TAG, "--latest")

    gh("release", "upload", TAG, str(staged), "--clobber")
    gh("release", "upload", TAG, str(cards), str(cards_sig), "--clobber")
    gh("release", "upload", TAG, str(update), "--clobber")

    content = base64.b64encode(state_file.read_bytes()).decode()
    cmd = ["gh", "api", "-X", "PUT", f"repos/{REPO}/contents/{STATE_PATH}",
           "-f", "message=chore: 记录私人版构建状态 [skip ci]", "-f", f"content={content}"]
    # 这里已写完整 repos/... 路径，不能再带 -R，否则 URL 会拼错导致读不到旧 sha。
    existing = subprocess.run(
        ["gh", "api", f"repos/{REPO}/contents/{STATE_PATH}", "-f", "ref=main"],
        capture_output=True, text=True)
    if existing.returncode != 0:
        raise SystemExit(f"读不到状态文件：{existing.stderr.strip()}")
    cmd += ["-f", f"sha={json.loads(existing.stdout)['sha']}"]
    subprocess.run(cmd, check=True)
    print(f"已发布 {a.version_name}（{a.version_code}）到 {REPO} 的 {TAG} release")


if __name__ == "__main__":
    main()
