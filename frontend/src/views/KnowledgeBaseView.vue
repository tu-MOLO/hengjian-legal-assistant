<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { knowledgeApi } from '../api'
import type { KnowledgeBaseStatus, KnowledgeRebuildStatus, RetrievedArticle } from '../types'
import { formatTime } from '../utils/format'
import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/knowledge.css'

interface SourceFile {
  path: string
  law_name: string
  level?: string
  version?: string
  articles: number
  source_url: string
}
interface SourceInfo {
  provider?: string
  repo?: string
  branch?: string
  license?: string
  fetched_at?: string
  files?: SourceFile[]
  errors?: string[]
  note?: string
}

let cachedStatus: KnowledgeBaseStatus | null = null

const loading = ref(!cachedStatus)
const status = ref<KnowledgeBaseStatus | null>(cachedStatus)
const rebuildState = ref<KnowledgeRebuildStatus>({
  status: 'idle',
  progress: 0,
  message: '',
  started_at: null,
  finished_at: null,
})
const rebuildLoading = computed(() => rebuildState.value.status === 'running')
let pollTimer: number | null = null

function stopPolling() {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

async function pollRebuild() {
  try {
    const state = await knowledgeApi.rebuildStatus()
    rebuildState.value = state
    if (state.status === 'running') return
    stopPolling()
    if (state.status === 'succeeded') {
      await load()
      ElMessage.success(state.message || '索引重建完成')
    } else if (state.status === 'failed') {
      ElMessage.error(state.message || '索引重建失败')
    }
  } catch {
    stopPolling()
  }
}

function startPolling() {
  stopPolling()
  pollTimer = window.setInterval(pollRebuild, 1500)
}

const query = ref('')
const searching = ref(false)
const results = ref<RetrievedArticle[]>([])
const searched = ref(false)
const levelFilter = ref('')
const lawFilter = ref('')
const inForceOnly = ref(true)
const lawCascade = ref<string[]>([])

const levelRows = computed(() => {
  const counts = status.value?.level_counts || {}
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0) || 1
  return Object.entries(counts)
    .map(([name, count]) => ({ name, count, pct: Math.max(2, Math.round((count / total) * 100)) }))
    .sort((a, b) => b.count - a.count)
})

const validRate = computed(() => {
  const total = status.value?.article_count || 0
  if (!total) return 0
  return Math.round(((status.value?.in_force_count || 0) / total) * 100)
})

function matchLabel(type?: string) {
  if (type === 'article_no') return '条号直查'
  if (type === 'keyword') return '关键词'
  return '语义'
}

const source = computed<SourceInfo>(() => {
  const m = status.value?.manifest as { source?: SourceInfo } | undefined
  return (m?.source as SourceInfo) || {}
})

const manifestTime = computed(() => {
  const m = status.value?.manifest as { imported_at?: string } | undefined
  return m?.imported_at ? formatTime(m.imported_at) : ''
})

const lawCascadeOptions = computed(() => {
  const groups = new Map<string, Set<string>>()
  for (const file of source.value.files || []) {
    const level = file.level || '其他'
    const names = groups.get(level) || new Set<string>()
    names.add(file.law_name)
    groups.set(level, names)
  }
  const order = levelRows.value.map((row) => row.name)
  const sortedLevels = [...groups.keys()].sort((a, b) => {
    const ia = order.indexOf(a)
    const ib = order.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib)
  })
  return [
    { value: '全部', label: '全部' },
    ...sortedLevels.map((level) => ({
      value: level,
      label: level,
      children: [
        { value: '全部', label: '全部' },
        ...[...(groups.get(level) || [])]
          .sort((a, b) => a.localeCompare(b, 'zh-CN'))
          .map((law) => ({ value: law, label: law })),
      ],
    })),
  ]
})

watch(lawCascade, (path) => {
  if (!path.length || path[0] === '全部') {
    levelFilter.value = ''
    lawFilter.value = ''
    return
  }
  levelFilter.value = path[0]
  lawFilter.value = path[1] && path[1] !== '全部' ? path[1] : ''
})

const statusLabel = computed(() => {
  const s = status.value?.status
  return s === 'ready' ? '可用' : s === 'empty' ? '为空' : s === 'unavailable' ? '不可用' : '异常'
})

const statusIcon = computed(() => {
  const s = status.value?.status
  if (s === 'ready') return 'CircleCheckFilled'
  if (s === 'empty') return 'FolderOpened'
  if (s === 'unavailable') return 'WarningFilled'
  return 'CircleCloseFilled'
})

const statusClass = computed(() => {
  const s = status.value?.status
  if (s === 'ready') return 'is-ready'
  if (s === 'empty') return 'is-empty'
  return 'is-danger'
})

async function load() {
  if (!cachedStatus) loading.value = true
  try {
    status.value = await knowledgeApi.status()
    cachedStatus = status.value
  } catch {
    /* */
  } finally {
    loading.value = false
  }
}
onMounted(async () => {
  await load()
  try {
    const state = await knowledgeApi.rebuildStatus()
    rebuildState.value = state
    if (state.status === 'running') startPolling()
  } catch {
    /* */
  }
})
onBeforeUnmount(stopPolling)

async function rebuild() {
  try {
    await ElMessageBox.confirm(
      '将根据已导入的条文数据重建向量索引，耗时取决于数据规模。确定继续吗？',
      '重建索引',
      { type: 'warning', confirmButtonText: '开始重建' },
    )
  } catch {
    return
  }
  try {
    rebuildState.value = await knowledgeApi.rebuild()
    startPolling()
  } catch {
    /* 全局错误提示 */
  }
}

async function search() {
  if (!query.value.trim()) {
    ElMessage.warning('请输入检索内容')
    return
  }
  searching.value = true
  searched.value = true
  try {
    results.value = await knowledgeApi.search(query.value.trim(), {
      level: levelFilter.value || undefined,
      law_name: lawFilter.value?.trim() || undefined,
      in_force_only: inForceOnly.value,
    })
  } catch {
    results.value = []
  } finally {
    searching.value = false
  }
}
</script>

<template>
  <div class="page-container kb-page page-stack">
    <div v-if="loading" class="panel kb-loading-panel">
      <el-skeleton :rows="5" animated />
    </div>

    <template v-else-if="status">
      <section class="panel kb-hero" :class="statusClass">
        <span class="kb-hero-icon">
          <el-icon><component :is="statusIcon" /></el-icon>
        </span>
        <div class="kb-hero-main">
          <div class="kb-hero-title-row">
            <h1 class="kb-hero-title">法律知识库{{ statusLabel }}</h1>
            <span class="chip">{{ status.embedding_provider }}</span>
          </div>
          <p class="kb-hero-msg">{{ status.message }}</p>
        </div>
        <div class="kb-hero-actions">
          <el-button size="small" @click="load">
            <el-icon><Refresh /></el-icon>刷新
          </el-button>
          <el-button
            size="small"
            type="primary"
            :loading="rebuildLoading"
            :disabled="!status.article_count || rebuildLoading"
            @click="rebuild"
          >
            重建索引
          </el-button>
        </div>
      </section>

      <section
        v-if="rebuildState.status === 'running' || rebuildState.status === 'failed'"
        class="panel kb-rebuild-progress"
      >
        <div class="panel-header">
          <h3 class="section-title"><el-icon><Refresh /></el-icon>索引重建</h3>
          <span class="chip tnum">{{ Math.round(rebuildState.progress * 100) }}%</span>
        </div>
        <el-progress
          :percentage="Math.round(rebuildState.progress * 100)"
          :status="rebuildState.status === 'failed' ? 'exception' : undefined"
        />
        <p class="kb-hero-msg">{{ rebuildState.message }}</p>
      </section>

      <section class="kb-metrics">
        <div class="kb-metric">
          <span class="kb-metric-label">已导入法律</span>
          <span class="kb-metric-value tnum">{{ status.law_count }}<small>部</small></span>
        </div>
        <div class="kb-metric">
          <span class="kb-metric-label">条文总数</span>
          <span class="kb-metric-value tnum">{{ status.article_count }}<small>条</small></span>
        </div>
        <div class="kb-metric">
          <span class="kb-metric-label">现行有效</span>
          <span class="kb-metric-value tnum">
            {{ status.in_force_count }}<small>条 · {{ validRate }}%</small>
          </span>
        </div>
      </section>

      <el-alert
        v-if="status.embedding_mismatch"
        type="error"
        :closable="false"
        show-icon
        title="索引与当前嵌入配置不一致"
        description="请点击「重建索引」使向量空间与当前模型匹配，否则检索结果不可靠。"
      />
      <el-alert
        v-else-if="status.embedding_message"
        type="warning"
        :closable="false"
        show-icon
        :title="status.embedding_message"
      />

      <div class="kb-columns">
        <section class="panel">
          <div class="panel-header">
            <h3 class="section-title"><el-icon><Files /></el-icon>法律清单</h3>
            <span class="chip">{{ status.laws.length }} 部</span>
          </div>
          <div v-if="levelRows.length" class="level-distribution">
            <div v-for="row in levelRows" :key="row.name" class="level-row">
              <span class="level-name">{{ row.name }}</span>
              <span class="level-bar"><i :style="{ width: `${row.pct}%` }" /></span>
              <span class="level-count tnum">{{ row.count }}</span>
            </div>
          </div>

          <div v-if="status.laws.length" class="law-tags">
            <span v-for="law in status.laws" :key="law" class="law-tag" :title="law">{{ law }}</span>
          </div>
          <EmptyState
            v-else
            icon="Files"
            title="尚未导入法律条文"
            description="请运行数据获取脚本并重建索引。"
            compact
          />
        </section>

        <section class="panel">
          <div class="panel-header">
            <h3 class="section-title"><el-icon><Link /></el-icon>数据来源</h3>
            <a v-if="source.repo" :href="source.repo" target="_blank" rel="noopener noreferrer" class="source-link">
              仓库地址<el-icon><TopRight /></el-icon>
            </a>
          </div>

          <div v-if="source.provider" class="source-list">
            <div class="source-row">
              <span>来源</span>
              <b>{{ source.provider }}</b>
            </div>
            <div class="source-row">

              <span>获取 / 导入时间</span>
              <b>{{ formatTime(source.fetched_at || '') || manifestTime || '—' }}</b>
            </div>
          </div>
          <EmptyState
            v-else
            icon="Link"
            title="暂无数据来源记录"
            description="请先运行数据获取脚本。"
            compact
          />

          <div v-if="source.files?.length" class="kb-files">
            <div class="kb-files-title">已导入文件（{{ source.files.length }}）</div>
            <el-table :data="source.files" size="small" height="220">
              <el-table-column prop="law_name" label="法律名称" min-width="170" show-overflow-tooltip />
              <el-table-column prop="level" label="层级" width="88" />
              <el-table-column prop="version" label="版本" width="104" />
              <el-table-column prop="articles" label="条文数" width="72" align="center" />
            </el-table>
            <p v-if="source.note" class="source-note">{{ source.note }}</p>
          </div>
        </section>
      </div>

      <section class="panel">

        <div class="panel-header">
          <h3 class="section-title"><el-icon><Search /></el-icon>检索测试</h3>
          <span class="text-tertiary" style="font-size: 12px">用于验证知识库召回效果</span>
        </div>
        <div class="search-bar">
          <el-input
            v-model="query"
            placeholder="输入问题或关键词，例如：买卖合同逾期付款"
            @keydown.enter="search"
          >
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
          <el-button type="primary" :loading="searching" @click="search">检索</el-button>
        </div>
        <div class="search-filters">
          <span class="filter-label">筛选条件</span>
          <el-cascader
            v-model="lawCascade"
            :options="lawCascadeOptions"
            :props="{ expandTrigger: 'hover' }"
            size="small"
            placeholder="选择法律文件（全部）"
            clearable
            style="width: 260px"
          />
          <el-checkbox v-model="inForceOnly" size="small">仅检索现行有效版本</el-checkbox>
          <span class="filter-hint">仅作用于本次检索，不影响知识库数据</span>
        </div>

        <div v-if="searched" class="search-results">
          <EmptyState
            v-if="!results.length"
            icon="Search"
            title="未检索到符合条件的条文"
            description="可能相似度过低、筛选条件过严或知识库为空。"
            compact
          />
          <div v-for="(r, i) in results" :key="i" class="search-item">
            <div class="search-item-head">
              <span class="score-badge tnum">{{ r.score.toFixed(3) }}</span>
              <b>《{{ r.law_name }}》{{ r.article_no }}</b>
              <span v-if="r.division" class="search-article">{{ r.division }}</span>
              <span class="meta-tag">{{ matchLabel(r.match_type) }}</span>
            </div>
            <div class="search-item-meta">
              <span v-if="r.level">{{ r.level }}</span>
              <span v-if="r.version">版本 {{ r.version }}</span>
              <span :class="r.in_force === false ? 'is-expired' : 'is-valid'">
                {{ r.in_force === false ? '已失效' : '现行有效' }}
              </span>
              <span v-if="r.chapter">{{ r.chapter }}</span>
            </div>
            <p class="search-item-text">{{ r.text }}</p>
          </div>
        </div>
      </section>

      <section class="panel kb-tech-panel">
        <div class="panel-header">
          <h3 class="section-title"><el-icon><Setting /></el-icon>技术详情</h3>
          <span class="text-tertiary" style="font-size: 12px">向量索引与嵌入配置</span>
        </div>
        <div class="tech-grid">
          <div class="tech-item"><span>向量数据库</span><b>ChromaDB（余弦距离）</b></div>
          <div class="tech-item"><span>索引分块</span><b class="tnum">{{ status.chunk_count }}</b></div>
          <div class="tech-item"><span>集合条目</span><b class="tnum">{{ status.collection_count }}</b></div>
          <div class="tech-item"><span>嵌入提供方</span><b>{{ status.embedding_provider }}</b></div>
          <div class="tech-item"><span>嵌入模型</span><b>{{ status.embedding_model }}</b></div>
          <div class="tech-item"><span>已失效版本</span><b class="tnum">{{ status.expired_count }}</b></div>
          <div class="tech-item"><span>嵌入可用</span><b>{{ status.embedding_available ? '是' : '否' }}</b></div>
          <div class="tech-item"><span>索引构建时间</span><b>{{ manifestTime || '—' }}</b></div>
        </div>
      </section>
    </template>
  </div>
</template>