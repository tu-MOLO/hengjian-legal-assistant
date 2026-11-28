import http from './client'
import type {
  ConsultationMessage,
  ConsultationSessionDetail,
  ConsultationSessionSummary,
  ContractParseResult,
  ContractReviewListItem,
  ContractReviewResponse,
  DashboardData,
  KnowledgeBaseStatus,
  ModelSettingsView,
  RetrievedArticle,
  SampleContract,
} from '../types'

export interface ReviewPayload {
  contract_type: string
  stance: string
  title?: string
  raw_text?: string
  source_type?: string
  rag_enabled: boolean
  sample_id?: string
}

export const contractsApi = {
  samples: () => http.get<SampleContract[]>('/contracts/samples').then((r) => r.data),
  sampleDetail: (id: string) =>
    http.get<SampleContract>(`/contracts/samples/${id}`).then((r) => r.data),
  parseFile: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return http
      .post<ContractParseResult>('/contracts/parse-file', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      .then((r) => r.data)
  },
  review: (payload: ReviewPayload) =>
    http.post<ContractReviewResponse>('/contracts/review', payload).then((r) => r.data),
  list: () => http.get<ContractReviewListItem[]>('/contracts/reviews').then((r) => r.data),
  get: (id: string) =>
    http.get<ContractReviewResponse>(`/contracts/reviews/${id}`).then((r) => r.data),
  remove: (id: string) => http.delete(`/contracts/reviews/${id}`).then((r) => r.data),
  clear: () => http.delete('/contracts/reviews').then((r) => r.data),
  async download(id: string, filename: string) {
    const resp = await http.get(`/contracts/reviews/${id}/export`, { responseType: 'blob' })
    const blob = new Blob([resp.data], {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename.endsWith('.docx') ? filename : `${filename}.docx`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  },
}

export const consultationsApi = {
  list: () =>
    http.get<ConsultationSessionSummary[]>('/consultations').then((r) => r.data),
  create: (title?: string, rag_enabled = true) =>
    http.post<ConsultationSessionSummary>('/consultations', { title, rag_enabled }).then((r) => r.data),
  get: (id: string) =>
    http.get<ConsultationSessionDetail>(`/consultations/${id}`).then((r) => r.data),
  update: (id: string, payload: { title?: string; rag_enabled: boolean }) =>
    http.patch<ConsultationSessionSummary>(`/consultations/${id}`, payload).then((r) => r.data),
  remove: (id: string) => http.delete(`/consultations/${id}`).then((r) => r.data),
  clear: () => http.delete('/consultations').then((r) => r.data),
  ask: (id: string, question: string, rag_enabled?: boolean) =>
    http
      .post<ConsultationMessage>(`/consultations/${id}/messages`, { question, rag_enabled })
      .then((r) => r.data),
}

export interface KnowledgeSearchOptions {
  top_k?: number
  score_threshold?: number
  law_name?: string
  level?: string
  in_force_only?: boolean
}

export const knowledgeApi = {
  status: () => http.get<KnowledgeBaseStatus>('/knowledge/status').then((r) => r.data),
  rebuild: () => http.post<KnowledgeBaseStatus>('/knowledge/rebuild').then((r) => r.data),
  search: (query: string, options: KnowledgeSearchOptions = {}) =>
    http
      .post<RetrievedArticle[]>('/knowledge/search', { query, ...options })
      .then((r) => r.data),
}

export const settingsApi = {
  getModel: () => http.get<ModelSettingsView>('/settings/model').then((r) => r.data),
  updateModel: (payload: Record<string, unknown>) =>
    http.put<ModelSettingsView>('/settings/model', payload).then((r) => r.data),
  testModel: () => http.post<{ ok: boolean; message: string }>('/settings/model/test').then((r) => r.data),
}

export const dashboardApi = {
  get: () => http.get<DashboardData>('/dashboard').then((r) => r.data),
}