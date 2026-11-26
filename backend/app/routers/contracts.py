"""合同审查相关接口。"""
from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from .. import repository
from ..config import get_settings
from ..enums import ContractType, RiskLevel, SourceType, Stance, TaskStatus
from ..schemas import (
    ContractParseResult,
    ContractReviewListItem,
    ContractReviewResponse,
    ReviewRequest,
)
from ..services.contract_review import ReviewError, run_contract_review
from ..services.exporter import export_review_docx
from ..services.parser import ContractParseError, parse_text, read_file
from ..services.sample_contracts import SAMPLES, get_sample

router = APIRouter(prefix="/api/contracts", tags=["合同审查"])


@router.get("/samples")
def list_samples() -> list[dict]:
    return [
        {
            "id": s["id"],
            "title": s["title"],
            "contract_type": s["contract_type"],
            "description": s["description"],
        }
        for s in SAMPLES
    ]


@router.get("/samples/{sample_id}")
def get_sample_detail(sample_id: str) -> dict:
    s = get_sample(sample_id)
    if not s:
        raise HTTPException(status_code=404, detail="示例合同不存在")
    return s


@router.post("/parse-file", response_model=ContractParseResult)
async def parse_file(file: UploadFile = File(...)) -> ContractParseResult:
    settings = get_settings()
    filename = file.filename or ""
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if ext not in settings.allowed_ext_list:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型 {ext or '(无扩展名)'}，仅支持 {', '.join(settings.allowed_ext_list)}",
        )
    data = await file.read()
    try:
        text = read_file(filename, data, settings.max_upload_bytes)
        return parse_text(text, settings.max_text_length)
    except ContractParseError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc


def _build_response(
    *,
    review_id: str,
    title: str,
    filename: str | None,
    source_type: SourceType,
    contract_type: ContractType,
    stance: Stance,
    parse_result: ContractParseResult,
    result: dict,
    rag_enabled: bool,
) -> ContractReviewResponse:
    ts = repository.now_iso()
    return ContractReviewResponse(
        id=review_id,
        title=title,
        filename=filename,
        source_type=source_type,
        contract_type=contract_type,
        stance=stance,
        status=TaskStatus.SUCCEEDED,
        overall_summary=result["overall_summary"],
        overall_risk_level=result["overall_risk_level"],
        risks=result["risks"],
        missing_clauses=result["missing_clauses"],
        clauses=parse_result.clauses,
        rag_enabled=rag_enabled,
        rag_supported=result["rag_supported"],
        model_name=result["model_name"],
        created_at=ts,
        updated_at=ts,
    )


@router.post("/review", response_model=ContractReviewResponse)
async def review_contract(req: ReviewRequest) -> ContractReviewResponse:
    settings = get_settings()

    if req.sample_id:
        sample = get_sample(req.sample_id)
        if not sample:
            raise HTTPException(status_code=404, detail="示例合同不存在")
        text = sample["text"]
        title = req.title or sample["title"]
        source_type = SourceType.SAMPLE
        filename = None
    elif req.raw_text:
        text = req.raw_text
        title = req.title or "合同审查"
        source_type = req.source_type
        filename = None
    else:
        raise HTTPException(status_code=400, detail="请上传合同文件、粘贴文本或选择示例合同")

    try:
        parse_result = parse_text(text, settings.max_text_length)
    except ContractParseError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc

    review_id = repository_uid()
    repository.insert_review(
        review_id=review_id,
        title=title,
        filename=filename,
        source_type=source_type.value,
        contract_type=req.contract_type.value,
        stance=req.stance.value,
        status=TaskStatus.RUNNING.value,
        raw_text=text,
        result=None,
        rag_enabled=req.rag_enabled,
    )

    try:
        result = await run_contract_review(
            title=title,
            filename=filename,
            source_type=source_type,
            contract_type=req.contract_type,
            stance=req.stance,
            parse_result=parse_result,
            rag_enabled=req.rag_enabled,
            settings=settings,
        )
    except ReviewError as exc:
        repository.update_review(
            review_id, status=TaskStatus.FAILED.value, result=None, error_message=exc.message
        )
        raise HTTPException(status_code=502, detail=f"合同审查失败：{exc.message}") from exc

    response = _build_response(
        review_id=review_id,
        title=title,
        filename=filename,
        source_type=source_type,
        contract_type=req.contract_type,
        stance=req.stance,
        parse_result=parse_result,
        result=result,
        rag_enabled=req.rag_enabled,
    )
    repository.update_review(
        review_id,
        status=TaskStatus.SUCCEEDED.value,
        result=response.model_dump(mode="json"),
    )
    return response


def repository_uid() -> str:
    import uuid

    return uuid.uuid4().hex


def _row_to_response(row: dict) -> ContractReviewResponse:
    if row.get("result_json"):
        return ContractReviewResponse.model_validate(json.loads(row["result_json"]))
    # 失败/进行中：构造最小响应
    return ContractReviewResponse(
        id=row["id"],
        title=row["title"],
        filename=row.get("filename"),
        source_type=SourceType(row["source_type"]),
        contract_type=ContractType(row["contract_type"]),
        stance=Stance(row["stance"]),
        status=TaskStatus(row["status"]),
        overall_risk_level=RiskLevel.INFO,

        clauses=[],
        rag_enabled=bool(row.get("rag_enabled", 1)),
        rag_supported=False,
        error_message=row.get("error_message"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.get("/reviews", response_model=list[ContractReviewListItem])
def list_reviews() -> list[ContractReviewListItem]:
    items: list[ContractReviewListItem] = []
    for row in repository.list_review_rows():
        res = {}
        if row.get("result_json"):
            try:
                res = json.loads(row["result_json"])
            except json.JSONDecodeError:
                res = {}
        risks = res.get("risks", []) if isinstance(res, dict) else []
        high = sum(1 for r in risks if isinstance(r, dict) and r.get("risk_level") == "high")
        items.append(
            ContractReviewListItem(
                id=row["id"],
                title=row["title"],
                contract_type=ContractType(row["contract_type"]),
                stance=Stance(row["stance"]),
                status=TaskStatus(row["status"]),
                overall_risk_level=RiskLevel(res.get("overall_risk_level", "info")),
                risk_count=len(risks),
                high_risk_count=high,
                created_at=row["created_at"],
            )
        )
    return items


@router.get("/reviews/{review_id}", response_model=ContractReviewResponse)
def get_review(review_id: str) -> ContractReviewResponse:
    row = repository.get_review_row(review_id)
    if not row:
        raise HTTPException(status_code=404, detail="审查记录不存在")
    return _row_to_response(row)


@router.delete("/reviews/{review_id}")
def delete_review(review_id: str) -> dict:
    if not repository.delete_review(review_id):
        raise HTTPException(status_code=404, detail="审查记录不存在")
    return {"ok": True, "message": "已删除"}


@router.delete("/reviews")
def clear_reviews() -> dict:
    n = repository.clear_reviews()
    return {"ok": True, "message": f"已清空 {n} 条审查记录"}


@router.get("/reviews/{review_id}/export")
def export_review(review_id: str) -> StreamingResponse:
    row = repository.get_review_row(review_id)
    if not row:
        raise HTTPException(status_code=404, detail="审查记录不存在")
    response = _row_to_response(row)
    if response.status != TaskStatus.SUCCEEDED:
        raise HTTPException(status_code=400, detail="该审查尚未成功完成，无法导出")
    data = export_review_docx(response)
    filename = f"{response.title or '合同审查报告'}.docx"
    quoted = quote(filename)
    return StreamingResponse(
        iter([data]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"},
    )