<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { contractsApi } from '../api'
import type { ChangeStatus, ContractReviewResponse, ExportKind, RiskLevel } from '../types'
import {
  CHANGE_STATUS_LABEL,
  contractTypeLabel,
  RISK_LEVEL_LABEL,
  STANCE_LABEL,
} from '../types'
import { useWorkbench } from '../composables/useWorkbench'
import ContractDocumentPane from '../components/review/ContractDocumentPane.vue'
import ChangeDetailPanel from '../components/review/ChangeDetailPanel.vue'
import RiskBadge from '../components/RiskBadge.vue'
import DisclaimerBar from '../components/DisclaimerBar.vue'
import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/workbench.css'

const route = useRoute()
const router = useRouter()
const reviewId = computed(() => String(route.params.id || ''))

const review = ref<ContractReviewResponse | null>(null)
const pageLoading = ref(true)
const metaError = ref('')
const expandedId = ref('')
const riskListEl = ref<HTMLElement | null>(null)
let requestSeq = 0
let suppressScroll = false

const wb = useWorkbench(() => reviewId.value)

const allLevels: RiskLevel[] = ['high', 'medium', 'low', 'info']
const allStatuses: ChangeStatus[] = ['pending', 'accepted', 'rejected', 'ignored']
const modeOptions = [
  { value: 'revision', label: '修订对比', hint: '未处理显示删除线与新增，已采纳显示修改后文本' },
  { value: 'original', label: '原始文本', hint: '只看合同原文，不显示任何处理结果' },
] as const

const pendingCount = computed(() => wb.stats.value.pending)

/** 同一锚点上的多条批注聚合成一处显示，避免同一句话被重复画出多套修订标记。 */
const anchorGroups = computed(() => {
  const map: Record<string, number> = {}
  for (const c of wb.changes.value) {
    if (c.anchor_status === 'failed' || !c.anchor_id) continue
    map[c.anchor_id] = (map[c.anchor_id] || 0) + 1
  }
  return map
})
const lowRiskPending = computed(() =>
  wb.changes.value
    .filter((c) => c.risk_level === 'low' && c.status === 'pending' && c.patchable)
    .map((c) => c.change_id),
)

async function load() {
  const id = reviewId.value
  if (!id) return
  const seq = ++requestSeq
  pageLoading.value = true
  metaError.value = ''
  review.value = null
  try {
    const data = await contractsApi.get(id)
    if (seq !== requestSeq) return
    review.value = data
    if (data.status !== 'succeeded') {
      metaError.value = data.error_message || '该审查未成功完成'
      return
    }
    await wb.load()
  } catch (e) {
    if (seq !== requestSeq) return
    metaError.value = (e as Error).message
  } finally {
    if (seq === requestSeq) pageLoading.value = false
  }
}

onMounted(() => {
  load()
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

watch(
  () => route.params.id,
  (id, prev) => {
    if (!id || id === prev) return
    expandedId.value = ''
    load()
  },
)

// 左侧定位：选中变更后滚动到可视区域（正文内点击已可见，不再滚动）
watch(
  () => wb.activeId.value,
  async (id) => {
    if (!id || suppressScroll) return
    await nextTick()
    document.getElementById(`chg-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  },
)

// 右侧定位：同步滚动列表项
watch(
  () => wb.activeId.value,
  async (id) => {
    if (!id) return
    await nextTick()
    const el = riskListEl.value?.querySelector(`[data-cid="${id}"]`)
    el?.scrollIntoView({ block: 'nearest' })
  },
)

function locate(id: string) {
  const change = wb.changeMap.value[id]
  wb.selectChange(id)
  if (change?.anchor_status === 'failed') {
    ElMessage.warning('原文已变化，请手动定位')
  }
}

/** 正文内点击：只同步选中，不触发滚动，避免批注浮层错位 */
function pickFromDoc(id: string) {
  suppressScroll = true
  wb.selectChange(id)
  nextTick(() => {
    suppressScroll = false
  })
}

function openDetail(id: string) {
  wb.selectChange(id)
  expandedId.value = expandedId.value === id ? '' : id
}

/** 再次点击同一处理状态时回到未处理，便于快速反悔。 */
function toggleStatus(id: string, status: ChangeStatus) {
  const change = wb.changeMap.value[id]
  if (!change) return
  if (change.status === status) {
    wb.setStatus([id], 'pending', '取消处理')
    ElMessage.info('已取消处理，恢复为待处理')
    return
  }
  wb.setStatus([id], status, CHANGE_STATUS_LABEL[status])
}

function accept(id: string, revised?: string) {
  const change = wb.changeMap.value[id]
  if (!change) return
  if (revised !== undefined && revised !== change.revised_text) {
    wb.saveRevised(id, revised, 'accepted')
    return
  }
  const alreadyAccepted = change.status === 'accepted'
  toggleStatus(id, 'accepted')
  if (!alreadyAccepted && !change.patchable) {
    ElMessage.info('该条无可自动补丁，已标记为采纳；可在详情中补充修改文本后再导出')
  }
}

function reject(id: string) {
  toggleStatus(id, 'rejected')
}

function ignore(id: string) {
  toggleStatus(id, 'ignored')
}

function addComment(id: string, text: string) {
  wb.addComment(id, text)
}

async function batchApply(status: ChangeStatus) {
  const ids = [...wb.selectedIds.value]
  if (!ids.length) {
    ElMessage.warning('请先勾选需要处理的风险项')
    return
  }
  if (status === 'accepted') {
    const high = ids.filter((id) => wb.changeMap.value[id]?.risk_level === 'high')
    if (high.length) {
      try {
        await ElMessageBox.confirm(
          `选中项含 ${high.length} 条高风险变更，批量采纳将直接应用修改文本。是否继续？`,
          '高风险二次确认',
          { type: 'warning', confirmButtonText: '确认采纳' },
        )
      } catch {
        return
      }
    }
  }
  await wb.setStatus(ids, status, `批量${CHANGE_STATUS_LABEL[status]}`)
  wb.clearSelection()
}

async function acceptLowRisk() {
  if (!lowRiskPending.value.length) {
    ElMessage.info('没有待处理的低风险建议')
    return
  }
  try {
    await ElMessageBox.confirm(
      `将采纳 ${lowRiskPending.value.length} 条低风险建议，可随时撤销。`,
      '一键采纳低风险',
      { type: 'info', confirmButtonText: '采纳' },
    )
  } catch {
    return
  }
  await wb.setStatus(lowRiskPending.value, 'accepted', '一键采纳低风险')
}

async function doExport(kind: ExportKind) {
  const pending = pendingCount.value
  if (pending > 0) {
    try {
      await ElMessageBox.confirm(
        `当前还有 ${pending} 条风险未处理，导出内容将按现有处理状态生成。是否继续？`,
        '导出提示',
        { type: 'warning', confirmButtonText: '继续导出' },
      )
    } catch {
      return
    }
  }
  await wb.exportAs(kind, review.value?.title || '合同')
}

function step(delta: number) {
  const list = wb.filtered.value
  if (!list.length) return
  const idx = list.findIndex((c) => c.change_id === wb.activeId.value)
  const next = idx < 0 ? 0 : Math.min(list.length - 1, Math.max(0, idx + delta))
  wb.selectChange(list[next].change_id)
}

function onKeydown(e: KeyboardEvent) {
  const target = e.target as HTMLElement | null
  if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) {
    return
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
    e.preventDefault()
    e.shiftKey ? wb.redo() : wb.undo()
    return
  }
  const id = wb.activeId.value
  if (!id) return
  if (e.key === 'j' || e.key === 'ArrowDown') {
    e.preventDefault()
    step(1)
  } else if (e.key === 'k' || e.key === 'ArrowUp') {
    e.preventDefault()
    step(-1)
  } else if (e.key === 'a') {
    e.preventDefault()
    accept(id)
  } else if (e.key === 'r') {
    e.preventDefault()
    reject(id)
  } else if (e.key === 'i') {
    e.preventDefault()
    ignore(id)
  } else if (e.key === 'Enter') {
    e.preventDefault()
    openDetail(id)
  }
}

const progressText = computed(() => {
  const done = wb.stats.value.total - wb.stats.value.pending
  return `${done} / ${wb.stats.value.total}`
})
</script>

<template>
  <div class="page-container wb-page">
    <div v-if="pageLoading" class="panel">
      <el-skeleton :rows="6" animated />
    </div>

    <div v-else-if="metaError && !review" class="panel">
      <el-result icon="error" title="无法打开审查结果" :sub-title="metaError">
        <template #extra>
          <el-button @click="router.push('/review')">返回合同审查</el-button>
          <el-button type="primary" @click="load">重试</el-button>
        </template>
      </el-result>
    </div>

    <div v-else-if="review && review.status !== 'succeeded'" class="panel">
      <el-result icon="warning" title="该审查未成功完成" :sub-title="metaError">
        <template #extra>
          <el-button @click="router.push('/history')">返回历史记录</el-button>
          <el-button type="primary" @click="router.push('/review')">重新审查</el-button>
        </template>
      </el-result>
    </div>

    <div v-else-if="wb.error.value" class="panel">
      <el-result icon="error" title="工作台数据加载失败" :sub-title="wb.error.value">
        <template #extra>
          <el-button @click="router.push('/review')">返回合同审查</el-button>
          <el-button type="primary" @click="load">重试</el-button>
          <el-button @click="router.push(`/review/${reviewId}/legacy`)">旧版视图</el-button>
        </template>
      </el-result>
    </div>

    <template v-else-if="review">
      <header class="wb-topbar">
        <div class="wb-topbar-main">
          <div class="wb-title-row">
            <h1 class="wb-title">{{ review.title }}</h1>
            <RiskBadge :level="review.overall_risk_level" />
            <span class="chip">{{
              contractTypeLabel(review.contract_type, review.custom_contract_type)
            }}</span>
            <span class="chip">{{ STANCE_LABEL[review.stance] }}</span>
            <span v-if="wb.stats.value.anchor_failed" class="chip chip-warn">
              {{ wb.stats.value.anchor_failed }} 条待人工确认
            </span>
          </div>
          <p class="wb-summary">{{ review.overall_summary || '（无摘要）' }}</p>
          <el-alert
            v-if="review.warnings?.length"
            class="wb-parse-warning"
            type="warning"
            :closable="false"
            show-icon
            title="文档解析提示"
            :description="review.warnings.join('；')"
          />
        </div>

        <div class="wb-topbar-side">
          <div class="wb-stats">
            <div class="wb-stat"><b class="tnum">{{ progressText }}</b><span>已处理</span></div>
            <div class="wb-stat"><b class="tnum c-pending">{{ wb.stats.value.pending }}</b><span>待处理</span></div>
            <div class="wb-stat"><b class="tnum c-high">{{ wb.stats.value.high }}</b><span>高风险</span></div>
          </div>
          <div class="wb-topbar-actions">
            <el-button-group>
              <el-button size="small" :disabled="!wb.canUndo.value" title="撤销（Ctrl+Z）" @click="wb.undo()">
                <el-icon><RefreshLeft /></el-icon>
              </el-button>
              <el-button size="small" :disabled="!wb.canRedo.value" title="重做（Ctrl+Shift+Z）" @click="wb.redo()">
                <el-icon><RefreshRight /></el-icon>
              </el-button>
            </el-button-group>
            <el-dropdown trigger="click" @command="(cmd: string) => doExport(cmd as ExportKind)">
              <el-button type="primary" size="small">
                <el-icon><Download /></el-icon>导出
                <el-icon class="el-icon--right"><ArrowDown /></el-icon>
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="clean">clean 修改版</el-dropdown-item>
                  <el-dropdown-item command="tracked">修订痕迹版（Word 修订）</el-dropdown-item>
                  <el-dropdown-item command="report">审查报告</el-dropdown-item>
                  <el-dropdown-item command="markdown">审查报告（Markdown）</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-button size="small" @click="router.push(`/review/${reviewId}/legacy`)">旧版视图</el-button>
            <el-button size="small" text @click="router.push('/review')">重新审查</el-button>
          </div>
        </div>
      </header>

      <div class="wb-body">
        <section class="wb-pane wb-pane-doc">
          <div class="wb-pane-head wb-doc-head">
            <div class="wb-pane-title">
              <el-icon><Document /></el-icon>
              <strong>合同原文</strong>
              <span class="wb-pane-sub">{{ wb.blocks.value.length }} 段 · {{ wb.changes.value.length }} 条批注</span>
            </div>
            <div class="wb-mode-switch" role="group" aria-label="正文显示方式">
              <button
                v-for="m in modeOptions"
                :key="m.value"
                type="button"
                class="wb-mode-btn"
                :class="{ active: wb.mode.value === m.value }"
                :title="m.hint"
                @click="wb.mode.value = m.value"
              >
                {{ m.label }}
              </button>
            </div>
          </div>
          <div class="wb-pane-body">
            <ContractDocumentPane
              :blocks="wb.blocks.value"
              :by-block="wb.byBlock.value"
              :change-map="wb.changeMap.value"
              :mode="wb.mode.value"
              :active-id="wb.activeId.value"
              :failed-changes="wb.failedChanges.value"
              @select="locate"
              @pick="pickFromDoc"
            />
          </div>
        </section>

        <section class="wb-pane wb-pane-risk">
          <div class="wb-pane-head wb-risk-head">
            <div class="wb-pane-title">
              <el-icon><Warning /></el-icon>
              <strong>风险与批注</strong>
              <span class="wb-pane-sub">{{ wb.filtered.value.length }} / {{ wb.stats.value.total }}</span>
            </div>
            <div class="wb-risk-tools">
              <el-select v-model="wb.sortBy.value" size="small" style="width: 118px">
                <el-option label="按文档顺序" value="doc" />
                <el-option label="按风险等级" value="level" />
              </el-select>
            </div>
          </div>

          <div class="wb-filters">
            <div class="wb-filter-row">
              <span class="wb-filter-label">等级</span>
              <el-checkbox-group v-model="wb.levelFilter.value" size="small">
                <el-checkbox-button v-for="lv in allLevels" :key="lv" :value="lv">
                  {{ RISK_LEVEL_LABEL[lv] }} {{ wb.stats.value[lv] }}
                </el-checkbox-button>
              </el-checkbox-group>
            </div>
            <div class="wb-filter-row">
              <span class="wb-filter-label">状态</span>
              <el-checkbox-group v-model="wb.statusFilter.value" size="small">
                <el-checkbox-button v-for="st in allStatuses" :key="st" :value="st">
                  {{ CHANGE_STATUS_LABEL[st] }} {{ wb.stats.value[st] }}
                </el-checkbox-button>
              </el-checkbox-group>
            </div>
          </div>

          <div class="wb-batch">
            <el-checkbox
              :model-value="wb.selectedIds.value.length > 0 && wb.selectedIds.value.length === wb.filtered.value.length"
              :indeterminate="wb.selectedIds.value.length > 0 && wb.selectedIds.value.length < wb.filtered.value.length"
              @change="wb.selectedIds.value.length ? wb.clearSelection() : wb.selectAllFiltered()"
            >
              已选 {{ wb.selectedIds.value.length }}
            </el-checkbox>
            <div class="wb-batch-actions">
              <el-button size="small" :disabled="!wb.selectedIds.value.length" @click="batchApply('accepted')">批量采纳</el-button>
              <el-button size="small" :disabled="!wb.selectedIds.value.length" @click="batchApply('rejected')">批量拒绝</el-button>
              <el-button size="small" :disabled="!wb.selectedIds.value.length" @click="batchApply('ignored')">批量忽略</el-button>
              <el-button size="small" text type="primary" :disabled="!lowRiskPending.length" @click="acceptLowRisk">
                一键采纳低风险
              </el-button>
            </div>
          </div>

          <div ref="riskListEl" class="wb-risk-list">
            <EmptyState
              v-if="!wb.stats.value.total"
              icon="CircleCheck"
              title="未识别到明显风险点"
              description="仍建议结合交易背景与现行法律人工复核。"
            />
            <EmptyState
              v-else-if="!wb.filtered.value.length"
              icon="Filter"
              title="当前筛选下没有条目"
              description="调整等级或状态筛选查看其他结果。"
              compact
            />

            <article
              v-for="c in wb.filtered.value"
              :key="c.change_id"
              class="wb-risk-item"
              :class="[`lv-${c.risk_level}`, `st-${c.status}`, { active: c.change_id === wb.activeId.value }]"
              :data-cid="c.change_id"
              @click="locate(c.change_id)"
            >
              <div class="wb-risk-row">
                <el-checkbox
                  :model-value="wb.selectedIds.value.includes(c.change_id)"
                  @click.stop
                  @change="wb.toggleSelected(c.change_id)"
                />
                <RiskBadge :level="c.risk_level" />
                <span class="wb-risk-title">{{ c.risk_type || '风险提示' }}</span>
                <span class="wb-status" :class="`is-${c.status}`">{{ CHANGE_STATUS_LABEL[c.status] }}</span>
              </div>

              <div class="wb-risk-sub">
                <span v-if="c.clause" class="wb-risk-clause">{{ c.clause }}</span>
                <span v-if="c.anchor_status === 'failed'" class="wb-risk-flag is-fail">锚点失效</span>
                <span v-else-if="c.anchor_status === 'fuzzy'" class="wb-risk-flag is-fuzzy">近似定位</span>
                <span v-if="!c.patchable" class="wb-risk-flag">无自动补丁</span>
                <span v-if="(anchorGroups[c.anchor_id] || 0) > 1" class="wb-risk-flag">
                  同位置 {{ anchorGroups[c.anchor_id] }} 条
                </span>
              </div>

              <p class="wb-risk-excerpt">{{ c.original_text || c.reason }}</p>

              <div class="wb-risk-actions" @click.stop>
                <el-button size="small" text type="primary" @click="locate(c.change_id)">定位</el-button>
                <el-button
                  size="small"
                  :class="{ 'is-on': c.status === 'accepted' }"
                  :disabled="wb.busy.value"
                  :title="c.status === 'accepted' ? '再次点击取消处理' : '采纳建议'"
                  @click="accept(c.change_id)"
                >
                  {{ c.status === 'accepted' ? '已采纳' : '采纳' }}
                </el-button>
                <el-button
                  size="small"
                  :class="{ 'is-on': c.status === 'rejected' }"
                  :disabled="wb.busy.value"
                  :title="c.status === 'rejected' ? '再次点击取消处理' : '拒绝建议'"
                  @click="reject(c.change_id)"
                >
                  {{ c.status === 'rejected' ? '已拒绝' : '拒绝' }}
                </el-button>
                <el-button
                  size="small"
                  :class="{ 'is-on': c.status === 'ignored' }"
                  :disabled="wb.busy.value"
                  :title="c.status === 'ignored' ? '再次点击取消处理' : '本次忽略该建议'"
                  @click="ignore(c.change_id)"
                >
                  {{ c.status === 'ignored' ? '已忽略' : '忽略' }}
                </el-button>
                <el-button size="small" text @click="openDetail(c.change_id)">
                  {{ expandedId === c.change_id ? '收起' : '详情' }}
                </el-button>
              </div>

              <div v-if="expandedId === c.change_id" class="wb-risk-detail" @click.stop>
                <ChangeDetailPanel
                  :change="c"
                  :busy="wb.busy.value"
                  @accept="accept"
                  @save-revised="(id, text) => wb.saveRevised(id, text)"
                  @comment="addComment"
                />
              </div>
            </article>
          </div>

          <p class="wb-hint-bar">
            快捷键：J / K 切换，A 采纳，R 拒绝，I 忽略，Enter 详情，Ctrl+Z 撤销
          </p>
        </section>
      </div>

      <DisclaimerBar />
    </template>
  </div>
</template>
