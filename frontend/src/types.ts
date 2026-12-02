export type RiskLevel = 'high' | 'medium' | 'low' | 'info'
export type TaskStatus = 'pending' | 'running' | 'succeeded' | 'failed'
export type ContractType =
  | 'sales' | 'lease' | 'service' | 'labor'
  | 'construction' | 'technology' | 'ip' | 'transport'
  | 'investment' | 'guarantee' | 'other'
export type Stance = 'neutral' | 'party_a' | 'party_b'
export type SourceType = 'upload' | 'paste' | 'sample'
export type BasisStatus = 'verified' | 'pending'
export type MessageRole = 'user' | 'assistant' | 'system'

export interface Citation {
  law_name: string
  division?: string
  article_no: string
  snippet: string
  source_url: string
  level?: string
  version?: string
  valid_to?: string
  in_force?: boolean
  score: number | null
  status: BasisStatus
}

export interface WebSource {
  title: string
  url: string
  snippet: string
  site_name: string
  date: string
}

export interface TraceEvent {
  type: 'thinking' | 'tool_call' | 'tool_result'
  title: string
  text: string
  tool_name: string
  arguments: Record<string, unknown>
  citations: Citation[]
  sources: WebSource[]
  ok: boolean
  elapsed_ms: number
}

export interface ClauseSegment {
  index: number
  text: string
  heading: string
}

export interface RiskItem {
  id: string
  risk_level: RiskLevel
  risk_type: string
  clause_index: number | null
  clause_location: string
  original_text: string
  description: string
  suggestion: string
  suggested_clause: string
  legal_basis: Citation[]
  basis_status: BasisStatus
}

export interface MissingClause {
  clause_type: string
  importance: RiskLevel
  note: string
}

export interface ContractParseResult {
  raw_text: string
  clauses: ClauseSegment[]
  char_count: number
  warnings: string[]
}

export interface ContractReviewResponse {
  id: string
  title: string
  filename: string | null
  source_type: SourceType
  contract_type: ContractType
  custom_contract_type?: string | null
  stance: Stance
  status: TaskStatus
  overall_summary: string
  overall_risk_level: RiskLevel
  risks: RiskItem[]
  missing_clauses: MissingClause[]
  clauses: ClauseSegment[]
  warnings: string[]
  rag_enabled: boolean
  rag_supported: boolean
  model_name: string
  error_message: string | null
  created_at: string
  updated_at: string
}

export interface ContractReviewListItem {
  id: string
  title: string
  contract_type: ContractType
  custom_contract_type?: string | null
  stance: Stance
  status: TaskStatus
  overall_risk_level: RiskLevel
  risk_count: number
  high_risk_count: number
  created_at: string
}

export interface SampleContract {
  id: string
  title: string
  contract_type: ContractType
  custom_contract_type?: string | null
  description: string
  text?: string
}

export interface ConsultationAnswer {
  conclusion: string
  analysis: string
  legal_basis: Citation[]
  recommendations: string[]
  missing_info: string[]
  risk_warning: string
}

export interface ConsultationMessage {
  id: string
  role: MessageRole
  content: string
  structure: ConsultationAnswer | null
  citations: Citation[]
  rag_used: boolean
  created_at: string
  trace: TraceEvent[]
  model: string
}

export interface ConsultationSessionSummary {
  id: string
  title: string
  rag_enabled: boolean
  web_search_enabled: boolean
  message_count: number
  created_at: string
  updated_at: string
}

export interface ConsultationSessionDetail {
  id: string
  title: string
  rag_enabled: boolean
  web_search_enabled: boolean
  messages: ConsultationMessage[]
  created_at: string
  updated_at: string
}

export interface RetrievedArticle {
  law_id?: string
  law_name: string
  division?: string
  level?: string
  category?: string
  version?: string
  valid_from?: string
  valid_to?: string
  in_force?: boolean
  chapter: string
  article_no: string
  article_num?: number
  text: string
  source_url: string
  score: number
  match_type?: 'vector' | 'keyword' | 'article_no'
  parent_id?: string
}

export interface KnowledgeBaseStatus {
  available: boolean
  collection_count: number
  status: 'ready' | 'empty' | 'unavailable' | 'error'
  embedding_provider: string
  embedding_model: string
  embedding_available: boolean
  embedding_message: string
  embedding_mismatch?: boolean
  law_count: number
  article_count: number
  chunk_count: number
  level_counts: Record<string, number>
  in_force_count: number
  expired_count: number
  laws: string[]
  manifest: Record<string, unknown>
  message: string
}

export interface KnowledgeRebuildStatus {
  status: 'idle' | 'running' | 'succeeded' | 'failed'
  progress: number
  message: string
  started_at: string | null
  finished_at: string | null
}

export interface EmbeddingDownloadStatus {
  status: 'idle' | 'running' | 'succeeded' | 'failed'
  progress: number
  message: string
  model: string
  started_at: string | null
  finished_at: string | null
}

export interface ModelProviderPreset {
  key: string
  label: string
  base_url: string
  require_key: boolean
  is_mock: boolean
  default_model: string
}

export interface WebSearchProviderPreset {
  key: string
  label: string
  base_url: string
  require_key: boolean
  default_count: number
}

export interface WebSearchProfile {
  id: string
  name: string
  provider_preset: string
  web_search_base_url: string
  web_search_count: number
  web_search_timeout: number
  api_key_configured: boolean
  api_key_masked: string
  is_active: boolean
}

export interface WebSearchProfilePayload {
  name: string
  provider_preset: string
  web_search_base_url: string
  web_search_api_key?: string | null
  web_search_count: number
  web_search_timeout: number
  activate?: boolean
}

export interface ModelProfile {
  id: string
  name: string
  provider_preset: string
  llm_provider: string
  llm_base_url: string
  llm_model: string
  llm_temperature: number
  llm_timeout: number
  api_key_configured: boolean
  api_key_masked: string
  is_active: boolean
}

export interface ModelSettingsView {
  llm_provider: string
  llm_base_url: string
  llm_model: string
  llm_temperature: number
  llm_timeout: number
  api_key_configured: boolean
  api_key_masked: string
  embedding_provider: string
  embedding_model: string
  retrieval_top_k: number
  retrieval_score_threshold: number
  profiles: ModelProfile[]
  active_profile_id: string
  editable_fields: string[]
  provider_presets: ModelProviderPreset[]
  web_search_profiles: WebSearchProfile[]
  active_web_search_profile_id: string
  web_search_presets: WebSearchProviderPreset[]
}

export interface ModelProfilePayload {
  name: string
  provider_preset: string
  llm_provider: string
  llm_base_url: string
  llm_model: string
  llm_api_key?: string | null
  llm_temperature: number
  llm_timeout: number
  activate?: boolean
}

export interface DashboardData {
  review_count: number
  model_profile_count: number
  session_count: number
  knowledge: {
    available: boolean
    status: string
    law_count: number
    article_count: number
    message: string
  }
  model: {
    provider: string
    model: string
  }
}

export type ConsultationStreamEvent =
  | { type: 'start'; session_id: string; rag_enabled: boolean; web_search_enabled: boolean }
  | { type: 'thinking'; text: string }
  | { type: 'tool_call'; tool_name: string; arguments: Record<string, unknown>; call_id: string }
  | {
      type: 'tool_result'
      tool_name: string
      summary: string
      citations: Citation[]
      sources: WebSource[]
      ok: boolean
      elapsed_ms: number
    }
  | { type: 'delta'; text: string }
  | { type: 'done'; message: ConsultationMessage }
  | { type: 'error'; message: string; kind: string }

export type ReviewStreamEvent =
  | { type: 'start'; review_id: string; title: string; created_at: string }
  | { type: 'clauses'; clauses: ClauseSegment[]; char_count: number }
  | {
      type: 'phase'
      phase: 'parse' | 'retrieve' | 'generate' | 'finalize'
      status: 'start' | 'done'
      title: string
      detail: string
    }
  | {
      type: 'retrieval'
      rag_enabled: boolean
      rag_supported: boolean
      message: string
      articles: RetrievedArticle[]
    }
  | { type: 'delta'; text: string }
  | { type: 'result'; review: ContractReviewResponse }
  | { type: 'error'; message: string; kind: string }

export const RISK_LEVEL_LABEL: Record<RiskLevel, string> = {
  high: '高',
  medium: '中',
  low: '低',
  info: '提示',
}

export const CONTRACT_TYPE_LABEL: Record<ContractType, string> = {
  sales: '买卖合同',
  lease: '租赁合同',
  service: '服务合同',
  labor: '劳动合同',
  construction: '建设工程合同',
  technology: '技术合同',
  ip: '知识产权合同',
  transport: '运输合同',
  investment: '投资借贷合同',
  guarantee: '担保合同',
  other: '其他合同',
}

export function contractTypeLabel(
  value: ContractType | string | undefined,
  custom?: string | null,
): string {
  if (custom) return custom
  if (!value) return '未分类'
  return CONTRACT_TYPE_LABEL[value as ContractType] || value
}

export const STANCE_LABEL: Record<Stance, string> = {
  neutral: '中立审查',
  party_a: '甲方立场',
  party_b: '乙方立场',
}

export const STATUS_LABEL: Record<TaskStatus, string> = {
  pending: '待处理',
  running: '进行中',
  succeeded: '已完成',
  failed: '失败',
}

// ---------------------------------------------------------------------------
// 合同审查工作台（后端统一契约）
// ---------------------------------------------------------------------------
export type ChangeOp =
  | 'replace'
  | 'delete'
  | 'insert_before'
  | 'insert_after'
  | 'rewrite_block'
  | 'insert_clause'
  | 'custom'

export type ChangeStatus = 'pending' | 'accepted' | 'rejected' | 'ignored'
export type AnchorStatus = 'ok' | 'fuzzy' | 'failed'

export interface WorkbenchBlock {
  block_id: string
  clause_index: number
  heading: string
  text: string
}

export interface WorkbenchComment {
  id: string
  author: string
  text: string
  created_at: string
}

export interface WorkbenchChange {
  change_id: string
  anchor_id: string
  block_id: string
  clause_index: number | null
  clause: string
  op: ChangeOp
  original_text: string
  revised_text: string
  reason: string
  risk_type: string
  risk_level: RiskLevel
  suggestion: string
  suggestion_example: string
  legal_basis: Citation[]
  status: ChangeStatus
  comments: WorkbenchComment[]
  anchor_status: AnchorStatus
  anchor_note: string
  start: number
  end: number
  occurrence: number
  patchable: boolean
  confidence?: number | null
}

export interface WorkbenchStats {
  total: number
  pending: number
  accepted: number
  rejected: number
  ignored: number
  anchor_failed: number
  high: number
  medium: number
  low: number
  info: number
}

export interface WorkbenchPayload {
  review_id: string
  schema_version: number
  document: { blocks: WorkbenchBlock[] }
  changes: WorkbenchChange[]
  stats: WorkbenchStats
  generated_at: string
}

export type ExportKind = 'report' | 'clean' | 'tracked' | 'markdown'

export const CHANGE_STATUS_LABEL: Record<ChangeStatus, string> = {
  pending: '待处理',
  accepted: '已采纳',
  rejected: '已拒绝',
  ignored: '已忽略',
}

export const OP_LABEL: Record<ChangeOp, string> = {
  replace: '替换',
  delete: '删除',
  insert_before: '前插',
  insert_after: '后插',
  rewrite_block: '整块改写',
  insert_clause: '新增条款',
  custom: '仅批注',
}