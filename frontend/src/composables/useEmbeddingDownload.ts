import { computed, reactive } from 'vue'
import { ElMessage } from 'element-plus'
import { knowledgeApi } from '../api'
import type { EmbeddingDownloadStatus } from '../types'

// 状态与轮询都放在模块级：切换页面导致设置组件销毁重建时进度不丢失，
// 轮询在后台继续跑，回到设置页后刷新一次后端状态即可接着显示。
const state = reactive<EmbeddingDownloadStatus>({
  status: 'idle',
  progress: 0,
  message: '',
  model: '',
  started_at: null,
  finished_at: null,
})

let pollTimer: number | undefined
let notifiedKey = ''

function stopPolling() {
  if (pollTimer !== undefined) {
    window.clearTimeout(pollTimer)
    pollTimer = undefined
  }
}

function schedulePolling() {
  if (pollTimer !== undefined) return
  pollTimer = window.setTimeout(async () => {
    pollTimer = undefined
    try {
      applyStatus(await knowledgeApi.embeddingDownloadStatus())
    } catch {
      // 轮询失败不影响已有显示，运行中则继续尝试。
      if (state.status === 'running') schedulePolling()
    }
  }, 1500)
}

function notifyTerminal() {
  if (state.status === 'idle' || state.status === 'running') return
  const key = `${state.status}:${state.finished_at ?? ''}`
  if (notifiedKey === key) return
  notifiedKey = key
  if (state.status === 'succeeded') {
    ElMessage.success('模型就绪，索引已重建')
  } else {
    ElMessage.error(state.message || '模型下载失败')
  }
}

function applyStatus(s: EmbeddingDownloadStatus) {
  Object.assign(state, s)
  if (s.status === 'running') {
    schedulePolling()
  } else {
    stopPolling()
    notifyTerminal()
  }
}

export function useEmbeddingDownload() {
  const downloading = computed(() => state.status === 'running')

  /** 组件挂载时调用：从后端恢复真实进度，运行中则接管轮询。 */
  async function refresh() {
    try {
      applyStatus(await knowledgeApi.embeddingDownloadStatus())
    } catch {
      // 后端暂时不可达时保留当前显示。
    }
  }

  async function start(model: string) {
    notifiedKey = ''
    const s = await knowledgeApi.downloadEmbedding(model)
    applyStatus(s)
    ElMessage.info('已开始下载模型，进度如下')
  }

  return { state, downloading, refresh, start }
}
