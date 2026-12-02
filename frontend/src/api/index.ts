import http from './client'
import type {
  ChangeStatus,
  ConsultationMessage,
  ConsultationSessionDetail,
  ConsultationSessionSummary,
  ContractParseResult,
  ContractReviewListItem,
  ContractType,
  ContractReviewResponse,
  DashboardData,
  EmbeddingDownloadStatus,
  ExportKind,
  KnowledgeBaseStatus,
  KnowledgeRebuildStatus,
  ModelProfile,
  ModelProfilePayload,
  ModelSettingsView,
  RetrievedArticle,
  SampleContract,
  WebSearchProfile,
  WebSearchProfilePayload,
  WorkbenchChange,
  WorkbenchPayload,
  WorkbenchStats,
} from '../types'

export interface ReviewPayload {
  contract_type: string
  custom_contract_type?: string
  stance: string
  title?: string
  raw_text?: string
  source_type?: string
  rag_enabled: boolean
  sample_id?: string
  warnings?: string[]
}

export interface ChangeUpdateResult {
  change: WorkbenchChange
  stats: WorkbenchStats
}

const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
const MD_MIME = 'text/markdown; charset=utf-8'

const EXPORT_META: Record<ExportKind, { ext: string; mime: string }> = {
  report: { ext: '.docx', mime: DOCX_MIME },
  clean: { ext: '.docx', mime: DOCX_MIME },
  tracked: { ext: '.docx', mime: DOCX_MIME },
  markdown: { ext: '.md', mime: MD_MIME },
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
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
  detectType: (text: string) =>
    http
      .post<{
        contract_type: ContractType | null
        label: string | null
        confidence: string
        suggested_name: string | null
      }>('/contracts/detect-type',
        { text },
      )
      .then((r) => r.data),
  review: (payload: ReviewPayload) =>
    http.post<ContractReviewResponse>('/contracts/review', payload).then((r) => r.data),
  list: () => http.get<ContractReviewListItem[]>('/contracts/reviews').then((r) => r.data),
  get: (id: string) =>
    http.get<ContractReviewResponse>(`/contracts/reviews/${id}`).then((r) => r.data),
  remove: (id: string) => http.delete(`/contracts/reviews/${id}`).then((r) => r.data),
  clear: () => http.delete('/contracts/reviews').then((r) => r.data),

  workbench: (id: string) =>
    http.get<WorkbenchPayload>(`/contracts/reviews/${id}/workbench`).then((r) => r.data),
  updateChange: (id: string, changeId: string, payload: { status?: ChangeStatus; revised_text?: string; comment?: string }) =>
    http
      .patch<ChangeUpdateResult>(`/contracts/reviews/${id}/changes/${changeId}`, payload)
      .then((r) => r.data),
  batchChanges: (id: string, changeIds: string[], status: ChangeStatus) =>
    http
      .post<{ changes: WorkbenchChange[]; stats: WorkbenchStats }>(
        `/contracts/reviews/${id}/changes/batch`,
        { change_ids: changeIds, status },
      )
      .then((r) => r.data),

  async download(id: string, filename: string, kind: ExportKind = 'report') {
    const resp = await http.get(`/contracts/reviews/${id}/export`, {
      params: { kind },
      responseType: 'blob',
    })
    const meta = EXPORT_META[kind]
    saveBlob(
      new Blob([resp.data], { type: meta.mime }),
      filename.endsWith(meta.ext) ? filename : `${filename}${meta.ext}`,
    )
  },
}

export const consultationsApi = {
  list: () =>
    http.get<ConsultationSessionSummary[]>('/consultations').then((r) => r.data),
  create: (title?: string, rag_enabled = true, web_search_enabled?: boolean) =>
    http
      .post<ConsultationSessionSummary>('/consultations', {
        title,
        rag_enabled,
        ...(web_search_enabled === undefined ? {} : { web_search_enabled }),
      })
      .then((r) => r.data),
  get: (id: string) =>
    http.get<ConsultationSessionDetail>(`/consultations/${id}`).then((r) => r.data),
  update: (
    id: string,
    payload: { title?: string; rag_enabled?: boolean; web_search_enabled?: boolean },
  ) => http.patch<ConsultationSessionSummary>(`/consultations/${id}`, payload).then((r) => r.data),
  remove: (id: string) => http.delete(`/consultations/${id}`).then((r) => r.data),
  clear: () => http.delete('/consultations').then((r) => r.data),
  ask: (id: string, question: string, rag_enabled?: boolean) =>
    http
      .post<ConsultationMessage>(`/consultations/${id}/messages`, { question, rag_enabled })
      .then((r) => r.data),
  undoLastTurn: (id: string) =>
    http.delete(`/consultations/${id}/messages/last`).then((r) => r.data),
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
  rebuild: () =>
    http.post<KnowledgeRebuildStatus>('/knowledge/rebuild').then((r) => r.data),
  rebuildStatus: () =>
    http.get<KnowledgeRebuildStatus>('/knowledge/rebuild/status').then((r) => r.data),
  downloadEmbedding: (model: string) =>
    http
      .post<EmbeddingDownloadStatus>('/knowledge/embedding/download', { model })
      .then((r) => r.data),
  embeddingDownloadStatus: () =>
    http
      .get<EmbeddingDownloadStatus>('/knowledge/embedding/download/status')
      .then((r) => r.data),
  search: (query: string, options: KnowledgeSearchOptions = {}) =>
    http
      .post<RetrievedArticle[]>('/knowledge/search', { query, ...options })
      .then((r) => r.data),
}

export const settingsApi = {
  getModel: () => http.get<ModelSettingsView>('/settings/model').then((r) => r.data),
  updateModel: (payload: Record<string, unknown>) =>
    http.put<ModelSettingsView>('/settings/model', payload).then((r) => r.data),
  listModels: () => http.get<ModelProfile[]>('/settings/models').then((r) => r.data),
  createModel: (payload: ModelProfilePayload) =>
    http.post<ModelProfile>('/settings/models', payload).then((r) => r.data),
  updateProfile: (id: string, payload: Partial<ModelProfilePayload>) =>
    http.put<ModelProfile>(`/settings/models/${id}`, payload).then((r) => r.data),
  deleteModel: (id: string) => http.delete(`/settings/models/${id}`).then((r) => r.data),
  activateModel: (id: string) =>
    http.post<ModelProfile>(`/settings/models/${id}/activate`).then((r) => r.data),
  testModel: (profileId?: string) =>
    http
      .post<{ ok: boolean; message: string }>('/settings/model/test', profileId ? { profile_id: profileId } : {})
      .then((r) => r.data),
  listSearchProfiles: () =>
    http.get<WebSearchProfile[]>('/settings/web-search/profiles').then((r) => r.data),
  createSearchProfile: (payload: WebSearchProfilePayload) =>
    http.post<WebSearchProfile>('/settings/web-search/profiles', payload).then((r) => r.data),
  updateSearchProfile: (id: string, payload: Partial<WebSearchProfilePayload>) =>
    http.put<WebSearchProfile>(`/settings/web-search/profiles/${id}`, payload).then((r) => r.data),
  deleteSearchProfile: (id: string) =>
    http.delete(`/settings/web-search/profiles/${id}`).then((r) => r.data),
  activateSearchProfile: (id: string) =>
    http.post<WebSearchProfile>(`/settings/web-search/profiles/${id}/activate`).then((r) => r.data),
  testWebSearch: (profileId?: string) =>
    http
      .post<{ ok: boolean; message: string }>(
        '/settings/web-search/test',
        profileId ? { profile_id: profileId } : {},
      )
      .then((r) => r.data),
}

export const dashboardApi = {
  get: () => http.get<DashboardData>('/dashboard').then((r) => r.data),
}