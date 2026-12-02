"""合同审查相关接口。"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from .. import repository
from ..config import get_settings
from ..enums import ContractType, RiskLevel, SourceType, Stance, TaskStatus
from ..schemas import (
    BatchChangeRequest,
    ChangeUpdateRequest,
    ContractParseResult,
    ContractReviewListItem,
    DetectTypeRequest,
    DetectTypeResponse,
    ContractReviewResponse,
    ReviewRequest,
    WorkbenchComment,
    WorkbenchPayload,
)
from ..services.contract_review import ReviewError, run_contract_review
from ..services.contract_type_detector import detect_contract_type, suggest_custom_name
from ..services.exporter import (
    export_clean_docx,
    export_review_docx,
    export_review_markdown,
    export_tracked_docx,
)
from ..services.parser import ContractParseError, parse_text, read_file
from ..services.review_context import sanitize_warnings
from ..services.sample_contracts import get_sample, list_samples as list_sample_summaries
from ..services.workbench import build_workbench, compute_stats, is_patchable

router = APIRouter(prefix="/api/contracts", tags=["合同审查"])
logger = logging.getLogger(__name__)


@router.get("/samples")
def list_samples() -> list[dict]:
    return list_sample_summaries()


@router.get("/samples/{sample_id}")
def get_sample_detail(sample_id: str) -> dict:
    s = get_sample(sample_id)
    if not s:
        raise HTTPException(status_code=404, detail="示例合同不存在")
    return s


@router.post("/detect-type", response_model=DetectTypeResponse)
def detect_type(req: DetectTypeRequest) -> DetectTypeResponse:
    """按合同标题与正文关键词推荐类型；未命中预设时归为自定义并附标题建议名。"""
    detected = detect_contract_type(req.text)
    suggested = suggest_custom_name(req.text) if detected is ContractType.OTHER else None
    return DetectTypeResponse(
        contract_type=detected,
        label=detected.label if detected else None,
        confidence="medium" if detected and detected.is_preset else "none",
        suggested_name=suggested,
    )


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
    max_bytes = settings.max_upload_bytes
    size_hint = f"文件超过大小限制（{max_bytes // (1024 * 1024)}MB），请压缩后重试。"
    # 先按 Content-Length 拦截，再限制读取量，避免超大文件先占满内存。
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(status_code=413, detail=size_hint)
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=size_hint)
    try:
        # OCR 与 PDF 渲染是 CPU 密集操作，放到线程池执行，避免阻塞事件循环。
        # warnings 为本次请求独占的列表，线程池中不存在共享状态。
        parse_warnings: list[str] = []
        text = await asyncio.to_thread(
            read_file, filename, data, max_bytes, settings.ocr_max_pages, parse_warnings
        )
        return parse_text(text, settings.max_text_length, extra_warnings=parse_warnings)
    except ContractParseError as exc:
        logger.warning("文件解析失败 %s: %s", filename, exc.message)
        raise HTTPException(status_code=400, detail=exc.message) from exc


def _custom_type_of(contract_type: ContractType, raw: str | None) -> str | None:
    """自定义合同类型名仅在 other 类型下生效，避免预设类型被同名文本污染。"""
    if contract_type is not ContractType.OTHER:
        return None
    value = (raw or "").strip()
    return value[:60] if value else None


def _build_response(
    *,
    review_id: str,
    title: str,
    filename: str | None,
    source_type: SourceType,
    contract_type: ContractType,
    custom_contract_type: str | None,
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
        custom_contract_type=custom_contract_type,
        stance=stance,
        status=TaskStatus.SUCCEEDED,
        overall_summary=result["overall_summary"],
        overall_risk_level=result["overall_risk_level"],
        risks=result["risks"],
        missing_clauses=result["missing_clauses"],
        clauses=parse_result.clauses,
        rag_enabled=rag_enabled,
        rag_supported=result["rag_supported"],
        warnings=parse_result.warnings,
        model_name=result["model_name"],
        created_at=ts,
        updated_at=ts,
    )


def _save_workbench(review_id: str, response: ContractReviewResponse) -> dict:
    """审查完成后生成并保存工作台契约。旧结果在首次打开时由同一函数现场适配。"""
    payload = build_workbench(
        review_id=review_id, risks=response.risks, clauses=response.clauses
    )
    payload["generated_at"] = repository.now_iso()
    repository.save_workbench(review_id, payload)
    return payload


def _load_workbench(review_id: str) -> dict:
    """读工作台契约；缺失则用适配层从 result_json 现场生成并回写。"""
    raw = repository.get_workbench_json(review_id)
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and data.get("document"):
                return data
        except json.JSONDecodeError:
            pass
    row = repository.get_review_row(review_id)
    if not row:
        raise HTTPException(status_code=404, detail="审查记录不存在")
    response = _row_to_response(row)
    if response.status != TaskStatus.SUCCEEDED:
        raise HTTPException(status_code=400, detail="该审查尚未成功完成，无法进入工作台")
    return _save_workbench(review_id, response)


def _find_change(payload: dict, change_id: str) -> dict:
    for change in payload.get("changes", []):
        if change.get("change_id") == change_id:
            return change
    raise HTTPException(status_code=404, detail="变更不存在")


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
        parse_result = parse_text(
            text,
            settings.max_text_length,
            extra_warnings=sanitize_warnings(req.warnings),
        )
    except ContractParseError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc

    review_id = repository_uid()
    custom_type = _custom_type_of(req.contract_type, req.custom_contract_type)
    repository.insert_review(
        review_id=review_id,
        title=title,
        filename=filename,
        source_type=source_type.value,
        contract_type=req.contract_type.value,
        custom_contract_type=custom_type,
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
            custom_contract_type=custom_type,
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
        custom_contract_type=custom_type,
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
    _save_workbench(review_id, response)
    return response


def _sse_event(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/review/stream")
async def review_contract_stream(req: ReviewRequest) -> StreamingResponse:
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

    async def event_stream() -> AsyncIterator[str]:
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def emit(event: dict[str, Any]) -> None:
            await queue.put(event)

        async def worker() -> None:
            try:
                try:
                    parse_result = parse_text(
                        text,
                        settings.max_text_length,
                        extra_warnings=sanitize_warnings(req.warnings),
                    )
                except ContractParseError as exc:
                    await queue.put({"type": "error", "message": exc.message, "kind": "invalid_response"})
                    return

                review_id = repository_uid()
                created_at = repository.now_iso()
                custom_type = _custom_type_of(req.contract_type, req.custom_contract_type)
                repository.insert_review(
                    review_id=review_id,
                    title=title,
                    filename=filename,
                    source_type=source_type.value,
                    contract_type=req.contract_type.value,
                    custom_contract_type=custom_type,
                    stance=req.stance.value,
                    status=TaskStatus.RUNNING.value,
                    raw_text=text,
                    result=None,
                    rag_enabled=req.rag_enabled,
                )
                await queue.put(
                    {"type": "start", "review_id": review_id, "title": title, "created_at": created_at}
                )
                await queue.put(
                    {
                        "type": "clauses",
                        "clauses": [c.model_dump(mode="json") for c in parse_result.clauses],
                        "char_count": parse_result.char_count,
                    }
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
                        custom_contract_type=custom_type,
                        settings=settings,
                        emit=emit,
                    )
                except ReviewError as exc:
                    repository.update_review(
                        review_id, status=TaskStatus.FAILED.value, result=None, error_message=exc.message
                    )
                    await queue.put({"type": "error", "message": exc.message, "kind": exc.kind})
                    return
                except Exception as exc:  # noqa: BLE001 - 未预期异常同样转为流错误事件
                    message = f"合同审查失败：{exc}"
                    repository.update_review(
                        review_id, status=TaskStatus.FAILED.value, result=None, error_message=message
                    )
                    await queue.put({"type": "error", "message": message, "kind": "unknown"})
                    return

                response = _build_response(
                    review_id=review_id,
                    title=title,
                    filename=filename,
                    source_type=source_type,
                    contract_type=req.contract_type,
                    custom_contract_type=custom_type,
                    stance=req.stance,
                    parse_result=parse_result,
                    result=result,
                    rag_enabled=req.rag_enabled,
                )
                payload = response.model_dump(mode="json")
                repository.update_review(review_id, status=TaskStatus.SUCCEEDED.value, result=payload)
                _save_workbench(review_id, response)
                await queue.put({"type": "result", "review": payload})
            finally:
                queue.put_nowait(None)

        task = asyncio.create_task(worker())
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield _sse_event(event)
        finally:
            task.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def repository_uid() -> str:
    import uuid

    return uuid.uuid4().hex


def _row_to_response(row: dict) -> ContractReviewResponse:
    if row.get("result_json"):
        payload = json.loads(row["result_json"])
        # 旧记录没有该字段时从数据库列补齐，保证自定义类型回显一致。
        if not payload.get("custom_contract_type"):
            payload["custom_contract_type"] = row.get("custom_contract_type")
        return ContractReviewResponse.model_validate(payload)
    # 失败/进行中：构造最小响应
    return ContractReviewResponse(
        id=row["id"],
        title=row["title"],
        filename=row.get("filename"),
        source_type=SourceType(row["source_type"]),
        contract_type=ContractType(row["contract_type"]),
        custom_contract_type=row.get("custom_contract_type"),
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
                custom_contract_type=row.get("custom_contract_type"),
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


@router.get("/reviews/{review_id}/workbench", response_model=WorkbenchPayload)
def get_workbench(review_id: str) -> WorkbenchPayload:
    """工作台统一契约：文档分块 + 变更列表 + 处理统计。旧记录在此现场适配。"""
    payload = _load_workbench(review_id)
    return WorkbenchPayload.model_validate(payload)


@router.patch("/reviews/{review_id}/changes/{change_id}")
def update_change(review_id: str, change_id: str, body: ChangeUpdateRequest) -> dict:
    """只改状态／建议文本，不调用模型。"""
    payload = _load_workbench(review_id)
    change = _find_change(payload, change_id)

    if body.revised_text is not None:
        change["revised_text"] = body.revised_text.strip()
        # 人工补写建议后视为可替换：锚点仍在即可生成补丁
        if change.get("op") in ("custom", None) and change.get("start", -1) >= 0:
            change["op"] = "replace"
        change["patchable"] = is_patchable(
            change.get("op", "custom"),
            change.get("revised_text", ""),
            change.get("anchor_status", "failed"),
        )

    if body.status is not None:
        change["status"] = body.status.value

    if body.comment:
        payload.setdefault("comments_seq", 0)
        payload["comments_seq"] += 1
        change.setdefault("comments", []).append(
            WorkbenchComment(
                id=f"m{payload['comments_seq']}",
                author="user",
                text=body.comment,
                created_at=repository.now_iso(),
            ).model_dump(mode="json")
        )

    payload["stats"] = compute_stats(payload.get("changes", []))
    repository.save_workbench(review_id, payload)
    return {"change": change, "stats": payload["stats"]}


@router.post("/reviews/{review_id}/changes/batch")
def batch_update_changes(review_id: str, body: BatchChangeRequest) -> dict:
    """批量改状态。前端已在提交前做高风险二次确认。"""
    payload = _load_workbench(review_id)
    wanted = set(body.change_ids)
    updated: list[dict] = []
    for change in payload.get("changes", []):
        if change.get("change_id") in wanted:
            change["status"] = body.status.value
            updated.append(change)
    if not updated:
        raise HTTPException(status_code=404, detail="未匹配到任何变更")
    payload["stats"] = compute_stats(payload.get("changes", []))
    repository.save_workbench(review_id, payload)
    return {"changes": updated, "stats": payload["stats"]}


@router.get("/reviews/{review_id}/export")
def export_review(review_id: str, kind: str = "report") -> StreamingResponse:
    """导出。kind: report（审查报告）/ clean（干净修改稿）/ tracked（修订痕迹版）。"""
    row = repository.get_review_row(review_id)
    if not row:
        raise HTTPException(status_code=404, detail="审查记录不存在")
    response = _row_to_response(row)
    if response.status != TaskStatus.SUCCEEDED:
        raise HTTPException(status_code=400, detail="该审查尚未成功完成，无法导出")

    docx_media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if kind == "report":
        data = export_review_docx(response, _load_workbench(review_id))
        filename = f"{response.title or '合同审查报告'}（审查报告）.docx"
        media_type = docx_media
    elif kind == "clean":
        data = export_clean_docx(response, _load_workbench(review_id))
        filename = f"{response.title or '合同'}（修改稿）.docx"
        media_type = docx_media
    elif kind == "tracked":
        data = export_tracked_docx(response, _load_workbench(review_id))
        filename = f"{response.title or '合同'}（修订稿）.docx"
        media_type = docx_media
    elif kind == "markdown":
        data = export_review_markdown(response, _load_workbench(review_id)).encode("utf-8")
        filename = f"{response.title or '合同'}（审查报告）.md"
        media_type = "text/markdown; charset=utf-8"
    else:
        raise HTTPException(status_code=400, detail="不支持的导出类型")

    quoted = quote(filename)
    return StreamingResponse(
        iter([data]),
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"},
    )