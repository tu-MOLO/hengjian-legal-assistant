"""后端接口集成测试（模拟模型 + 隔离数据目录）。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health(isolated_env):
    with TestClient(app) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


def test_review_flow_and_export(isolated_env):
    with TestClient(app) as client:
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
        data = resp.json()
        assert data["risks"]
        rid = data["id"]

        assert client.get("/api/contracts/reviews").status_code == 200
        detail = client.get(f"/api/contracts/reviews/{rid}")
        assert detail.status_code == 200
        assert detail.json()["id"] == rid

        export = client.get(f"/api/contracts/reviews/{rid}/export")
        assert export.status_code == 200
        assert export.content[:2] == b"PK"  # DOCX(zip) 魔数

        md = client.get(f"/api/contracts/reviews/{rid}/export", params={"kind": "markdown"})
        assert md.status_code == 200
        assert md.headers["content-type"].startswith("text/markdown")
        assert "# 合同审查报告" in md.text
        assert "免责声明" in md.text


def test_custom_contract_type_roundtrip(isolated_env):
    """自定义类型走 other 枚举 + 独立名称字段，历史列表与详情都能回显。"""
    with TestClient(app) as client:
        resp = client.post(
            "/api/contracts/review",
            json={
                "contract_type": "other",
                "custom_contract_type": "保密协议",
                "stance": "neutral",
                "raw_text": (
                    "第一条 保密信息\n乙方应对甲方的商业秘密承担保密义务。\n"
                    "第二条 违约责任\n任何一方违反本协议，应赔偿对方损失。\n"
                    "第三条 争议解决\n争议提交甲方所在地法院管辖。"
                ),
                "rag_enabled": False,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["contract_type"] == "other"
        assert data["custom_contract_type"] == "保密协议"

        rid = data["id"]
        detail = client.get(f"/api/contracts/reviews/{rid}").json()
        assert detail["custom_contract_type"] == "保密协议"
        listed = client.get("/api/contracts/reviews").json()
        assert any(r["custom_contract_type"] == "保密协议" for r in listed)

        # 预设类型不应携带自定义名，避免展示层混淆。
        preset = client.post(
            "/api/contracts/review",
            json={
                "contract_type": "sales",
                "custom_contract_type": "不该生效",
                "stance": "neutral",
                "sample_id": "sample_sales_01",
                "rag_enabled": False,
            },
        ).json()
        assert preset["custom_contract_type"] is None


def test_review_with_rag_flag(isolated_env):
    with TestClient(app) as client:
        resp = client.post(
            "/api/contracts/review",
            json={
                "contract_type": "labor",
                "stance": "party_a",
                "sample_id": "sample_labor_01",
                "rag_enabled": True,
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["risks"] or body["missing_clauses"]


def test_review_roundtrips_warnings(isolated_env):
    with TestClient(app) as client:
        resp = client.post(
            "/api/contracts/review",
            json={
                "contract_type": "sales",
                "stance": "neutral",
                "sample_id": "sample_sales_01",
                "rag_enabled": False,
                "warnings": ["扫描件页码不连续：第 1 页之后为第 3 页，请人工核对。"],
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["warnings"] == ["扫描件页码不连续：第 1 页之后为第 3 页，请人工核对。"]

        detail = client.get(f"/api/contracts/reviews/{data['id']}")
        assert detail.status_code == 200
        assert detail.json()["warnings"] == data["warnings"]


def test_review_without_warnings_backward_compatible(isolated_env):
    with TestClient(app) as client:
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
        assert resp.json()["warnings"] == []


def test_old_result_json_deserializes_without_warnings(isolated_env):
    from app.schemas import ContractReviewResponse

    old = {
        "id": "x", "title": "t", "source_type": "sample", "contract_type": "sales",
        "stance": "neutral", "status": "succeeded", "created_at": "2026-01-01T00:00:00",
        "updated_at": "2026-01-01T00:00:00",
    }
    assert ContractReviewResponse.model_validate(old).warnings == []


def test_consultation_flow(isolated_env):
    with TestClient(app) as client:
        session = client.post("/api/consultations", json={"title": "测试会话"}).json()
        msg = client.post(
            f"/api/consultations/{session['id']}/messages",
            json={"question": "买卖合同逾期付款应如何处理？"},
        )
        assert msg.status_code == 200, msg.text
        payload = msg.json()
        assert payload["role"] == "assistant"
        assert payload["structure"]["conclusion"] is not None

        detail = client.get(f"/api/consultations/{session['id']}").json()
        assert len(detail["messages"]) == 2
        assert detail["messages"][1]["model"] == "模拟模型"


def test_consultation_regenerate_and_undo(isolated_env):
    with TestClient(app) as client:
        session = client.post("/api/consultations", json={"title": "测试会话"}).json()
        sid = session["id"]
        question = "租赁合同押金条款要注意什么？"
        client.post(f"/api/consultations/{sid}/messages", json={"question": question})

        # 重新生成：不新增提问，只替换回答
        regen = client.post(
            f"/api/consultations/{sid}/messages",
            json={"question": question, "regenerate": True},
        )
        assert regen.status_code == 200, regen.text
        detail = client.get(f"/api/consultations/{sid}").json()
        assert len(detail["messages"]) == 2
        assert detail["messages"][0]["content"] == question

        # 撤销最后一轮：提问与回答一并移除
        undo = client.delete(f"/api/consultations/{sid}/messages/last")
        assert undo.status_code == 200, undo.text
        detail = client.get(f"/api/consultations/{sid}").json()
        assert detail["messages"] == []


def test_knowledge_rebuild_background_status(isolated_env):
    with TestClient(app) as client:
        started = client.post("/api/knowledge/rebuild")
        assert started.status_code == 200, started.text
        assert started.json()["status"] in {"running", "succeeded", "failed"}

        status = client.get("/api/knowledge/rebuild/status")
        assert status.status_code == 200
        body = status.json()
        assert body["status"] in {"running", "succeeded", "failed"}
        assert 0.0 <= body["progress"] <= 1.0


def test_knowledge_status_endpoint(isolated_env):
    with TestClient(app) as client:
        ks = client.get("/api/knowledge/status")
        assert ks.status_code == 200
        body = ks.json()
        assert "available" in body and "status" in body


def test_model_settings_masked(isolated_env):
    with TestClient(app) as client:
        settings = client.get("/api/settings/model").json()
        assert "api_key_masked" in settings
        assert "llm_model" in settings


def test_parse_file_rejects_unsupported(isolated_env):
    with TestClient(app) as client:
        resp = client.post(
            "/api/contracts/parse-file",
            files={"file": ("bad.exe", b"abc", "application/octet-stream")},
        )
        assert resp.status_code == 400