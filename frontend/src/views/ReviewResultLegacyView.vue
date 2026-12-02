<script setup lang="ts">
/**
 * 旧版审查结果页（单页滚动列表）。
 * 保留为灰度回滚入口：工作台出现问题时可直接切回此页面，数据仍来自同一接口。
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { contractsApi } from '../api'
import type { ContractReviewResponse, RiskLevel } from '../types'
import { contractTypeLabel, RISK_LEVEL_LABEL, STANCE_LABEL, STATUS_LABEL } from '../types'
import { formatTime } from '../utils/format'
import DisclaimerBar from '../components/DisclaimerBar.vue'
import RiskBadge from '../components/RiskBadge.vue'
import CitationList from '../components/CitationList.vue'
import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/review-result.css'

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const switching = ref(false)
const error = ref('')
const review = ref<ContractReviewResponse | null>(null)
let requestSeq = 0

const allLevels: RiskLevel[] = ['high', 'medium', 'low', 'info']
const levelFilter = ref<RiskLevel[]>(['high', 'medium', 'low', 'info'])
const typeFilter = ref('')

const drawerVisible = ref(false)
const activeClause = ref<number | null>(null)

function resetViewState() {
  levelFilter.value = [...allLevels]
  typeFilter.value = ''
  drawerVisible.value = false
  activeClause.value = null
}

async function load() {
  const targetId = String(route.params.id)
  const seq = ++requestSeq
  if (review.value) switching.value = true
  else loading.value = true
  error.value = ''
  try {
    const data = await contractsApi.get(targetId)
    if (seq !== requestSeq) return
    review.value = data
    resetViewState()
    if (data.status !== 'succeeded') {
      error.value = data.error_message || '该审查未成功完成'
    }
  } catch (e) {
    if (seq !== requestSeq) return
    review.value = null
    error.value = (e as Error).message
  } finally {
    if (seq === requestSeq) {
      loading.value = false
      switching.value = false
    }
  }
}
onMounted(load)

watch(
  () => route.params.id,
  (id, prev) => {
    if (!id || id === prev) return
    drawerVisible.value = false
    load()
  },
)

const levelCounts = computed<Record<RiskLevel, number>>(() => {
  const counts: Record<RiskLevel, number> = { high: 0, medium: 0, low: 0, info: 0 }
  for (const r of review.value?.risks || []) counts[r.risk_level]++
  return counts
})

const typeOptions = computed(() => {
  const set = new Set<string>()
  for (const r of review.value?.risks || []) set.add(r.risk_type)
  return Array.from(set)
})

const filteredRisks = computed(() =>
  (review.value?.risks || []).filter(
    (r) => levelFilter.value.includes(r.risk_level) && (!typeFilter.value || r.risk_type === typeFilter.value),
  ),
)

const riskClauseIndices = computed(() => {
  const set = new Set<number>()
  for (const r of review.value?.risks || []) {
    if (r.clause_index !== null) set.add(r.clause_index)
  }
  return set
})

function openOriginal(index: number | null) {
  if (index === null) return
  activeClause.value = index
  drawerVisible.value = true
}

watch(drawerVisible, async (open) => {
  if (!open) return
  await nextTick()
  setTimeout(() => {
    const el = document.querySelector('.clause-line.active')
    el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, 120)
})

async function exportDocx() {
  if (!review.value) return
  try {
    await contractsApi.download(review.value.id, review.value.title, 'report')
    ElMessage.success('导出成功')
  } catch {
    /* 全局提示 */
  }
}
</script>

<template>
  <div class="page-container result-page page-stack">
    <div v-if="loading" class="panel">
      <el-skeleton :rows="6" animated />
    </div>

    <div v-else-if="error && !review" class="panel">
      <el-result icon="error" title="无法打开审查结果" :sub-title="error">
        <template #extra>
          <el-button @click="router.push('/history')">返回历史记录</el-button>
          <el-button type="primary" @click="load">重试</el-button>
        </template>
      </el-result>
    </div>

    <div v-else-if="review && review.status !== 'succeeded'" class="panel">
      <el-result icon="warning" title="该审查未成功完成" :sub-title="error">
        <template #extra>
          <el-button @click="router.push('/history')">返回历史记录</el-button>
          <el-button type="primary" @click="router.push('/review')">重新审查</el-button>
        </template>
      </el-result>
    </div>

    <template v-else-if="review">
      <DisclaimerBar />

      <section class="panel result-header">
        <div class="header-main">
          <div class="header-title-row">
            <h1 class="header-title">{{ review.title }}</h1>
            <RiskBadge :level="review.overall_risk_level" />
            <span class="chip">{{ STATUS_LABEL[review.status] }}</span>
            <span class="chip chip-legacy">旧版视图</span>
            <span v-if="switching" class="chip chip-loading">
              <el-icon class="is-loading"><Loading /></el-icon>正在载入
            </span>
          </div>
          <div class="header-meta">
            <span class="chip">{{
              contractTypeLabel(review.contract_type, review.custom_contract_type)
            }}</span>
            <span class="chip">{{ STANCE_LABEL[review.stance] }}</span>
            <span class="chip">模型：{{ review.model_name || '—' }}</span>
            <span class="chip">{{ formatTime(review.created_at) }}</span>
            <span class="chip" :class="{ 'chip-warn': review.rag_enabled && !review.rag_supported }">
              {{
                review.rag_enabled
                  ? review.rag_supported
                    ? '已结合法律知识库'
                    : '已启用但未检索到依据'
                  : '未启用法律知识库'
              }}
            </span>
          </div>
        </div>
        <div class="header-actions">
          <el-button type="primary" @click="router.push(`/review/${review.id}`)">
            <el-icon><Grid /></el-icon>返回工作台
          </el-button>
          <el-button @click="exportDocx">
            <el-icon><Download /></el-icon>导出 DOCX
          </el-button>
        </div>
      </section>

      <section class="panel overview-panel">
        <div class="overview-main">
          <div class="eyebrow">审查结论</div>
          <p class="summary-text">{{ review.overall_summary || '（无摘要）' }}</p>
        </div>
        <div class="overview-stats">
          <div v-for="lv in allLevels" :key="lv" class="ov-stat">
            <span class="ov-count tnum" :class="`ov-${lv}`">{{ levelCounts[lv] }}</span>
            <span class="ov-label">{{ RISK_LEVEL_LABEL[lv] }}风险</span>
          </div>
        </div>
      </section>

      <section class="panel risk-toolbar-panel">
        <div class="risk-toolbar">
          <div class="risk-toolbar-left">
            <h3 class="section-title" style="margin: 0">
              <el-icon><Warning /></el-icon>风险明细
              <span class="risk-total">{{ filteredRisks.length }} / {{ review.risks.length }}</span>
            </h3>
          </div>
          <div class="risk-toolbar-right">
            <el-checkbox-group v-model="levelFilter" size="small">
              <el-checkbox-button v-for="lv in allLevels" :key="lv" :value="lv">
                {{ RISK_LEVEL_LABEL[lv] }}（{{ levelCounts[lv] }}）
              </el-checkbox-button>
            </el-checkbox-group>
            <el-select
              v-model="typeFilter"
              size="small"
              clearable
              placeholder="全部风险类型"
              style="width: 168px"
            >
              <el-option v-for="t in typeOptions" :key="t" :label="t" :value="t" />
            </el-select>
          </div>
        </div>
      </section>

      <section class="panel risk-panel">
        <EmptyState
          v-if="!review.risks.length"
          icon="CircleCheck"
          title="未识别到明显风险点"
          description="仍建议由律师结合交易背景与现行法律人工复核。"
        />
        <EmptyState
          v-else-if="!filteredRisks.length"
          icon="Filter"
          title="当前筛选下没有风险项"
          description="调整上方风险等级或类型筛选以查看其他结果。"
          compact
        />

        <div v-else class="risk-list">
          <article
            v-for="(r, i) in filteredRisks"
            :key="r.id"
            class="risk-item"
            :class="`risk-item-${r.risk_level}`"
          >
            <header class="risk-head">
              <span class="risk-index">{{ String(i + 1).padStart(2, '0') }}</span>
              <RiskBadge :level="r.risk_level" />
              <span class="risk-type">{{ r.risk_type }}</span>
              <span v-if="r.clause_location" class="risk-loc">
                <el-icon><Position /></el-icon>{{ r.clause_location }}
              </span>
              <el-button
                v-if="r.clause_index !== null"
                text
                type="primary"
                size="small"
                class="locate-btn"
                @click="openOriginal(r.clause_index)"
              >
                <el-icon><Aim /></el-icon>定位原文
              </el-button>
            </header>

            <blockquote v-if="r.original_text" class="risk-original">
              <span class="quote-label">原文片段</span>
              <span class="quote-text">{{ r.original_text }}</span>
            </blockquote>

            <div class="risk-desc-block">
              <div class="risk-field-label">风险说明</div>
              <p class="risk-desc">{{ r.description }}</p>
            </div>

            <div class="risk-advice-block">
              <div class="risk-field-label">修改建议</div>
              <p class="risk-advice">{{ r.suggestion }}</p>
            </div>

            <el-collapse class="risk-detail">
              <el-collapse-item v-if="r.suggested_clause" name="clause">
                <template #title>
                  <span class="detail-title">
                    <el-icon><EditPen /></el-icon>建议条款示例
                  </span>
                </template>
                <div class="suggested-box">{{ r.suggested_clause }}</div>
              </el-collapse-item>
              <el-collapse-item name="basis">
                <template #title>
                  <span class="detail-title">
                    <el-icon><Reading /></el-icon>法律依据
                    <span
                      class="basis-tag"
                      :class="r.basis_status === 'verified' ? 'is-ok' : 'is-pending'"
                    >
                      {{ r.basis_status === 'verified' ? '知识库检索' : '待人工核验' }}
                    </span>
                  </span>
                </template>
                <CitationList :citations="r.legal_basis" />
              </el-collapse-item>
            </el-collapse>
          </article>
        </div>
      </section>

      <section class="panel">
        <div class="panel-header">
          <h3 class="section-title"><el-icon><List /></el-icon>缺失条款提示</h3>
          <span class="chip">{{ review.missing_clauses.length }} 项</span>
        </div>
        <EmptyState
          v-if="!review.missing_clauses.length"
          icon="CircleCheck"
          title="未发现重要条款缺失"
          compact
        />
        <ul v-else class="missing-list">
          <li v-for="(m, i) in review.missing_clauses" :key="i" class="missing-item">
            <RiskBadge :level="m.importance" />
            <div class="missing-main">
              <span class="missing-type">{{ m.clause_type }}</span>
              <span class="missing-note">{{ m.note }}</span>
            </div>
          </li>
        </ul>
      </section>

      <el-drawer
        v-model="drawerVisible"
        title="合同原文（风险条款已标记）"
        size="min(560px, 92vw)"
        class="clause-drawer"
      >
        <div class="clause-list">
          <div
            v-for="c in review.clauses"
            :key="c.index"
            class="clause-line"
            :class="{ active: c.index === activeClause, flagged: riskClauseIndices.has(c.index) }"
          >
            <div class="clause-idx">
              <span>第 {{ c.index }} 段</span>
              <span v-if="riskClauseIndices.has(c.index)" class="clause-flag">风险条款</span>
            </div>
            <div class="clause-text">{{ c.text }}</div>
          </div>
        </div>
      </el-drawer>
    </template>
  </div>
</template>
