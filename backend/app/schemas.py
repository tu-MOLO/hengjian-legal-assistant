"""Pydantic 数据结构：API 请求/响应模型与模型输出校验结构。

关键字段（风险等级、风险类型、任务状态）使用受控枚举，非法值在后端校验阶段被拒绝。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import (
    AnchorStatus,
    BasisStatus,
    ChangeStatus,
    ContractType,
    MessageRole,
    RiskLevel,
    SourceType,
    Stance,
    TaskStatus,
)


# ---------------------------------------------------------------------------
# 法律依据 / 引用
# ---------------------------------------------------------------------------
class Citation(BaseModel):
    """一条法律依据。verified=True 表示来自实际检索命中；否则为待人工核验。"""

    law_name: str = Field(default="", description="法律名称")
    division: str = Field(default="", description="编/分编，如 合同编")
    article_no: str = Field(default="", description="条文编号，如 第五百条")
    snippet: str = Field(default="", description="条文原文片段")
    source_url: str = Field(default="", description="来源地址")
    level: str = Field(default="", description="效力层级，如 法律、司法解释")
    version: str = Field(default="", description="版本发布日期")
    valid_to: str = Field(default="", description="失效日期")
    in_force: bool = Field(default=True, description="是否现行有效")
    score: float | None = Field(default=None, description="检索相似度得分")
    status: BasisStatus = Field(default=BasisStatus.PENDING)

    @classmethod
    def pending(cls, note: str = "") -> "Citation":
        return cls(
            law_name="待人工核验",
            article_no="",
            snippet=note or "未检索到可靠法律依据，须结合现行有效法律人工核验。",
            status=BasisStatus.PENDING,
        )


# ---------------------------------------------------------------------------
# 合同审查
# ---------------------------------------------------------------------------
class ClauseSegment(BaseModel):
    """合同正文切分后的一个条款/段落，带位置序号与原文。"""

    index: int = Field(description="位置序号，从 1 开始")
    text: str = Field(description="原文片段")
    heading: str = Field(default="", description="识别到的条款标题（如 第一条）")


class MissingClause(BaseModel):
    """缺失的重要条款提示。"""

    clause_type: str = Field(description="条款类型，如 价款与支付")
    importance: RiskLevel = Field(default=RiskLevel.MEDIUM)
    note: str = Field(default="")


class RiskItem(BaseModel):
    """单项审查风险。

    同时承载两代输出：旧版（original_text / description / suggestion）与新版编辑指令
    （op / anchor_quote / revised_text）。新增字段全部有默认值，旧结果仍可反序列化。
    """

    id: str
    risk_level: RiskLevel
    risk_type: str = Field(description="风险类型，如 付款条款不明确")
    clause_index: int | None = Field(default=None, description="对应条款位置序号，缺失则为 None")
    clause_location: str = Field(default="", description="条款位置描述，如 第三条 付款方式")
    original_text: str = Field(default="", description="真实原文片段，必须来自用户提交材料")
    description: str = Field(description="风险说明")
    suggestion: str = Field(description="修改建议")
    suggested_clause: str = Field(default="", description="建议条款示例")
    legal_basis: list[Citation] = Field(default_factory=list)
    basis_status: BasisStatus = Field(default=BasisStatus.PENDING)
    # 编辑指令（新版输出）
    op: str = Field(default="custom", description="replace|delete|insert_before|insert_after|rewrite_block|insert_clause|custom")
    anchor_quote: str = Field(default="", description="模型给出的逐字原文锚点")
    revised_text: str = Field(default="", description="替换/新增文本，删除时为空")
    needs_review: bool = Field(default=False, description="模型自述无法精确定位")
    confidence: float | None = Field(default=None, description="模型自评置信度")


class DetectTypeRequest(BaseModel):
    text: str = Field(default="", description="合同正文，用于关键词识别")


class DetectTypeResponse(BaseModel):
    contract_type: ContractType | None = None
    label: str | None = None
    confidence: str = "medium"
    suggested_name: str | None = None


class ContractParseResult(BaseModel):
    """合同解析结果。"""

    raw_text: str
    clauses: list[ClauseSegment]
    char_count: int
    warnings: list[str] = Field(default_factory=list)


class ContractReviewResponse(BaseModel):
    """合同审查完整结果。"""

    id: str
    title: str
    filename: str | None = None
    source_type: SourceType
    contract_type: ContractType
    custom_contract_type: str | None = None
    stance: Stance
    status: TaskStatus
    overall_summary: str = ""
    overall_risk_level: RiskLevel = RiskLevel.INFO
    risks: list[RiskItem] = Field(default_factory=list)
    missing_clauses: list[MissingClause] = Field(default_factory=list)
    clauses: list[ClauseSegment] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list, description="解析与审查阶段的文档层面提示")
    rag_enabled: bool = True
    rag_supported: bool = False
    model_name: str = ""
    error_message: str | None = None
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# 合同审查工作台（前后端统一契约）
# ---------------------------------------------------------------------------
class WorkbenchBlock(BaseModel):
    """合同正文的一个可定位块，blockId 稳定对应一个条款/段落。"""

    block_id: str = Field(description="块标识，如 b3")
    clause_index: int = Field(description="所属条款序号")
    heading: str = ""
    text: str


class WorkbenchDocument(BaseModel):
    blocks: list[WorkbenchBlock] = Field(default_factory=list)


class WorkbenchComment(BaseModel):
    id: str
    author: str = "user"
    text: str
    created_at: str = ""


class WorkbenchChange(BaseModel):
    """一条可定位的变更。状态与补丁都在此后端统一生成，前端不解析 Agent 原始输出。"""

    change_id: str
    anchor_id: str
    block_id: str = ""
    clause_index: int | None = None
    clause: str = ""
    op: str = "custom"
    original_text: str = ""
    revised_text: str = ""
    reason: str = ""
    risk_type: str = ""
    risk_level: RiskLevel = RiskLevel.INFO
    suggestion: str = ""
    suggestion_example: str = ""
    legal_basis: list[Citation] = Field(default_factory=list)
    status: ChangeStatus = ChangeStatus.PENDING
    comments: list[WorkbenchComment] = Field(default_factory=list)
    anchor_status: AnchorStatus = AnchorStatus.OK
    anchor_note: str = ""
    start: int = Field(default=-1, description="在块文本中的起始偏移，-1 表示未定位")
    end: int = Field(default=-1, description="在块文本中的结束偏移")
    occurrence: int = 1
    patchable: bool = Field(default=False, description="是否有可程序化应用的补丁")
    confidence: float | None = Field(default=None, description="模型自评置信度")


class WorkbenchStats(BaseModel):
    total: int = 0
    pending: int = 0
    accepted: int = 0
    rejected: int = 0
    ignored: int = 0
    anchor_failed: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    info: int = 0


class WorkbenchPayload(BaseModel):
    """工作台一次加载所需的全部数据：文档、变更与统计。"""

    review_id: str
    schema_version: int = 1
    document: WorkbenchDocument
    changes: list[WorkbenchChange] = Field(default_factory=list)
    stats: WorkbenchStats = Field(default_factory=WorkbenchStats)
    generated_at: str = ""


class ChangeUpdateRequest(BaseModel):
    """单条变更的状态更新。只改状态或建议文本，不触发模型调用。"""

    status: ChangeStatus | None = None
    revised_text: str | None = None
    comment: str | None = None


class BatchChangeRequest(BaseModel):
    change_ids: list[str] = Field(min_length=1)
    status: ChangeStatus


class ContractReviewListItem(BaseModel):
    """历史列表中一条合同审查记录摘要。"""

    id: str
    title: str
    contract_type: ContractType
    custom_contract_type: str | None = None
    stance: Stance
    status: TaskStatus
    overall_risk_level: RiskLevel
    risk_count: int = 0
    high_risk_count: int = 0
    created_at: str


class ReviewRequest(BaseModel):
    """发起合同审查请求（用于已解析文本或示例）。"""

    contract_type: ContractType
    custom_contract_type: str | None = None
    stance: Stance = Stance.NEUTRAL
    title: str | None = None
    raw_text: str | None = None
    source_type: SourceType = SourceType.PASTE
    rag_enabled: bool = True
    sample_id: str | None = None
    warnings: list[str] = Field(default_factory=list, description="上传解析阶段的告警，由前端回传")

    @field_validator("raw_text")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is None:
            return v
        return v.strip()


# ---------------------------------------------------------------------------
# 法律咨询
# ---------------------------------------------------------------------------
class ConsultationAnswer(BaseModel):
    """结构化咨询回答：结论—分析—法律依据—处理建议—需要补充的信息—风险提示。"""

    conclusion: str = ""
    analysis: str = ""
    legal_basis: list[Citation] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    risk_warning: str = ""


class WebSource(BaseModel):
    """一条联网搜索结果，仅作事实核验参考，不作为法律依据引用。"""

    title: str = ""
    url: str = ""
    snippet: str = ""
    site_name: str = ""
    date: str = ""


class TraceEvent(BaseModel):
    """Agent 过程事件：思考、工具调用与工具结果，随 assistant 消息持久化。"""

    type: Literal["thinking", "tool_call", "tool_result"]
    title: str = ""
    text: str = ""
    tool_name: str = ""
    arguments: dict[str, Any] = Field(default_factory=dict)
    citations: list[Citation] = Field(default_factory=list)
    sources: list[WebSource] = Field(default_factory=list)
    ok: bool = True
    elapsed_ms: int = 0


class ConsultationMessage(BaseModel):
    id: str
    role: MessageRole
    content: str
    structure: ConsultationAnswer | None = None
    citations: list[Citation] = Field(default_factory=list)
    rag_used: bool = False
    created_at: str
    trace: list[TraceEvent] = Field(default_factory=list)
    model: str = ""


class ConsultationSessionSummary(BaseModel):
    id: str
    title: str
    rag_enabled: bool
    web_search_enabled: bool = False
    message_count: int = 0
    created_at: str
    updated_at: str


class ConsultationSessionDetail(BaseModel):
    id: str
    title: str
    rag_enabled: bool
    web_search_enabled: bool = False
    messages: list[ConsultationMessage] = Field(default_factory=list)
    created_at: str
    updated_at: str


class CreateSessionRequest(BaseModel):
    title: str | None = None
    rag_enabled: bool = True
    # None 表示让服务端按当前联网搜索配置决定默认值；显式 true/false 优先。
    web_search_enabled: bool | None = None


class UpdateSessionRequest(BaseModel):
    title: str | None = None
    rag_enabled: bool | None = None
    web_search_enabled: bool | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    rag_enabled: bool | None = None
    web_search_enabled: bool | None = None
    regenerate: bool = False

    @field_validator("question")
    @classmethod
    def _non_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("问题不能为空")
        return v.strip()


# ---------------------------------------------------------------------------
# 知识库 / 检索
# ---------------------------------------------------------------------------
class LawChunk(BaseModel):
    """库内一条法律条文分块元数据。"""

    law_id: str = Field(default="", description="法律唯一标识，同一部法的各编共享")
    law_name: str
    division: str = Field(default="", description="编/分编，如 合同编")
    level: str = Field(default="", description="效力层级，如 法律、行政法规、司法解释")
    category: str = Field(default="", description="顶层分类，如 民法商法")
    version: str = Field(default="", description="版本发布日期 YYYY-MM-DD")
    publish: str = Field(default="", description="公布日期")
    valid_from: str = Field(default="", description="施行日期")
    valid_to: str = Field(default="", description="失效日期，2099-12-31 表示现行有效")
    in_force: bool = Field(default=True, description="是否现行有效")
    region: str = Field(default="", description="地方性法规所属地区")
    chapter: str = ""
    article_no: str = ""
    article_num: int = Field(default=0, description="条号数字化，用于精确检索")
    text: str
    source_url: str = ""
    source_id: str = ""
    parent_id: str = Field(default="", description="超长条文子块指向的父条 source_id")
    chunk_type: str = Field(default="article", description="article | paragraph")


class RetrievedArticle(BaseModel):
    law_id: str = ""
    law_name: str
    division: str = ""
    level: str = ""
    category: str = ""
    version: str = ""
    publish: str = ""
    valid_from: str = ""
    valid_to: str = ""
    in_force: bool = True
    region: str = ""
    chapter: str = ""
    article_no: str = ""
    article_num: int = 0
    text: str
    source_url: str = ""
    score: float
    match_type: str = Field(default="vector", description="vector | keyword | article_no")
    parent_id: str = ""


class KnowledgeBaseStatus(BaseModel):
    available: bool
    collection_count: int = 0
    status: Literal["ready", "empty", "unavailable", "error"] = "empty"
    embedding_provider: str = ""
    embedding_model: str = ""
    embedding_available: bool = True
    embedding_message: str = ""
    embedding_mismatch: bool = False
    law_count: int = 0
    article_count: int = 0
    chunk_count: int = 0
    level_counts: dict[str, int] = Field(default_factory=dict)
    in_force_count: int = 0
    expired_count: int = 0
    laws: list[str] = Field(default_factory=list)
    manifest: dict = Field(default_factory=dict)
    message: str = ""


class KnowledgeRebuildStatus(BaseModel):
    status: Literal["idle", "running", "succeeded", "failed"] = "idle"
    progress: float = 0.0
    message: str = ""
    started_at: str | None = None
    finished_at: str | None = None


class EmbeddingDownloadRequest(BaseModel):
    model: str = Field(default="BAAI/bge-small-zh-v1.5", description="HuggingFace 模型仓库名")


class EmbeddingDownloadStatus(BaseModel):
    status: Literal["idle", "running", "succeeded", "failed"] = "idle"
    progress: float = 0.0
    message: str = ""
    model: str = ""
    started_at: str | None = None
    finished_at: str | None = None


class RetrievalRequest(BaseModel):
    query: str
    top_k: int | None = None
    score_threshold: float | None = None
    law_name: str | None = Field(default=None, description="按法律名称限定")
    level: str | None = Field(default=None, description="按效力层级限定")
    region: str | None = Field(default=None, description="按地区限定")
    in_force_only: bool = Field(default=True, description="仅检索现行有效版本")


# ---------------------------------------------------------------------------
# 模型设置
# ---------------------------------------------------------------------------
class ModelProviderPreset(BaseModel):
    """模型提供方预设：预置地址与展示名，模型名由使用者填写。"""

    key: str
    label: str
    base_url: str
    require_key: bool
    is_mock: bool
    default_model: str = ""


class WebSearchProviderPreset(BaseModel):
    """联网搜索提供方预设：预置接口地址与默认条数。"""

    key: str
    label: str
    base_url: str
    require_key: bool
    default_count: int = 5


class WebSearchProfileView(BaseModel):
    """一份已保存的联网搜索配置；密钥只回传掩码。"""

    id: str
    name: str
    provider_preset: str = "custom"
    web_search_base_url: str
    web_search_count: int
    web_search_timeout: float
    api_key_configured: bool
    api_key_masked: str
    is_active: bool = False


class WebSearchProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    provider_preset: str | None = None
    web_search_base_url: str | None = None
    web_search_api_key: str | None = None
    web_search_count: int | None = Field(default=None, ge=1, le=50)
    web_search_timeout: float | None = Field(default=None, gt=0, le=120)
    activate: bool = False


class WebSearchProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=40)
    provider_preset: str | None = None
    web_search_base_url: str | None = None
    web_search_api_key: str | None = None
    web_search_count: int | None = Field(default=None, ge=1, le=50)
    web_search_timeout: float | None = Field(default=None, gt=0, le=120)


class ModelProfileView(BaseModel):
    """一份已保存的模型配置；密钥只回传掩码。"""

    id: str
    name: str
    provider_preset: str = "custom"
    llm_provider: str
    llm_base_url: str
    llm_model: str
    llm_temperature: float
    llm_timeout: float
    api_key_configured: bool
    api_key_masked: str
    is_active: bool = False


class ModelSettingsView(BaseModel):
    llm_provider: str
    llm_base_url: str
    llm_model: str
    llm_temperature: float
    llm_timeout: float
    api_key_configured: bool
    api_key_masked: str
    embedding_provider: str
    embedding_model: str
    retrieval_top_k: int
    retrieval_score_threshold: float
    profiles: list[ModelProfileView] = Field(default_factory=list)
    active_profile_id: str = ""
    editable_fields: list[str] = Field(default_factory=list)
    provider_presets: list[ModelProviderPreset] = Field(default_factory=list)
    web_search_profiles: list[WebSearchProfileView] = Field(default_factory=list)
    active_web_search_profile_id: str = ""
    web_search_presets: list[WebSearchProviderPreset] = Field(default_factory=list)


class ModelProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    provider_preset: str | None = None
    llm_provider: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_timeout: float | None = Field(default=None, gt=0, le=600)
    activate: bool = False


class ModelProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=40)
    provider_preset: str | None = None
    llm_provider: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_timeout: float | None = Field(default=None, gt=0, le=600)


class ModelTestRequest(BaseModel):
    profile_id: str | None = None


class ModelSettingsUpdate(BaseModel):
    llm_provider: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_timeout: float | None = Field(default=None, gt=0, le=600)
    embedding_provider: str | None = None
    embedding_model: str | None = None
    retrieval_top_k: int | None = Field(default=None, ge=1, le=20)
    retrieval_score_threshold: float | None = Field(default=None, ge=0, le=1)


class WebSearchTestRequest(BaseModel):
    profile_id: str | None = None
    query: str | None = Field(default=None, max_length=128)


class ApiMessage(BaseModel):
    """通用消息响应。"""

    message: str
    ok: bool = True


class OperationResult(BaseModel):
    ok: bool
    message: str
    detail: dict = Field(default_factory=dict)