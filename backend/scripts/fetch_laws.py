"""从公开仓库获取法律数据、清洗切分并写入 chunks.jsonl。

首选数据源：https://github.com/LawRefBook/Laws （公开法律数据仓库）。
获取失败时如实报告，不写入任何数据、不声称已导入。
用法（在 backend 目录下）：
    python scripts/fetch_laws.py                 # 获取默认法律文件并重建索引
    python scripts/fetch_laws.py --no-index      # 仅获取与切分
    python scripts/fetch_laws.py --files "民法典/合同编.md"   # 指定文件
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.services.rag import indexer  # noqa: E402
from app.services.rag.processing import dedupe, parse_markdown_law  # noqa: E402

REPO = "LawRefBook/Laws"
BRANCH = "master"
API_URL = f"https://api.github.com/repos/{REPO}"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"

# 覆盖买卖、租赁、服务、劳动合同相关的主要法律条文
DEFAULT_TARGETS = [
    "民法典/合同编.md",
    "民法典/总则.md",
    "社会法/劳动合同法(2012-12-28).md",
    "经济法/产品质量法(2018-12-29).md",
    "经济法/价格法(1997-12-29).md",
]


def fetch_text(client: httpx.Client, path: str, retries: int = 4) -> str:
    url = f"{RAW_BASE}/{quote(path)}"
    last: object = None
    for attempt in range(1, retries + 1):
        try:
            resp = client.get(url)
            if resp.status_code == 200:
                return resp.text
            if resp.status_code == 404:
                raise FileNotFoundError(f"仓库中不存在文件：{path}")
            last = RuntimeError(f"HTTP {resp.status_code}")
        except httpx.HTTPError as exc:
            last = exc
        time.sleep(min(1.5 * attempt, 5))
    raise RuntimeError(f"下载失败：{path}（{last}）")


def repo_meta(client: httpx.Client) -> dict:
    try:
        resp = client.get(API_URL)
        if resp.status_code == 200:
            d = resp.json()
            lic = d.get("license") or {}
            return {
                "repo": d.get("full_name"),
                "branch": d.get("default_branch", BRANCH),
                "stars": d.get("stargazers_count"),
                "license": lic.get("spdx_id") or lic.get("name"),
                "description": d.get("description"),
            }
        return {"repo": REPO, "error": f"API HTTP {resp.status_code}"}
    except Exception as exc:  # noqa: BLE001
        return {"repo": REPO, "error": str(exc)}


def derive_law_name(text: str, path: str) -> str:
    h1s = [ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")]
    if not h1s:
        return Path(path).stem
    name = h1s[0]
    for h in h1s[1:]:
        if "编" in h and len(h) <= 8:
            return f"{name}·{h}"
    return name


def main() -> None:
    parser = argparse.ArgumentParser(description="从 LawRefBook/Laws 获取并切分法律条文")
    parser.add_argument("--files", help="逗号分隔的仓库内文件路径")
    parser.add_argument("--no-index", action="store_true", help="仅获取与切分，不重建索引")
    args = parser.parse_args()

    settings = get_settings()
    targets = (
        [t.strip() for t in args.files.split(",") if t.strip()]
        if args.files
        else list(DEFAULT_TARGETS)
    )
    raw_dir = Path(settings.laws_data_dir) / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/3] 首选数据源：https://github.com/{REPO}（branch={BRANCH}）")
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with httpx.Client(
        timeout=45, follow_redirects=True, headers={"User-Agent": "legal-assistant-fetch"}
    ) as client:
        meta = repo_meta(client)
        print("      仓库信息：" + json.dumps(meta, ensure_ascii=False))
        print(f"[2/3] 下载并解析 {len(targets)} 个法律文件 ...")

        all_chunks = []
        ok_files = []
        errors: list[str] = []
        for path in targets:
            try:
                text = fetch_text(client, path)
                (raw_dir / Path(path).name).write_text(text, encoding="utf-8")
                law_name = derive_law_name(text, path)
                source_url = f"{RAW_BASE}/{quote(path)}"
                chunks = parse_markdown_law(text, law_name=law_name, source_url=source_url)
                if not chunks:
                    errors.append(f"{path}: 未解析出任何条文")
                    print(f"      ! {path} 未解析出条文")
                    continue
                all_chunks.extend(chunks)
                ok_files.append(
                    {"path": path, "law_name": law_name, "articles": len(chunks), "source_url": source_url}
                )
                print(f"      √ {law_name}：{len(chunks)} 条（{path}）")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{path}: {exc}")
                print(f"      × {path} 获取/解析失败：{exc}")

    if not all_chunks:
        print("\n获取失败：未获得任何法律条文，未写入任何数据，RAG 仍不可用。")
        print("失败明细：")
        for e in errors:
            print("  -", e)
        sys.exit(2)

    chunks = dedupe(all_chunks)
    indexer.save_chunks(chunks, settings)

    source = {
        "provider": "LawRefBook/Laws（GitHub 公开仓库）",
        "repo": f"https://github.com/{REPO}",
        "branch": meta.get("branch", BRANCH),
        "license": meta.get("license")
        or "仓库未提供明确许可证声明，使用时请遵守来源仓库说明及相关法律法规",
        "fetched_at": fetched_at,
        "files": ok_files,
        "errors": errors,
        "note": "系统仅将条文正文用于检索增强，不保证覆盖全部现行法律；请结合人工复核。",
    }
    indexer.source_file(settings).write_text(
        json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    laws = sorted({c.law_name for c in chunks})
    print(f"\n[3/3] 切分完成：{len(laws)} 部法律，共 {len(chunks)} 条条文，已写入 chunks.jsonl")
    print("      涉及法律：" + "、".join(laws))
    if errors:
        print("      部分文件失败：")
        for e in errors:
            print("        -", e)

    if args.no_index:
        print("\n已跳过索引重建（--no-index）。请运行：python scripts/build_index.py")
        return

    print("\n正在构建向量索引 ...")
    manifest = indexer.build_index(settings)
    print("索引构建完成：")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()