export type RiskLevel = 'high' | 'medium' | 'low' | 'info'
export type TaskStatus = 'pending' | 'running' | 'succeeded' | 'failed'
export type ContractType = 'sales' | 'lease' | 'service' | 'labor'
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

export interface TraceEvent {
  type: 'thinking' | 'tool_call' | 'tool_result'
  title: string
  text: string
  tool_name: string
  arguments: Record<string, unknown>
  citations: Citation[]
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
  stance: Stance
  status: TaskStatus
  overall_summary: string
  overall_risk_level: RiskLevel
  risks: RiskItem[]
  missing_clauses: MissingClause[]
  clauses: ClauseSegment[]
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
}

export interface ConsultationSessionSummary {
  id: string
  title: string
  rag_enabled: boolean
  message_count: number
  created_at: string
  updated_at: string
}

export interface ConsultationSessionDetail {
  id: string
  title: string
  rag_enabled: boolean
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
  editable_fields: string[]
}

export interface DashboardData {
  review_count: number
  high_risk_count: number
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
  | { type: 'start'; session_id: string; rag_enabled: boolean }
  | { type: 'thinking'; text: string }
  | { type: 'tool_call'; tool_name: string; arguments: Record<string, unknown>; call_id: string }
  | {
      type: 'tool_result'
      tool_name: string
      summary: string
      citations: Citation[]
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