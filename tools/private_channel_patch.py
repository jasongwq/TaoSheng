#!/usr/bin/env python3
"""私人版 CI 地址补丁：把上游写死的更新、设备卡地址改到 jasongwq/TaoSheng。

只在 CI 检出上游源码后对临时工作树执行，不修改仓库源文件。
上游文件结构变化导致匹配失败时直接报错，避免发布出仍指向上游的包。
"""
import argparse
import json
import re
from pathlib import Path

FORK = "jasongwq/TaoSheng"
UPSTREAM_GH = "0xCoach/TaoSheng"
UPSTREAM_MS = "OpenRecode/TaoSheng-releases"

UPDATE_SOURCES = '''internal object UpdateSources {
    const val GITHUB_LATEST_DIR = "https://github.com/jasongwq/TaoSheng/releases/latest/download/"
    const val GITHUB_LATEST = GITHUB_LATEST_DIR + "update.json"
    const val GITHUB_RELEASE = "https://github.com/jasongwq/TaoSheng/releases/download/"
    // 设备卡 JSON 与 .sig 随私人版一起放在 latest release 上。
    const val MODELSCOPE = GITHUB_LATEST_DIR
    const val MODELSCOPE_PREVIEW = GITHUB_LATEST_DIR
    const val GITHUB_PREVIEW = GITHUB_LATEST_DIR + "update-preview.json"
    val preview = listOf(
        UpdateSource("github-preview", GITHUB_PREVIEW) { _, file -> GITHUB_LATEST_DIR + file },
    )
    val official = listOf(
        UpdateSource("github", GITHUB_LATEST) { _, file -> GITHUB_LATEST_DIR + file },
    )
}
'''


def replace_once(path: Path, pattern: str, replacement: str, flags=0) -> None:
    text = path.read_text()
    result, count = re.subn(pattern, replacement, text, count=1, flags=flags)
    if count != 1:
        raise SystemExit(f"补丁目标未匹配：{path} / {pattern[:60]}")
    path.write_text(result)


def version_key(name: str) -> tuple:
    return tuple(int(x) for x in name.split("."))


def read_upstream_version(gradle: Path) -> tuple[int, str]:
    text = gradle.read_text()
    code = re.search(r"^\s*versionCode\s*=\s*(\d+)", text, re.M)
    name = re.search(r'^\s*versionName\s*=\s*"([0-9]+(?:\.[0-9]+)+)"', text, re.M)
    if not code or not name:
        raise SystemExit(f"读不到上游版本号：{gradle}")
    return int(code.group(1)), name.group(1)


def next_version(upstream_code: int, upstream_name: str, state: dict) -> tuple[int, str, int]:
    """保持上游版本号，尾部直接拼两位递增序号（0.10.2 → 0.10.201、0.10.202）。"""
    last_code = int(state.get("lastVersionCode", 0))
    last_name = state.get("lastVersionName", "")
    seq = int(state.get("buildSeq", 0)) + 1
    while True:
        code = max(upstream_code, last_code) + 1
        suffix = f"{seq:02d}" if seq < 100 else str(seq)
        name = f"{upstream_name}{suffix}"
        if not last_name or version_key(name) > version_key(last_name):
            return code, name, seq
        seq += 1


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, required=True, help="fork main 上的 state.json")
    ap.add_argument("--build-gradle", type=Path, default=Path("app/build.gradle.kts"))
    ap.add_argument("--out", type=Path, help="写入 version_code / version_name 的 GITHUB_OUTPUT 文件")
    a = ap.parse_args()

    state = json.loads(a.state.read_text())
    upstream_code, upstream_name = read_upstream_version(a.build_gradle)
    code, name, seq = next_version(upstream_code, upstream_name, state)

    update_sources = Path("app/src/main/java/app/resound/update/UpdateManifest.kt")
    device_cards = Path("app/src/main/java/app/resound/update/UpdateRemote.kt")
    publish = Path("scripts/publish_update.py")

    replace_once(update_sources, r"internal object UpdateSources \{.*?\n\}\n", UPDATE_SOURCES, re.S)
    replace_once(
        device_cards,
        re.escape(f"https://raw.githubusercontent.com/{UPSTREAM_GH}/main/device-cards.json"),
        f"https://raw.githubusercontent.com/{FORK}/main/device-cards.json",
    )
    replace_once(publish, r'^REPO_GH = "0xCoach/TaoSheng"$', f'REPO_GH = "{FORK}"', re.M)
    replace_once(a.build_gradle, r"(\n\s*versionCode\s*=\s*)\d+", rf"\g<1>{code}")
    replace_once(a.build_gradle, r'(\n\s*versionName\s*=\s*")([0-9]+(?:\.[0-9]+)+)(")', rf"\g<1>{name}\g<3>")

    for path in (update_sources, device_cards):
        text = path.read_text()
        if UPSTREAM_GH in text or UPSTREAM_MS in text:
            raise SystemExit(f"补丁后仍有上游地址：{path}")

    if a.out:
        with a.out.open("a") as out:
            out.write(f"version_code={code}\nversion_name={name}\nbuild_seq={seq}\n")
    print(json.dumps({"versionCode": code, "versionName": name, "buildSeq": seq,
                      "upstreamVersionCode": upstream_code, "upstreamVersionName": upstream_name},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
