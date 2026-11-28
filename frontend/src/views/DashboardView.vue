<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { consultationsApi, contractsApi, dashboardApi } from '../api'
import type {
  ConsultationSessionSummary,
  ContractReviewListItem,
  ContractType,
  DashboardData,
  RiskLevel,
} from '../types'
import { CONTRACT_TYPE_LABEL } from '../types'
import { formatTime } from '../utils/format'
import RiskBadge from '../components/RiskBadge.vue'
import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/dashboard.css'

const router = useRouter()
const loading = ref(true)
const error = ref('')
const data = ref<DashboardData | null>(null)
const allReviews = ref<ContractReviewListItem[]>([])
const allSessions = ref<ConsultationSessionSummary[]>([])

const riskLevels: { level: RiskLevel; label: string }[] = [
  { level: 'high', label: '高风险' },
  { level: 'medium', label: '中风险' },
  { level: 'low', label: '低风险' },
  { level: 'info', label: '提示' },
]

function currentGreeting(): string {
  const hour = new Date().getHours()
  if (hour < 5) return '夜深了，注意休息哦。'
  if (hour < 9) return '早上好，祝您办公愉快！'
  if (hour < 12) return '上午好，祝您办公愉快！'
  if (hour < 14) return '中午好，记得午间小憩。'
  if (hour < 18) return '下午好，祝您办公愉快！'
  if (hour < 23) return '晚上好，今天辛苦了。'
  return '夜深了，注意休息哦。'
}

const greeting = ref(currentGreeting())
let greetingTimer: ReturnType<typeof setInterval> | undefined

interface WorkRecord {
  kind: 'review' | 'session'
  id: string
  title: string
  time: string
  risk?: RiskLevel
  contractType?: ContractType
  messageCount?: number
}

const workRecords = computed<WorkRecord[]>(() => {
  const records: WorkRecord[] = allReviews.value.map((review) => ({
    kind: 'review',
    id: review.id,
    title: review.title,
    time: review.created_at,
    risk: review.overall_risk_level,
    contractType: review.contract_type,
  }))
  for (const session of allSessions.value) {
    records.push({
      kind: 'session',
      id: session.id,
      title: session.title,
      time: session.updated_at,
      messageCount: session.message_count,
    })
  }
  return records.sort((a, b) => new Date(b.time).getTime() - new Date(a.time).getTime())
})

const riskSummary = computed(() =>
  riskLevels.map((item) => ({
    ...item,
    count: allReviews.value.filter((review) => review.overall_risk_level === item.level).length,
  })),
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [dash, reviews, sessions] = await Promise.all([
      dashboardApi.get(),
      contractsApi.list(),
      consultationsApi.list(),
    ])
    data.value = dash
    allReviews.value = reviews
    allSessions.value = sessions.filter((session) => session.message_count > 0)
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

function riskPercent(count: number): number {
  return allReviews.value.length ? Math.round((count / allReviews.value.length) * 100) : 0
}

function openRecord(record: WorkRecord) {
  if (record.kind === 'review') {
    router.push(`/review/${record.id}`)
  } else {
    router.push({ path: '/consultation', query: { session: record.id } })
  }
}

onMounted(() => {
  load()
  window.addEventListener('la:history-refresh', load)
  greetingTimer = setInterval(() => {
    greeting.value = currentGreeting()
  }, 60 * 1000)
})

onUnmounted(() => {
  window.removeEventListener('la:history-refresh', load)
  if (greetingTimer) clearInterval(greetingTimer)
})

const kbReady = computed(() => data.value?.knowledge.status === 'ready')
const kbLabel = computed(() => {
  const status = data.value?.knowledge.status
  return status === 'ready' ? '运行正常' : status === 'empty' ? '暂无数据' : '不可用'
})
const kbHeadline = computed(() => {
  const status = data.value?.knowledge.status
  return status === 'ready' ? '索引可正常检索' : status === 'empty' ? '等待导入法律数据' : '知识库需要检查'
})
const kbDot = computed(() =>
  kbReady.value ? 'ok' : data.value?.knowledge.status === 'empty' ? 'warn' : 'danger',
)
</script>

<template>
  <div class="page-container dash page-stack">
    <div v-if="loading" class="panel dashboard-loading">
      <el-skeleton :rows="7" animated />
    </div>

    <div v-else-if="error" class="panel">
      <el-result icon="error" title="工作台加载失败" :sub-title="error">
        <template #extra>
          <el-button type="primary" @click="load">重试</el-button>
        </template>
      </el-result>
    </div>

    <template v-else-if="data">
      <section class="dashboard-intro">
        <div class="intro-copy">
          <div class="eyebrow">Workspace Overview</div>
          <h1>{{ greeting }}</h1>
          <p>从合同风险排查到法律依据检索，集中处理今天的法律工作。</p>
        </div>
        <div class="intro-actions">
          <el-button @click="router.push('/consultation')">
            <el-icon><ChatDotRound /></el-icon>
            发起咨询
          </el-button>
          <el-button type="primary" @click="router.push('/review')">
            <el-icon><Plus /></el-icon>
            新建合同审查
          </el-button>
        </div>
      </section>

      <section class="dashboard-stats" aria-label="工作区统计">
        <article class="stat-card">
          <div class="stat-top">
            <span>累计审查合同</span>
            <span class="stat-icon"><el-icon><Document /></el-icon></span>
          </div>
          <strong class="stat-value tnum">{{ data.review_count }}</strong>
          <span class="stat-foot">全部合同审查记录</span>
        </article>
        <article class="stat-card">
          <div class="stat-top">
            <span>待复核高风险</span>
            <span class="stat-icon is-danger"><el-icon><Warning /></el-icon></span>
          </div>
          <strong class="stat-value tnum" :class="{ 'is-danger': data.high_risk_count > 0 }">
            {{ data.high_risk_count }}
          </strong>
          <span class="stat-foot">整体风险为高的合同</span>
        </article>
        <article class="stat-card">
          <div class="stat-top">
            <span>法律咨询会话</span>
            <span class="stat-icon"><el-icon><ChatDotRound /></el-icon></span>
          </div>
          <strong class="stat-value tnum">{{ allSessions.length }}</strong>
          <span class="stat-foot">已发送消息的咨询会话</span>
        </article>
        <article class="stat-card">
          <div class="stat-top">
            <span>收录法律条文</span>
            <span class="stat-icon"><el-icon><Collection /></el-icon></span>
          </div>
          <strong class="stat-value tnum">{{ data.knowledge.article_count }}</strong>
          <span class="stat-foot">{{ data.knowledge.law_count }} 部法律 · {{ kbLabel }}</span>
        </article>
      </section>

      <div class="dashboard-grid">
        <section class="panel quick-start-panel">
          <div class="panel-header">
            <h2 class="section-title">快速开始</h2>
            <span class="panel-caption">选择一项法律工作</span>
          </div>
          <div class="quick-grid">
            <button class="quick-card" type="button" @click="router.push('/review')">
              <span class="quick-icon"><el-icon><Document /></el-icon></span>
              <span class="quick-content">
                <strong>合同风险审查</strong>
                <span>上传合同，定位风险条款，获得修改建议与对应法律依据。</span>
              </span>
              <span class="quick-action">开始审查 <el-icon><ArrowRight /></el-icon></span>
            </button>
            <button class="quick-card" type="button" @click="router.push('/consultation')">
              <span class="quick-icon"><el-icon><ChatDotRound /></el-icon></span>
              <span class="quick-content">
                <strong>法律知识咨询</strong>
                <span>结合法律知识库分析问题，检索相关条文并展示引用来源。</span>
              </span>
              <span class="quick-action">提出问题 <el-icon><ArrowRight /></el-icon></span>
            </button>
          </div>
        </section>

        <section class="panel dashboard-kb-panel">
          <div class="panel-header">
            <h2 class="section-title">法律知识库</h2>
            <button class="status-tag" :class="kbDot" @click="router.push('/knowledge')">
              {{ kbLabel }}
            </button>
          </div>
          <div class="kb-overview">
            <span class="kb-status-mark" :class="kbDot">
              <el-icon><component :is="kbReady ? 'CircleCheckFilled' : 'WarningFilled'" /></el-icon>
            </span>
            <div class="kb-overview-copy">
              <strong>{{ kbHeadline }}</strong>
              <p>{{ data.knowledge.message }}</p>
            </div>
          </div>
          <div class="kb-key-values">
            <div><span>法律文件</span><strong>{{ data.knowledge.law_count }} 部</strong></div>
            <div><span>条文总量</span><strong>{{ data.knowledge.article_count }} 条</strong></div>
            <div><span>检索引擎</span><strong>ChromaDB</strong></div>
          </div>
        </section>
      </div>

      <div class="dashboard-grid dashboard-bottom-grid">
        <section class="panel recent-panel">
          <div class="panel-header">
            <div class="section-heading">
              <h2 class="section-title">工作记录</h2>
              <span class="panel-caption">共 {{ workRecords.length }} 条</span>
            </div>
            <el-button text type="primary" @click="router.push('/history')">
              全部记录 <el-icon><ArrowRight /></el-icon>
            </el-button>
          </div>
          <EmptyState
            v-if="!workRecords.length"
            icon="DocumentAdd"
            title="还没有工作记录"
            description="完成合同审查或发起法律咨询后，记录会自动按时间出现在这里。"
            compact
          >
            <el-button type="primary" size="small" @click="router.push('/review')">开始审查</el-button>
          </EmptyState>
          <div v-else class="work-timeline">
            <button
              v-for="record in workRecords"
              :key="`${record.kind}-${record.id}`"
              type="button"
              class="work-item"
              @click="openRecord(record)"
            >
              <span class="work-dot" :class="`is-${record.kind}`" />
              <span class="work-main">
                <span class="work-title">{{ record.title }}</span>
                <span class="work-meta">
                  <span class="work-kind">{{ record.kind === 'review' ? '合同审查' : '法律咨询' }}</span>
                  <template v-if="record.kind === 'review'">
                    <span v-if="record.contractType">{{ CONTRACT_TYPE_LABEL[record.contractType] }}</span>
                    <RiskBadge v-if="record.risk" :level="record.risk" />
                  </template>
                  <template v-else>
                    <span>{{ record.messageCount }} 条消息</span>
                  </template>
                  <span class="work-time">{{ formatTime(record.time) }}</span>
                </span>
              </span>
              <el-icon class="work-arrow"><ArrowRight /></el-icon>
            </button>
          </div>
        </section>

        <section class="panel risk-summary-panel">
          <div class="panel-header">
            <h2 class="section-title">审查风险分布</h2>
            <span class="panel-caption">共 {{ allReviews.length }} 份合同</span>
          </div>
          <div class="risk-summary">
            <div v-for="item in riskSummary" :key="item.level" class="risk-summary-row">
              <span>{{ item.label }}</span>
              <div
                class="risk-track"
                role="progressbar"
                :aria-label="`${item.label}合同占比`"
                :aria-valuenow="riskPercent(item.count)"
                aria-valuemin="0"
                aria-valuemax="100"
              >
                <i :class="`is-${item.level}`" :style="{ width: `${riskPercent(item.count)}%` }" />
              </div>
              <strong class="tnum">{{ item.count }}</strong>
            </div>
          </div>
          <p class="risk-note">按每份合同的整体风险等级统计；具体条款风险请进入审查详情复核。</p>
        </section>
      </div>

      <div class="dashboard-footnote">所有统计均来自当前工作区真实记录，审查与咨询结果仍需人工复核。</div>
    </template>
  </div>
</template>