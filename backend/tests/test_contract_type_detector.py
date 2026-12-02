"""合同类型关键词识别测试。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.enums import ContractType
from app.main import app
from app.services.contract_type_detector import detect_contract_type, suggest_custom_name


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("劳动合同\n甲方与乙方建立劳动关系，约定试用期与工资。", ContractType.LABOR),
        ("建设工程施工合同\n承包人负责施工，工程款按进度支付。", ContractType.CONSTRUCTION),
        ("房屋租赁合同\n出租方将房屋交付承租方，租金按月支付。", ContractType.LEASE),
        ("技术开发合同\n双方合作进行技术开发，成果归属另行约定。", ContractType.TECHNOLOGY),
        ("货物运输合同\n承运人负责将货物送交托运人指定地点，运费到付。", ContractType.TRANSPORT),
        ("投资协议\n投资方认缴出资，按持股比例分红。", ContractType.INVESTMENT),
        ("保证合同\n保证人对主债权承担连带保证责任，保证期间为两年。", ContractType.GUARANTEE),
        ("设备采购合同\n甲方向乙方采购设备，价款于验收后支付。", ContractType.SALES),
    ],
)
def test_detect_by_title(text: str, expected: ContractType):
    assert detect_contract_type(text) == expected


def test_detect_falls_back_to_other_for_ambiguous_or_empty():
    assert detect_contract_type("") is None
    # 未命中预设（含模糊文本）一律归为自定义，不再误标为某个预设。
    assert detect_contract_type("协议\n双方就合作事宜达成一致，具体内容见附件。") is ContractType.OTHER
    assert detect_contract_type("保密协议\n双方约定保密义务") is ContractType.OTHER
    # 标题是强信号，应压过正文里的零散词汇。
    assert detect_contract_type("服务合同\n货物价款验收") == ContractType.SERVICE


def test_suggest_custom_name():
    assert suggest_custom_name("保密协议\n双方约定保密义务") == "保密协议"
    assert suggest_custom_name("《数据处理协议》\n正文") == "数据处理协议"
    assert suggest_custom_name("协议\n正文") is None
    assert suggest_custom_name("") is None


def test_detect_api(isolated_env):
    with TestClient(app) as client:
        resp = client.post(
            "/api/contracts/detect-type",
            json={"text": "保密协议\n双方约定保密义务"},
        )
        assert resp.status_code == 200
        # 预设外的类型归为自定义，并回传标题建议名供前端预填。
        assert resp.json()["contract_type"] == "other"
        assert resp.json()["suggested_name"] == "保密协议"

        resp = client.post(
            "/api/contracts/detect-type",
            json={"text": "劳动合同\n约定试用期三个月，工资按月发放。"},
        )
        assert resp.json()["contract_type"] == "labor"
        assert resp.json()["label"] == "劳动合同"
