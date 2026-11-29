"""合同审查工作台测试：锚定、契约、状态、批量、导出与旧数据兼容。"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app import repository
from app.enums import ContractType, SourceType, Stance
from app.main import app
from app.schemas import ClauseSegment, ContractReviewResponse, RiskItem
from app.services.review_schema import validate_review_output
from app.services.workbench import apply_patches, build_workbench, locate_quote


def _risk(quote: str, revised: str = "改后文本", op: str = "replace") -> RiskItem:
    return RiskItem(
        id="r1",
        risk_level="high",
        risk_type="付款条款风险",
        clause_index=1,
        clause_location="第一条",
        original_text=quote,
        description="付款期限不明确",
        suggestion="明确付款期限",
        op=op,
        anchor_quote=quote,
        revised_text=revised,
    )


def _clauses() -> list[ClauseSegment]:
    return [
        ClauseSegment(index=1, heading="第一条 付款", text="甲方应在收到发票后30日内付款。逾期按日万分之五计息。"),
        ClauseSegment(index=2, heading="第二条 交付", text="乙方应于合同签订后三十日内交付设备。"),
    ]


def test_anchor_exact_and_patch_applied(isolated_env):
    wb = build_workbench(review_id="r", risks=[_risk("甲方应在收到发票后30日内付款。")], clauses=_clauses())
    change = wb["changes"][0]
    assert change["anchor_status"] == "ok"
    assert change["block_id"] == "b1"
    assert change["patchable"] is True

    change["status"] = "accepted"
    patched = apply_patches(_clauses()[0].text, [change])
    assert "改后文本" in patched
    assert "30日内付款" not in patched


def test_anchor_tolerates_punctuation_and_space(isolated_env):
    quote = "甲方应在收到发票后30日内付款"  # 去掉句号
    start, end, quality = locate_quote(_clauses()[0].text, quote)
    assert quality == "ok"
    assert _clauses()[0].text[start:end].startswith("甲方应在收到发票后30日内付款")

    spaced = "甲方应在 收到发票后 30 日内付款。"
    start2, end2, quality2 = locate_quote(_clauses()[0].text, spaced)
    assert quality2 == "ok"
    assert start2 == start


def test_anchor_failure_is_kept_not_dropped(isolated_env):
    wb = build_workbench(
        review_id="r", risks=[_risk("原文中根本不存在的句子，用于验证兜底。")], clauses=_clauses()
    )
    assert len(wb["changes"]) == 1
    change = wb["changes"][0]
    assert change["anchor_status"] == "failed"
    assert change["start"] == -1
    assert change["patchable"] is False
    assert change["anchor_note"]


def test_delete_and_insert_ops(isolated_env):
    delete = build_workbench(
        review_id="r", risks=[_risk("逾期按日万分之五计息。", revised="", op="delete")], clauses=_clauses()
    )["changes"][0]
    delete["status"] = "accepted"
    assert "逾期" not in apply_patches(_clauses()[0].text, [delete])

    insert = build_workbench(
        review_id="r",
        risks=[_risk("乙方应于合同签订后三十日内交付设备。", revised="交付前应完成出厂验收。", op="insert_before")],
        clauses=_clauses(),
    )["changes"][0]
    insert["status"] = "accepted"
    out = apply_patches(_clauses()[1].text, [insert])
    assert out.startswith("交付前应完成出厂验收。")


def test_legacy_output_validated_as_compatible():
    legacy = {"risks": [{"original_text": "原文", "description": "说明", "risk_level": "high"}]}
    assert validate_review_output(legacy) == []


def test_new_output_schema_rejects_missing_fields():
    bad = {"risks": [{"clause": "第一条", "op": "replace"}]}
    errors = validate_review_output(bad)
    assert errors, "缺字段必须被 schema 拦下"


def _create_review(client: TestClient) -> str:
    resp = client.post(
        "/api/contracts/review",
        json={
            "contract_type": "sales",
            "stance": "neutral",
            "sample_id": "sample_sales_01",
            "rag_enabled": False,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def test_workbench_endpoint_and_status_flow(isolated_env, monkeypatch):
    with TestClient(app) as client:
        review_id = _create_review(client)
        wb = client.get(f"/api/contracts/reviews/{review_id}/workbench")
        assert wb.status_code == 200, wb.text
        data = wb.json()
        assert data["document"]["blocks"]
        assert data["changes"]
        assert data["stats"]["total"] == len(data["changes"])

        changed = next(c for c in data["changes"] if c["patchable"])
        cid = changed["change_id"]
        resp = client.patch(
            f"/api/contracts/reviews/{review_id}/changes/{cid}", json={"status": "accepted"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["change"]["status"] == "accepted"
        assert resp.json()["stats"]["accepted"] == 1

        # 接受只改状态，不触发模型调用
        def _boom(*args, **kwargs):  # pragma: no cover - 只用于断言未被调用
            raise AssertionError("接受/拒绝不应调用模型")

        monkeypatch.setattr("app.routers.contracts.run_contract_review", _boom)

        batch = client.post(
            f"/api/contracts/reviews/{review_id}/changes/batch",
            json={"change_ids": [cid], "status": "rejected"},
        )
        assert batch.status_code == 200, batch.text
        reloaded = client.get(f"/api/contracts/reviews/{review_id}/workbench").json()
        target = next(c for c in reloaded["changes"] if c["change_id"] == cid)
        assert target["status"] == "rejected"


def test_edit_suggestion_then_accept(isolated_env):
    with TestClient(app) as client:
        review_id = _create_review(client)
        data = client.get(f"/api/contracts/reviews/{review_id}/workbench").json()
        target = next(c for c in data["changes"] if c["anchor_status"] == "ok")
        resp = client.patch(
            f"/api/contracts/reviews/{review_id}/changes/{target['change_id']}",
            json={"revised_text": "人工改写后的条款文本", "status": "accepted"},
        )
        assert resp.status_code == 200, resp.text
        change = resp.json()["change"]
        assert change["revised_text"] == "人工改写后的条款文本"
        assert change["patchable"] is True


def test_comment_is_persisted(isolated_env):
    with TestClient(app) as client:
        review_id = _create_review(client)
        data = client.get(f"/api/contracts/reviews/{review_id}/workbench").json()
        cid = data["changes"][0]["change_id"]
        resp = client.patch(
            f"/api/contracts/reviews/{review_id}/changes/{cid}",
            json={"comment": "此处需与业务确认账期"},
        )
        assert resp.status_code == 200, resp.text
        assert len(resp.json()["change"]["comments"]) == 1

        reloaded = client.get(f"/api/contracts/reviews/{review_id}/workbench").json()
        target = next(c for c in reloaded["changes"] if c["change_id"] == cid)
        assert target["comments"][0]["text"] == "此处需与业务确认账期"


def test_overlapping_patches_keep_first(isolated_env):
    """变更重叠时只应用位置靠前的一条，另一条保留待处理，不产生错位文本。"""
    first = _risk("甲方应在收到发票后30日内付款。")
    second = _risk("收到发票后30日内付款")
    second.id = "r2"
    second.revised_text = "另一套改法"
    wb = build_workbench(review_id="r", risks=[first, second], clauses=_clauses())
    for change in wb["changes"]:
        change["status"] = "accepted"
    patched = apply_patches(_clauses()[0].text, wb["changes"])
    assert "改后文本" in patched
    assert "另一套改法" not in patched


def test_export_three_kinds(isolated_env):
    with TestClient(app) as client:
        review_id = _create_review(client)
        for kind in ("report", "clean", "tracked"):
            resp = client.get(f"/api/contracts/reviews/{review_id}/export", params={"kind": kind})
            assert resp.status_code == 200, (kind, resp.text)
            assert resp.content[:2] == b"PK"
        assert client.get(f"/api/contracts/reviews/{review_id}/export", params={"kind": "x"}).status_code == 400


def test_legacy_record_still_opens(isolated_env):
    """模拟改造前的存量记录：只有 result_json，没有 workbench_json。"""
    review_id = "legacy001"
    payload = ContractReviewResponse(
        id=review_id,
        title="存量合同",
        source_type=SourceType.PASTE,
        contract_type=ContractType.SALES,
        stance=Stance.NEUTRAL,
        status="succeeded",
        overall_summary="旧版结果",
        overall_risk_level="medium",
        risks=[
            RiskItem(
                id="old1",
                risk_level="medium",
                risk_type="付款条款风险",
                clause_index=1,
                clause_location="第一条",
                original_text="甲方应在收到发票后30日内付款。",
                description="付款期限不明确",
                suggestion="明确付款期限",
            )
        ],
        clauses=_clauses(),
        created_at=repository.now_iso(),
        updated_at=repository.now_iso(),
    )
    repository.insert_review(
        review_id=review_id,
        title=payload.title,
        filename=None,
        source_type="paste",
        contract_type="sales",
        stance="neutral",
        status="succeeded",
        raw_text="原文",
        result=payload.model_dump(mode="json"),
        rag_enabled=False,
    )
    with TestClient(app) as client:
        resp = client.get(f"/api/contracts/reviews/{review_id}/workbench")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["changes"][0]["anchor_status"] == "ok"
        # 旧输出没有编辑指令，可定位但不可直接打补丁
        assert data["changes"][0]["patchable"] is False

        export = client.get(f"/api/contracts/reviews/{review_id}/export", params={"kind": "clean"})
        assert export.status_code == 200
