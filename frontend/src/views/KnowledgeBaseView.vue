<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { knowledgeApi } from '../api'
import type { KnowledgeBaseStatus, RetrievedArticle } from '../types'
import { formatTime } from '../utils/format'
import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/knowledge.css'

interface SourceFile {
  path: string
  law_name: string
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

const loading = ref(true)
const rebuilding = ref(false)
const status = ref<KnowledgeBaseStatus | null>(null)

const query = ref('')
const searching = ref(false)
const results = ref<RetrievedArticle[]>([])
const searched = ref(false)

const source = computed<SourceInfo>(() => {
  const m = status.value?.manifest as { source?: SourceInfo } | undefined
  return (m?.source as SourceInfo) || {}
})

const manifestTime = computed(() => {
  const m = status.value?.manifest as { imported_at?: string } | undefined
  return m?.imported_at ? formatTime(m.imported_at) : ''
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
  loading.value = true
  try {
    status.value = await knowledgeApi.status()
  } catch {
    /* */
  } finally {
    loading.value = false
  }
}
onMounted(load)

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
  rebuilding.value = true
  try {
    status.value = await knowledgeApi.rebuild()
    ElMessage.success('索引重建完成')
  } catch {
    /* */
  } finally {
    rebuilding.value = false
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
    results.value = await knowledgeApi.search(query.value.trim())
  } catch {
    results.value = []
  } finally {
    searching.value = false
  }
}
</script>

<template>
  <div class="page-container kb-page page-stack">
    <div v-if="loading" class="panel">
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
            :loading="rebuilding"
            :disabled="!status.article_count"
            @click="rebuild"
          >
            重建索引
          </el-button>
        </div>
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
          <span class="kb-metric-label">嵌入方式</span>
          <span class="kb-metric-value kb-metric-text">{{ status.embedding_model }}</span>
        </div>
      </section>

      <el-alert
        v-if="status.embedding_message"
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
          <div v-if="status.laws.length" class="law-tags">
            <span v-for="law in status.laws" :key="law" class="law-tag">{{ law }}</span>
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
              <span>分支</span>
              <b>{{ source.branch || '—' }}</b>
            </div>
            <div class="source-row">
              <span>许可 / 使用说明</span>
              <b class="source-license">{{ source.license || '未提供' }}</b>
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

          <el-collapse v-if="source.files?.length" class="kb-detail-collapse">
            <el-collapse-item :title="`已导入文件（${source.files.length}）`" name="files">
              <el-table :data="source.files" size="small">
                <el-table-column prop="law_name" label="法律名称" min-width="170" show-overflow-tooltip />
                <el-table-column prop="articles" label="条文数" width="80" align="center" />
                <el-table-column prop="path" label="仓库路径" min-width="160" show-overflow-tooltip />
              </el-table>
              <p v-if="source.note" class="source-note">{{ source.note }}</p>
            </el-collapse-item>
          </el-collapse>
        </section>
      </div>

      <section class="panel">
        <el-collapse class="kb-tech-collapse">
          <el-collapse-item title="技术详情" name="tech">
            <div class="tech-grid">
              <div class="tech-item"><span>向量数据库</span><b>ChromaDB（余弦距离）</b></div>
              <div class="tech-item"><span>集合条目</span><b class="tnum">{{ status.collection_count }}</b></div>
              <div class="tech-item"><span>嵌入提供方</span><b>{{ status.embedding_provider }}</b></div>
              <div class="tech-item"><span>嵌入模型</span><b>{{ status.embedding_model }}</b></div>
              <div class="tech-item"><span>嵌入可用</span><b>{{ status.embedding_available ? '是' : '否' }}</b></div>
              <div class="tech-item"><span>索引构建时间</span><b>{{ manifestTime || '—' }}</b></div>
            </div>
          </el-collapse-item>
        </el-collapse>
      </section>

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

        <div v-if="searched" class="search-results">
          <EmptyState
            v-if="!results.length"
            icon="Search"
            title="未检索到符合条件的条文"
            description="可能相似度过低或知识库为空。"
            compact
          />
          <div v-for="(r, i) in results" :key="i" class="search-item">
            <div class="search-item-head">
              <span class="score-badge tnum">{{ r.score.toFixed(3) }}</span>
              <b>{{ r.law_name }}</b>
              <span class="search-article">{{ r.article_no }}</span>
            </div>
            <p class="search-item-text">{{ r.text }}</p>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>