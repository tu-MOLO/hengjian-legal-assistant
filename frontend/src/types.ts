export type RiskLevel = 'high' | 'medium' | 'low' | 'info'
export type TaskStatus = 'pending' | 'running' | 'succeeded' | 'failed'
export type ContractType = 'sales' | 'lease' | 'service' | 'labor'
export type Stance = 'neutral' | 'party_a' | 'party_b'
export type SourceType = 'upload' | 'paste' | 'sample'
export type BasisStatus = 'verified' | 'pending'
export type MessageRole = 'user' | 'assistant' | 'system'

export interface Citation {
  law_name: string
  article_no: string
  snippet: string
  source_url: string
  score: number | null
  status: BasisStatus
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
  law_name: string
  chapter: string
  article_no: string
  text: string
  source_url: string
  score: number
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