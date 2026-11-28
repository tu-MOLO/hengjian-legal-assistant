"""从公开仓库获取法律数据、清洗切分并写入 chunks.jsonl。

首选数据源：https://github.com/LawRefBook/Laws （公开法律数据仓库）。
下载依次尝试 jsDelivr 镜像、raw.githubusercontent、GitHub Contents API。
获取失败时如实报告，不写入任何数据、不声称已导入。
用法（在 backend 目录下）：
    python scripts/fetch_laws.py                 # 获取 P0 精选法律文件并重建索引
    python scripts/fetch_laws.py --no-index      # 仅获取与切分
    python scripts/fetch_laws.py --files "民法典/物权编.md"   # 指定文件（元数据自动推断）
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.services.rag import indexer  # noqa: E402
from app.services.rag.processing import (  # noqa: E402
    dedupe,
    extract_valid_from,
    parse_markdown_law,
)

REPO = "LawRefBook/Laws"
BRANCH = "master"
API_URL = f"https://api.github.com/repos/{REPO}"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
JSDELIVR_BASE = f"https://cdn.jsdelivr.net/gh/{REPO}@{BRANCH}"
API_CONTENTS = f"{API_URL}/contents"

LEVEL_BY_DIR = {
    "宪法": "法律",
    "宪法相关法": "法律",
    "民法典": "法律",
    "民法商法": "法律",
    "行政法": "法律",
    "经济法": "法律",
    "社会法": "法律",
    "刑法": "法律",
    "诉讼与非诉讼程序法": "法律",
    "生态环境法": "法律",
    "行政法规": "行政法规",
    "司法解释": "司法解释",
    "部门规章": "部门规章",
    "法律解释": "法律解释",
    "案例": "案例",
}

_DATE_IN_NAME = re.compile(r"\((\d{4}-\d{2}-\d{2})\)\.md$")


def _target(path: str, law_id: str, law_name: str, level: str, category: str,
            version: str = "", division: str = "") -> dict:
    return {
        "path": path,
        "law_id": law_id,
        "law_name": law_name,
        "level": level,
        "category": category,
        "version": version,
        "division": division,
    }


CIVIL = "中华人民共和国民法典"
CIVIL_VERSION = "2020-05-28"

# P0 精选：合同审查、劳动人事、民商事争议与主体资格直接相关
P0_TARGETS = [
    _target("民法典/总则.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "总则编"),
    _target("民法典/物权编.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "物权编"),
    _target("民法典/合同编.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "合同编"),
    _target("民法典/人格权编.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "人格权编"),
    _target("民法典/婚姻家庭编.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "婚姻家庭编"),
    _target("民法典/继承编.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "继承编"),
    _target("民法典/侵权责任编.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "侵权责任编"),
    _target("民法典/附则.md", "civil_code", CIVIL, "法律", "民法典", CIVIL_VERSION, "附则"),
    _target("民法商法/公司法(2023-12-29).md", "company_law", "中华人民共和国公司法", "法律", "民法商法", "2023-12-29"),
    _target("民法商法/消费者权益保护法(2013-10-25).md", "consumer_protection_law", "中华人民共和国消费者权益保护法", "法律", "民法商法", "2013-10-25"),
    _target("民法商法/电子商务法(2018-08-31).md", "ecommerce_law", "中华人民共和国电子商务法", "法律", "民法商法", "2018-08-31"),
    _target("民法商法/电子签名法(2019-04-23).md", "e_signature_law", "中华人民共和国电子签名法", "法律", "民法商法", "2019-04-23"),
    _target("社会法/劳动法(2018-12-29).md", "labor_law", "中华人民共和国劳动法", "法律", "社会法", "2018-12-29"),
    _target("社会法/劳动合同法(2012-12-28).md", "labor_contract_law", "中华人民共和国劳动合同法", "法律", "社会法", "2012-12-28"),
    _target("社会法/社会保险法(2018-12-29).md", "social_insurance_law", "中华人民共和国社会保险法", "法律", "社会法", "2018-12-29"),
    _target("经济法/产品质量法(2018-12-29).md", "product_quality_law", "中华人民共和国产品质量法", "法律", "经济法", "2018-12-29"),
    _target("经济法/价格法(1997-12-29).md", "price_law", "中华人民共和国价格法", "法律", "经济法", "1997-12-29"),
    _target("诉讼与非诉讼程序法/民事诉讼法(2023-09-01).md", "civil_procedure_law", "中华人民共和国民事诉讼法", "法律", "诉讼与非诉讼程序法", "2023-09-01"),
    _target("诉讼与非诉讼程序法/仲裁法(2025-09-12).md", "arbitration_law", "中华人民共和国仲裁法", "法律", "诉讼与非诉讼程序法", "2025-09-12"),
    _target("诉讼与非诉讼程序法/劳动争议调解仲裁法(2007-12-29).md", "labor_dispute_law", "中华人民共和国劳动争议调解仲裁法", "法律", "诉讼与非诉讼程序法", "2007-12-29"),
    _target("行政法规/劳动合同法实施条例(2008-09-18).md", "labor_contract_regulation", "劳动合同法实施条例", "行政法规", "行政法规", "2008-09-18"),
    _target("行政法规/工伤保险条例(2010-12-20).md", "work_injury_regulation", "工伤保险条例", "行政法规", "行政法规", "2010-12-20"),
    _target("行政法规/保障中小企业款项支付条例(2025-03-17).md", "sme_payment_regulation", "保障中小企业款项支付条例", "行政法规", "行政法规", "2025-03-17"),
    _target("行政法规/市场主体登记管理条例(2021-07-27).md", "market_entity_regulation", "市场主体登记管理条例", "行政法规", "行政法规", "2021-07-27"),
    _target("行政法规/消费者权益保护法实施条例(2024-03-15).md", "consumer_regulation", "消费者权益保护法实施条例", "行政法规", "行政法规", "2024-03-15"),
    _target("部门规章/市场监督管理总局/合同行政监督管理办法(2025-03-18).md", "contract_admin_measures", "合同行政监督管理办法", "部门规章", "部门规章", "2025-03-18"),
    _target("司法解释/最高人民法院关于适用《民法典》总则编若干问题的解释(2022-02-24).md", "spc_civil_general", "最高人民法院关于适用《民法典》总则编若干问题的解释", "司法解释", "司法解释", "2022-02-24"),
    _target("司法解释/最高人民法院关于适用《民法典》物权编的解释（一）(2020-12-29).md", "spc_civil_property", "最高人民法院关于适用《民法典》物权编的解释（一）", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于适用《民法典》合同编通则若干问题的解释(2023-12-04).md", "spc_civil_contract", "最高人民法院关于适用《民法典》合同编通则若干问题的解释", "司法解释", "司法解释", "2023-12-04"),
    _target("司法解释/最高人民法院关于适用《民法典》有关担保制度的解释(2020-12-31).md", "spc_guarantee", "最高人民法院关于适用《民法典》有关担保制度的解释", "司法解释", "司法解释", "2020-12-31"),
    _target("司法解释/最高人民法院关于适用《民法典》婚姻家庭编的解释（一）(2020-12-29).md", "spc_marriage_1", "最高人民法院关于适用《民法典》婚姻家庭编的解释（一）", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于适用《民法典》婚姻家庭编的解释（二）(2025-01-15).md", "spc_marriage_2", "最高人民法院关于适用《民法典》婚姻家庭编的解释（二）", "司法解释", "司法解释", "2025-01-15"),
    _target("司法解释/最高人民法院关于适用《民法典》继承编的解释（一）(2020-12-29).md", "spc_inheritance", "最高人民法院关于适用《民法典》继承编的解释（一）", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理买卖合同纠纷案件适用法律问题的解释(2020-12-29).md", "spc_sales", "最高人民法院关于审理买卖合同纠纷案件适用法律问题的解释", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理商品房买卖合同纠纷案件适用法律若干问题的解释(2020-12-29).md", "spc_commercial_housing", "最高人民法院关于审理商品房买卖合同纠纷案件适用法律若干问题的解释", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理城镇房屋租赁合同纠纷案件具体应用法律若干问题的解释(2020-12-29).md", "spc_lease", "最高人民法院关于审理城镇房屋租赁合同纠纷案件具体应用法律若干问题的解释", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理建设工程施工合同纠纷案件适用法律问题的解释（一）(2020-12-29).md", "spc_construction", "最高人民法院关于审理建设工程施工合同纠纷案件适用法律问题的解释（一）", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理融资租赁合同纠纷案件适用法律问题的解释(2020-12-29).md", "spc_financial_lease", "最高人民法院关于审理融资租赁合同纠纷案件适用法律问题的解释", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理民间借贷案件适用法律若干问题的规定(2020-12-29).md", "spc_private_lending", "最高人民法院关于审理民间借贷案件适用法律若干问题的规定", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理劳动争议案件适用法律问题的解释（一）(2020-12-29).md", "spc_labor_1", "最高人民法院关于审理劳动争议案件适用法律问题的解释（一）", "司法解释", "司法解释", "2020-12-29"),
    _target("司法解释/最高人民法院关于审理劳动争议案件适用法律问题的解释（二）(2025-07-31).md", "spc_labor_2", "最高人民法院关于审理劳动争议案件适用法律问题的解释（二）", "司法解释", "司法解释", "2025-07-31"),
    _target("司法解释/最高人民法院关于适用《仲裁法》若干问题的解释(2006-08-23).md", "spc_arbitration", "最高人民法院关于适用《仲裁法》若干问题的解释", "司法解释", "司法解释", "2006-08-23"),
]

# 仓库版本滞后于现行法：反不正当竞争法 2025-06-27 已修订、2025-10-15 施行，仓库仅存 2019 版，故不导入。
SKIPPED = [
    {
        "path": "经济法/反不正当竞争法(2019-04-23).md",
        "reason": "该法已于 2025-06-27 修订、2025-10-15 施行，仓库仅有 2019 版，导入会造成失效条文误引",
    }
]


def infer_meta(path: str) -> dict:
    top = path.split("/")[0]
    match = _DATE_IN_NAME.search(path)
    name = Path(path).stem
    name = _DATE_IN_NAME.sub("", Path(path).name)
    name = re.sub(r"^#+\s*", "", name).strip()
    return {
        "path": path,
        "law_id": "",
        "law_name": name,
        "level": LEVEL_BY_DIR.get(top, ""),
        "category": top,
        "version": match.group(1) if match else "",
        "division": "",
    }


def _candidate_urls(path: str) -> list[str]:
    encoded = quote(path)
    return [
        f"{JSDELIVR_BASE}/{encoded}",
        f"{RAW_BASE}/{encoded}",
        f"{API_CONTENTS}/{encoded}?ref={BRANCH}",
    ]


def fetch_text(client: httpx.Client, path: str, retries: int = 3) -> str:
    last: object = None
    for attempt in range(1, retries + 1):
        for url in _candidate_urls(path):
            try:
                resp = client.get(url)
                if resp.status_code == 404:
                    continue
                if resp.status_code != 200:
                    last = RuntimeError(f"HTTP {resp.status_code} {url}")
                    continue
                if "api.github.com" in url:
                    data = resp.json()
                    return base64.b64decode(data["content"]).decode("utf-8")
                return resp.text
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                last = exc
        time.sleep(min(1.2 * attempt, 4))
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
    if args.files:
        targets = [infer_meta(t.strip()) for t in args.files.split(",") if t.strip()]
    else:
        targets = [dict(t) for t in P0_TARGETS]

    raw_dir = Path(settings.laws_data_dir) / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/3] 数据源：https://github.com/{REPO}（branch={BRANCH}，优先 jsDelivr 镜像）")
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with httpx.Client(
        timeout=40, follow_redirects=True, headers={"User-Agent": "legal-assistant-fetch"}
    ) as client:
        meta = repo_meta(client)
        print("      仓库信息：" + json.dumps(meta, ensure_ascii=False))
        print(f"[2/3] 下载并解析 {len(targets)} 个法律文件 ...")

        all_chunks = []
        ok_files = []
        errors: list[str] = []
        for target in targets:
            path = target["path"]
            try:
                text = fetch_text(client, path)
                (raw_dir / Path(path).name).write_text(text, encoding="utf-8")
                law_name = target.get("law_name") or derive_law_name(text, path)
                law_id = target.get("law_id") or ""
                source_url = f"{RAW_BASE}/{quote(path)}"
                valid_from = extract_valid_from(text)
                chunks = parse_markdown_law(
                    text,
                    law_name=law_name,
                    source_url=source_url,
                    law_id=law_id,
                    division=target.get("division", ""),
                    level=target.get("level", ""),
                    category=target.get("category", ""),
                    version=target.get("version", ""),
                    publish=target.get("publish", ""),
                    valid_from=valid_from,
                    valid_to=target.get("valid_to", "2099-12-31"),
                    in_force=bool(target.get("in_force", True)),
                    region=target.get("region", ""),
                )
                if not chunks:
                    errors.append(f"{path}: 未解析出任何条文")
                    print(f"      ! {path} 未解析出条文")
                    continue
                all_chunks.extend(chunks)
                articles = sum(1 for c in chunks if c.chunk_type == "article")
                ok_files.append(
                    {
                        "path": path,
                        "law_name": law_name,
                        "law_id": chunks[0].law_id,
                        "level": chunks[0].level,
                        "version": chunks[0].version or target.get("version", ""),
                        "valid_from": valid_from,
                        "division": chunks[0].division,
                        "articles": articles,
                        "chunks": len(chunks),
                        "source_url": source_url,
                    }
                )
                print(f"      √ {law_name} {chunks[0].division}：{articles} 条（{path}）")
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

    levels: dict[str, int] = {}
    for c in chunks:
        if c.chunk_type == "article":
            levels[c.level] = levels.get(c.level, 0) + 1

    source = {
        "provider": "LawRefBook/Laws（GitHub 公开仓库，P0 精选）",
        "repo": f"https://github.com/{REPO}",
        "branch": meta.get("branch", BRANCH),
        "license": meta.get("license")
        or "仓库未提供明确许可证声明，使用时请遵守来源仓库说明及相关法律法规",
        "fetched_at": fetched_at,
        "files": ok_files,
        "level_counts": levels,
        "skipped": SKIPPED,
        "errors": errors,
        "note": "系统仅将条文正文用于检索增强；已按“每部法律取现行最新版本”原则筛选，不保证覆盖全部现行法律，请结合人工复核。",
    }
    indexer.source_file(settings).write_text(
        json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    law_ids = {c.law_id for c in chunks}
    articles = sum(1 for c in chunks if c.chunk_type == "article")
    print(
        f"\n[3/3] 切分完成：{len(law_ids)} 部法律、{articles} 条条文、"
        f"{len(chunks)} 个索引分块，已写入 chunks.jsonl"
    )
    print("      层级分布：" + json.dumps(levels, ensure_ascii=False))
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