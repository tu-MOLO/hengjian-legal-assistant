<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { ClauseSegment, ContractReviewResponse, RetrievedArticle } from '../types'
import { RISK_LEVEL_LABEL } from '../types'

interface WorkflowPhase {
  phase: string
  status: 'start' | 'done'
  title: string
  detail: string
}

interface WorkflowRetrieval {
  rag_enabled: boolean
  rag_supported: boolean
  message: string
  articles: RetrievedArticle[]
}

interface WorkflowState {
  running: boolean
  reviewId: string
  title: string
  ragEnabled: boolean
  clauses: ClauseSegment[]
  charCount: number
  phases: WorkflowPhase[]
  retrieval: WorkflowRetrieval | null
  output: string
  review: ContractReviewResponse | null
  error: string
  elapsed: number
}

const props = defineProps<{ state: WorkflowState }>()
const emit = defineEmits<{ (e: 'view'): void }>()

const CLAUSE_PREVIEW_LIMIT = 6
const ARTICLE_PREVIEW_LIMIT = 4

const visibleClauses = computed(() => props.state.clauses.slice(0, CLAUSE_PREVIEW_LIMIT))
const hiddenClauseCount = computed(() =>
  Math.max(0, props.state.clauses.length - CLAUSE_PREVIEW_LIMIT),
)

// 未启用知识库时不存在检索环节，过程栏不展示该步骤与检索结果。
const visiblePhases = computed(() =>
  props.state.ragEnabled
    ? props.state.phases
    : props.state.phases.filter((p) => p.phase !== 'retrieve'),
)

const articles = computed(() => props.state.retrieval?.articles ?? [])
const visibleArticles = computed(() => articles.value.slice(0, ARTICLE_PREVIEW_LIMIT))
const hiddenArticleCount = computed(() => Math.max(0, articles.value.length - ARTICLE_PREVIEW_LIMIT))

const statusLabel = computed(() => {
  if (props.state.running) return '正在审查'
  if (props.state.review) return '审查完成'
  return '审查未能完成'
})

const riskLabel = computed(() =>
  props.state.review ? RISK_LEVEL_LABEL[props.state.review.overall_risk_level] : '',
)

const outputRef = ref<HTMLElement | null>(null)

watch(
  () => props.state.output,
  async () => {
    await nextTick()
    const el = outputRef.value
    if (el) el.scrollTop = el.scrollHeight
  },
)

function clauseText(clause: ClauseSegment): string {
  const text = (clause.text || '').trim()
  return text.length > 90 ? `${text.slice(0, 90)}…` : text
}

function articleText(article: RetrievedArticle): string {
  const text = (article.text || '').trim()
  return text.length > 120 ? `${text.slice(0, 120)}…` : text
}

function scoreText(score: number | null | undefined): string {
  return typeof score === 'number' ? score.toFixed(2) : ''
}
</script>

<template>
  <section class="panel workflow-panel">
    <header class="workflow-head">
      <div class="workflow-head-copy">
        <h3 class="workflow-title">
          <el-icon v-if="state.running" class="is-loading"><Loading /></el-icon>
          <el-icon v-else-if="state.review"><CircleCheckFilled /></el-icon>
          <el-icon v-else><WarningFilled /></el-icon>
          {{ statusLabel }}
        </h3>
        <p class="workflow-sub">{{ state.title || '合同审查' }}</p>
      </div>
      <span class="workflow-elapsed tnum">已用时 {{ state.elapsed }} 秒</span>
    </header>

    <ol v-if="visiblePhases.length" class="workflow-steps">
      <li
        v-for="p in visiblePhases"
        :key="p.phase"
        class="workflow-step"
        :class="{ done: p.status === 'done', active: p.status === 'start' && state.running }"
      >
        <el-icon class="workflow-step-icon" :class="{ 'is-loading': p.status === 'start' && state.running }">
          <component
            :is="p.status === 'done' ? 'CircleCheckFilled' : state.running ? 'Loading' : 'Clock'"
          />
        </el-icon>
        <div class="workflow-step-copy">
          <span class="workflow-step-name">{{ p.title }}</span>
          <span v-if="p.detail" class="workflow-step-detail">{{ p.detail }}</span>
        </div>
      </li>
    </ol>

    <div v-if="state.clauses.length" class="workflow-block">
      <div class="workflow-block-head">
        <span>条款预览</span>
        <span>{{ state.clauses.length }} 项 · {{ state.charCount }} 字符</span>
      </div>
      <ul class="workflow-clauses">
        <li v-for="clause in visibleClauses" :key="clause.index" class="workflow-clause">
          <span class="workflow-clause-no">{{ clause.index }}</span>
          <span class="workflow-clause-text">{{ clauseText(clause) }}</span>
        </li>
      </ul>
      <p v-if="hiddenClauseCount" class="workflow-more">
        另有 {{ hiddenClauseCount }} 条条款，可在完整报告中查看
      </p>
    </div>

    <div v-if="state.ragEnabled && state.retrieval" class="workflow-block">
      <div class="workflow-block-head">
        <span>检索法律依据</span>
        <span v-if="articles.length">{{ articles.length }} 条</span>
      </div>
      <p v-if="state.retrieval.message" class="workflow-note">{{ state.retrieval.message }}</p>
      <template v-else-if="articles.length">
        <ul class="workflow-articles">
          <li v-for="(article, i) in visibleArticles" :key="`${article.law_name}-${article.article_no}-${i}`" class="workflow-article">
            <div class="workflow-article-head">
              <span class="workflow-article-law">{{ article.law_name }} {{ article.article_no }}</span>
              <span v-if="scoreText(article.score)" class="workflow-article-score">
                {{ scoreText(article.score) }}
              </span>
            </div>
            <p class="workflow-article-text">{{ articleText(article) }}</p>
          </li>
        </ul>
        <p v-if="hiddenArticleCount" class="workflow-more">另有 {{ hiddenArticleCount }} 条依据</p>
      </template>
      <p v-else class="workflow-note">未检索到可用法律条文</p>
    </div>

    <div v-if="state.output" class="workflow-block">
      <div class="workflow-block-head">
        <span>模型输出</span>
        <span>{{ state.output.length }} 字符</span>
      </div>
      <pre ref="outputRef" class="workflow-output">{{ state.output }}</pre>
    </div>

    <div v-if="state.review" class="workflow-done">
      <div class="workflow-done-meta">
        <span class="workflow-risk" :class="`risk-${state.review.overall_risk_level}`">
          整体风险 {{ riskLabel }}
        </span>
        <span class="workflow-figure"><b>{{ state.review.risks.length }}</b> 项风险</span>
        <span class="workflow-figure"><b>{{ state.review.missing_clauses.length }}</b> 项缺失条款</span>
      </div>
      <el-button type="primary" @click="emit('view')">
        <el-icon><Document /></el-icon>查看完整报告
      </el-button>
    </div>

    <div v-else-if="state.error" class="workflow-fail">
      <el-icon><WarningFilled /></el-icon>
      <div class="workflow-fail-copy">
        <div class="workflow-fail-title">审查未能完成</div>
        <p class="workflow-fail-msg">{{ state.error }}</p>
      </div>
    </div>
  </section>
</template>