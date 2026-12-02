<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { consultationsApi, contractsApi } from '../api'
import type {
  ConsultationSessionSummary,
  ContractReviewListItem,
  ContractType,
  RiskLevel,
  Stance,
} from '../types'
import {
  contractTypeLabel,
  RISK_LEVEL_LABEL,
  STANCE_LABEL,
  STATUS_LABEL,
} from '../types'
import { formatTime } from '../utils/format'
import RiskBadge from '../components/RiskBadge.vue'
import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/history.css'

const router = useRouter()
const tab = ref<'reviews' | 'sessions'>('reviews')
const loading = ref(false)
const reviews = ref<ContractReviewListItem[]>([])
const sessions = ref<ConsultationSessionSummary[]>([])
const search = ref('')
const levelFilter = ref<'all' | RiskLevel>('all')

const riskLevels: RiskLevel[] = ['high', 'medium', 'low', 'info']

async function load() {
  loading.value = true
  try {
    const [r, s] = await Promise.all([contractsApi.list(), consultationsApi.list()])
    reviews.value = r
    sessions.value = s.filter((session) => session.message_count > 0)
  } catch {
    /* 全局提示 */
  } finally {
    loading.value = false
  }
}
onMounted(load)

const filteredReviews = computed(() => {
  const kw = search.value.trim().toLowerCase()
  return reviews.value.filter((r) => {
    const matchKw = !kw || r.title.toLowerCase().includes(kw)
    const matchLevel = levelFilter.value === 'all' || r.overall_risk_level === levelFilter.value
    return matchKw && matchLevel
  })
})

const filteredSessions = computed(() => {
  const kw = search.value.trim().toLowerCase()
  return sessions.value.filter((s) => !kw || s.title.toLowerCase().includes(kw))
})

function typeLabel(v: string, custom?: string | null) {
  return contractTypeLabel(v, custom)
}
function stanceLabel(v: string) {
  return STANCE_LABEL[v as Stance] || v
}
function statusLabel(v: string) {
  return STATUS_LABEL[v as keyof typeof STATUS_LABEL] || v
}

function openReview(id: string) {
  router.push(`/review/${id}`)
}
function openSession(id: string) {
  router.push({ path: '/consultation', query: { session: id } })
}

function notifyHistoryRefresh() {
  window.dispatchEvent(new Event('la:history-refresh'))
}

async function removeReview(id: string) {
  try {
    await ElMessageBox.confirm('确定删除该审查记录吗？此操作不可恢复。', '删除审查记录', {
      type: 'warning',
      confirmButtonText: '确定删除',
    })
  } catch {
    return
  }
  try {
    await contractsApi.remove(id)
    reviews.value = reviews.value.filter((r) => r.id !== id)
    notifyHistoryRefresh()
    ElMessage.success('已删除')
  } catch {
    /* */
  }
}

async function clearReviews() {
  try {
    await ElMessageBox.confirm('确定清空全部审查记录吗？此操作不可恢复。', '清空审查记录', {
      type: 'warning',
      confirmButtonText: '确定清空',
    })
  } catch {
    return
  }
  try {
    await contractsApi.clear()
    reviews.value = []
    notifyHistoryRefresh()
    ElMessage.success('已清空审查记录')
  } catch {
    /* */
  }
}

async function removeSession(id: string) {
  try {
    await ElMessageBox.confirm('确定删除该咨询会话吗？此操作不可恢复。', '删除会话', {
      type: 'warning',
      confirmButtonText: '确定删除',
    })
  } catch {
    return
  }
  try {
    await consultationsApi.remove(id)
    sessions.value = sessions.value.filter((s) => s.id !== id)
    notifyHistoryRefresh()
    ElMessage.success('已删除')
  } catch {
    /* */
  }
}

async function clearSessions() {
  try {
    await ElMessageBox.confirm('确定清空全部咨询会话吗？此操作不可恢复。', '清空会话', {
      type: 'warning',
      confirmButtonText: '确定清空',
    })
  } catch {
    return
  }
  try {
    await consultationsApi.clear()
    sessions.value = []
    notifyHistoryRefresh()
    ElMessage.success('已清空咨询会话')
  } catch {
    /* */
  }
}
</script>

<template>
  <div class="page-container history-page page-stack">
    <section class="panel">
      <div class="history-head">
        <div class="history-head-copy">
          <h1 class="history-title">历史记录</h1>
          <p class="history-desc">集中查看、重新打开或清理合同审查与咨询会话记录。</p>
        </div>
        <el-radio-group v-model="tab" class="tab-switch">
          <el-radio-button value="reviews">
            合同审查<span class="tab-count">{{ reviews.length }}</span>
          </el-radio-button>
          <el-radio-button value="sessions">
            法律咨询<span class="tab-count">{{ sessions.length }}</span>
          </el-radio-button>
        </el-radio-group>
      </div>

      <div class="history-toolbar">
        <el-input v-model="search" placeholder="搜索标题…" clearable class="search-input">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>

        <el-select v-if="tab === 'reviews'" v-model="levelFilter" class="level-select">
          <el-option label="全部风险等级" value="all" />
          <el-option
            v-for="lv in riskLevels"
            :key="lv"
            :label="`${RISK_LEVEL_LABEL[lv]}风险`"
            :value="lv"
          />
        </el-select>

        <div class="toolbar-spacer" />

        <el-button size="small" @click="load">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
        <el-button
          v-if="tab === 'reviews'"
          size="small"
          type="danger"
          plain
          :disabled="!reviews.length"
          @click="clearReviews"
        >
          清空审查记录
        </el-button>
        <el-button
          v-else
          size="small"
          type="danger"
          plain
          :disabled="!sessions.length"
          @click="clearSessions"
        >
          清空咨询会话
        </el-button>
      </div>

      <div v-if="tab === 'reviews'" v-loading="loading" class="history-body">
        <EmptyState
          v-if="!reviews.length && !loading"
          icon="DocumentAdd"
          title="还没有审查记录"
          description="完成一次合同审查后，结果会自动保存在这里。"
        >
          <el-button type="primary" @click="router.push('/review')">新建合同审查</el-button>
        </EmptyState>

        <EmptyState
          v-else-if="!filteredReviews.length && !loading"
          icon="Filter"
          title="没有符合条件的记录"
          description="调整搜索关键词或风险等级筛选。"
          compact
        />

        <el-table v-else :data="filteredReviews" class="history-table">
          <el-table-column label="合同名称" min-width="240">
            <template #default="{ row }">
              <div class="cell-title">{{ row.title }}</div>
              <div class="cell-meta">
                {{ typeLabel(row.contract_type, row.custom_contract_type) }} ·
                {{ stanceLabel(row.stance) }}
              </div>
            </template>
          </el-table-column>
          <el-table-column label="整体风险" width="120">
            <template #default="{ row }"><RiskBadge :level="row.overall_risk_level" /></template>
          </el-table-column>
          <el-table-column label="风险数" width="110" align="center">
            <template #default="{ row }">
              <span class="tnum">{{ row.risk_count }}</span>
              <span v-if="row.high_risk_count" class="high-count">高 {{ row.high_risk_count }}</span>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <span class="state-chip">
                <span class="status-dot" :class="{ ok: row.status === 'succeeded', danger: row.status === 'failed' }" />
                {{ statusLabel(row.status) }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="时间" width="170">
            <template #default="{ row }">
              <span class="tnum cell-time">{{ formatTime(row.created_at) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button size="small" type="primary" text @click="openReview(row.id)">打开</el-button>
              <el-button size="small" type="danger" text @click="removeReview(row.id)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-else v-loading="loading" class="history-body">
        <EmptyState
          v-if="!sessions.length && !loading"
          icon="ChatDotRound"
          title="还没有咨询会话"
          description="发起一次法律咨询后，会话会保存在这里。"
        >
          <el-button type="primary" @click="router.push('/consultation')">发起法律咨询</el-button>
        </EmptyState>

        <EmptyState
          v-else-if="!filteredSessions.length && !loading"
          icon="Filter"
          title="没有符合条件的会话"
          description="调整搜索关键词后重试。"
          compact
        />

        <el-table v-else :data="filteredSessions" class="history-table">
          <el-table-column label="会话标题" min-width="280">
            <template #default="{ row }">
              <div class="cell-title">{{ row.title }}</div>
              <div class="cell-meta">{{ row.message_count }} 条消息</div>
            </template>
          </el-table-column>
          <el-table-column label="知识库" width="120">
            <template #default="{ row }">
              <span class="state-chip">
                <span class="status-dot" :class="{ ok: row.rag_enabled }" />
                {{ row.rag_enabled ? '已开启' : '已关闭' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="更新时间" width="180">
            <template #default="{ row }">
              <span class="tnum cell-time">{{ formatTime(row.updated_at) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button size="small" type="primary" text @click="openSession(row.id)">打开</el-button>
              <el-button size="small" type="danger" text @click="removeSession(row.id)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </section>
  </div>
</template>