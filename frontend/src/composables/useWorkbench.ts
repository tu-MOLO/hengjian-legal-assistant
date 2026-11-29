import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { contractsApi } from '../api'
import type {
  ChangeStatus,
  ExportKind,
  RiskLevel,
  WorkbenchChange,
  WorkbenchPayload,
  WorkbenchStats,
} from '../types'

export type ViewMode = 'revision' | 'hidden' | 'original' | 'revised'
export type SortBy = 'doc' | 'level'

interface ChangeSnapshot {
  id: string
  status: ChangeStatus
  revised_text: string
}

interface UndoEntry {
  label: string
  before: ChangeSnapshot[]
  after: ChangeSnapshot[]
}

const LEVEL_ORDER: Record<RiskLevel, number> = { high: 3, medium: 2, low: 1, info: 0 }

function computeStats(changes: WorkbenchChange[]): WorkbenchStats {
  const stats: WorkbenchStats = {
    total: changes.length,
    pending: 0,
    accepted: 0,
    rejected: 0,
    ignored: 0,
    anchor_failed: 0,
    high: 0,
    medium: 0,
    low: 0,
    info: 0,
  }
  for (const c of changes) {
    stats[c.status] += 1
    stats[c.risk_level] += 1
    if (c.anchor_status === 'failed') stats.anchor_failed += 1
  }
  return stats
}

export function useWorkbench(getReviewId: () => string) {
  const payload = ref<WorkbenchPayload | null>(null)
  const loading = ref(true)
  const error = ref('')
  const activeId = ref('')
  const mode = ref<ViewMode>('revision')
  const levelFilter = ref<RiskLevel[]>(['high', 'medium', 'low', 'info'])
  const statusFilter = ref<ChangeStatus[]>(['pending', 'accepted', 'rejected', 'ignored'])
  const sortBy = ref<SortBy>('doc')
  const selectedIds = ref<string[]>([])
  const undoStack = ref<UndoEntry[]>([])
  const redoStack = ref<UndoEntry[]>([])
  const busy = ref(false)

  const changes = computed<WorkbenchChange[]>(() => payload.value?.changes || [])
  const blocks = computed(() => payload.value?.document.blocks || [])
  const stats = computed(() => computeStats(changes.value))

  const changeMap = computed(() => {
    const map: Record<string, WorkbenchChange> = {}
    for (const c of changes.value) map[c.change_id] = c
    return map
  })

  const byBlock = computed(() => {
    const map: Record<string, WorkbenchChange[]> = {}
    for (const c of changes.value) {
      if (!c.block_id) continue
      ;(map[c.block_id] ||= []).push(c)
    }
    for (const list of Object.values(map)) {
      list.sort((a, b) => a.start - b.start)
    }
    return map
  })

  const docOrdered = computed(() => {
    const blockIndex: Record<string, number> = {}
    blocks.value.forEach((b, i) => (blockIndex[b.block_id] = i))
    return [...changes.value].sort((a, b) => {
      const ai = blockIndex[a.block_id] ?? 9999
      const bi = blockIndex[b.block_id] ?? 9999
      if (ai !== bi) return ai - bi
      return (a.start < 0 ? 1e9 : a.start) - (b.start < 0 ? 1e9 : b.start)
    })
  })

  const filtered = computed(() => {
    const list = docOrdered.value.filter(
      (c) => levelFilter.value.includes(c.risk_level) && statusFilter.value.includes(c.status),
    )
    if (sortBy.value !== 'level') return list
    return [...list].sort((a, b) => {
      const diff = LEVEL_ORDER[b.risk_level] - LEVEL_ORDER[a.risk_level]
      if (diff !== 0) return diff
      return docOrdered.value.indexOf(a) - docOrdered.value.indexOf(b)
    })
  })

  const activeChange = computed(() =>
    activeId.value ? changeMap.value[activeId.value] || null : null,
  )
  const failedChanges = computed(() => changes.value.filter((c) => c.anchor_status === 'failed'))

  async function load() {
    const id = getReviewId()
    if (!id) return
    loading.value = true
    error.value = ''
    payload.value = null
    activeId.value = ''
    selectedIds.value = []
    undoStack.value = []
    redoStack.value = []
    try {
      payload.value = await contractsApi.workbench(id)
      // 不自动选中：避免首屏被强制滚到文档中部，由用户点击开始
      activeId.value = ''
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  }

  function replaceChange(next: WorkbenchChange) {
    if (!payload.value) return
    const idx = payload.value.changes.findIndex((c) => c.change_id === next.change_id)
    if (idx >= 0) payload.value.changes[idx] = next
  }

  function snapshot(ids: string[]): ChangeSnapshot[] {
    return ids
      .map((id) => {
        const c = changeMap.value[id]
        return c ? { id, status: c.status, revised_text: c.revised_text } : null
      })
      .filter((x): x is ChangeSnapshot => Boolean(x))
  }

  /** 把一组快照写回后端：文本有变化才逐条提交，其余按状态合并批量提交。 */
  async function restore(items: ChangeSnapshot[]) {
    const reviewId = getReviewId()
    const grouped: Record<string, string[]> = {}
    for (const item of items) {
      const current = changeMap.value[item.id]
      if (!current) continue
      if (current.revised_text !== item.revised_text) {
        const res = await contractsApi.updateChange(reviewId, item.id, {
          revised_text: item.revised_text,
          status: item.status,
        })
        replaceChange(res.change)
      } else if (current.status !== item.status) {
        ;(grouped[item.status] ||= []).push(item.id)
      }
    }
    for (const [status, ids] of Object.entries(grouped)) {
      if (!ids.length) continue
      const res = await contractsApi.batchChanges(reviewId, ids, status as ChangeStatus)
      res.changes.forEach(replaceChange)
    }
  }

  async function commit(
    before: ChangeSnapshot[],
    after: ChangeSnapshot[],
    label: string,
  ): Promise<boolean> {
    const reviewId = getReviewId()
    busy.value = true
    // 乐观更新，失败回滚
    for (const item of after) {
      const c = changeMap.value[item.id]
      if (c) {
        c.status = item.status
        c.revised_text = item.revised_text
      }
    }
    try {
      const textChanged = before.some(
        (b) => after.find((a) => a.id === b.id)?.revised_text !== b.revised_text,
      )
      if (textChanged) {
        for (const item of after) {
          const res = await contractsApi.updateChange(reviewId, item.id, {
            status: item.status,
            revised_text: item.revised_text,
          })
          replaceChange(res.change)
        }
      } else {
        const grouped: Record<string, string[]> = {}
        for (const item of after) (grouped[item.status] ||= []).push(item.id)
        for (const [status, ids] of Object.entries(grouped)) {
          const res = await contractsApi.batchChanges(reviewId, ids, status as ChangeStatus)
          res.changes.forEach(replaceChange)
        }
      }
      undoStack.value.push({ label, before, after })
      redoStack.value = []
      return true
    } catch (e) {
      for (const item of before) {
        const c = changeMap.value[item.id]
        if (c) {
          c.status = item.status
          c.revised_text = item.revised_text
        }
      }
      ElMessage.error((e as Error).message || '操作失败')
      return false
    } finally {
      busy.value = false
    }
  }

  async function setStatus(ids: string[], status: ChangeStatus, label: string) {
    if (!ids.length || busy.value) return
    const before = snapshot(ids)
    const after = before.map((item) => ({ ...item, status }))
    await commit(before, after, label)
  }

  async function saveRevised(id: string, text: string, status?: ChangeStatus) {
    const current = changeMap.value[id]
    if (!current) return
    const before = snapshot([id])
    const after: ChangeSnapshot[] = [
      { id, status: status || current.status, revised_text: text },
    ]
    await commit(before, after, status ? '编辑并采纳' : '编辑建议')
  }

  /** 批注持久化到后端，刷新或换设备后仍可看到。 */
  async function addComment(id: string, text: string) {
    if (!text.trim()) return
    try {
      const res = await contractsApi.updateChange(getReviewId(), id, { comment: text.trim() })
      replaceChange(res.change)
      ElMessage.success('已记录批注')
    } catch (e) {
      ElMessage.error((e as Error).message || '批注保存失败')
    }
  }

  async function undo() {
    const entry = undoStack.value.pop()
    if (!entry || busy.value) return
    busy.value = true
    try {
      await restore(entry.before)
      redoStack.value.push(entry)
      ElMessage.success(`已撤销：${entry.label}`)
    } catch (e) {
      ElMessage.error((e as Error).message || '撤销失败')
      undoStack.value.push(entry)
    } finally {
      busy.value = false
    }
  }

  async function redo() {
    const entry = redoStack.value.pop()
    if (!entry || busy.value) return
    busy.value = true
    try {
      await restore(entry.after)
      undoStack.value.push(entry)
      ElMessage.success(`已重做：${entry.label}`)
    } catch (e) {
      ElMessage.error((e as Error).message || '重做失败')
      redoStack.value.push(entry)
    } finally {
      busy.value = false
    }
  }

  function selectChange(id: string) {
    if (id) activeId.value = id
  }

  function toggleSelected(id: string) {
    const idx = selectedIds.value.indexOf(id)
    if (idx >= 0) selectedIds.value.splice(idx, 1)
    else selectedIds.value.push(id)
  }

  function selectAllFiltered() {
    selectedIds.value = filtered.value.map((c) => c.change_id)
  }

  function clearSelection() {
    selectedIds.value = []
  }

  async function exportAs(kind: ExportKind, title: string) {
    const suffix =
      kind === 'clean' ? '（修改稿）' : kind === 'tracked' ? '（修订稿）' : '（审查报告）'
    try {
      await contractsApi.download(getReviewId(), `${title || '合同'}${suffix}`, kind)
      ElMessage.success('导出成功')
    } catch (e) {
      ElMessage.error((e as Error).message || '导出失败')
    }
  }

  return {
    payload,
    loading,
    error,
    changes,
    blocks,
    byBlock,
    stats,
    changeMap,
    filtered,
    activeId,
    activeChange,
    failedChanges,
    mode,
    levelFilter,
    statusFilter,
    sortBy,
    selectedIds,
    busy,
    canUndo: computed(() => undoStack.value.length > 0),
    canRedo: computed(() => redoStack.value.length > 0),
    load,
    setStatus,
    saveRevised,
    addComment,
    undo,
    redo,
    selectChange,
    toggleSelected,
    selectAllFiltered,
    clearSelection,
    exportAs,
  }
}
