<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { consultationsApi, settingsApi } from '../api'
import { streamConsultation } from '../api/stream'
import type {
  ConsultationSessionDetail,
  ConsultationSessionSummary,
  ConsultationStreamEvent,
  TraceEvent,
} from '../types'
import { formatTime } from '../utils/format'
import { renderMarkdown } from '../utils/markdown'
import AgentTrace from '../components/AgentTrace.vue'
import ConsultationAnswer from '../components/ConsultationAnswer.vue'

import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/consultation.css'

const route = useRoute()
const router = useRouter()

const sessions = ref<ConsultationSessionSummary[]>([])
const activeId = ref('')
const detail = ref<ConsultationSessionDetail | null>(null)
const isDraft = ref(false)
const ragEnabled = ref(true)
const input = ref('')
const pendingQuestion = ref('')
const sending = ref(false)
const loadingDetail = ref(false)
const chatBody = ref<HTMLElement | null>(null)
const modelLabel = ref('')
const modelIsMock = ref(false)

const liveTrace = ref<TraceEvent[]>([])
const liveAnswer = ref('')

const failedQuestion = ref('')
const lastError = ref('')

let controller: AbortController | null = null

const quickPrompts = [
  '买方逾期付款，卖方可以主张什么？',
  '劳动合同试用期最长可以约定多久？',
  '租赁合同中押金条款需要注意什么？',
]

function notifyHistoryRefresh() {
  window.dispatchEvent(new Event('la:history-refresh'))
}

function beginDraft() {
  isDraft.value = true
  activeId.value = ''
  detail.value = null
  loadingDetail.value = false
  failedQuestion.value = ''
  lastError.value = ''
  pendingQuestion.value = ''
  liveTrace.value = []
  liveAnswer.value = ''
}

function handleNewConsultation() {
  if (sending.value) return
  beginDraft()
  input.value = ''
  if (route.query.session || route.query.new) {
    router.replace({ path: '/consultation' })
  }
}

async function loadSessions() {
  try {
    const loaded = await consultationsApi.list()
    sessions.value = loaded.filter((session) => session.message_count > 0)
  } catch {}
}

async function fetchSession(id: string): Promise<ConsultationSessionDetail | null> {
  if (!id) return null
  try {
    return await consultationsApi.get(id)
  } catch {
    return null
  }
}

async function selectSession(id: string) {
  isDraft.value = false
  activeId.value = id
  loadingDetail.value = true
  failedQuestion.value = ''
  lastError.value = ''
  pendingQuestion.value = ''
  liveTrace.value = []
  liveAnswer.value = ''
  try {
    const loaded = await consultationsApi.get(id)
    detail.value = loaded
    ragEnabled.value = loaded.rag_enabled
    scrollToBottom()
  } catch {
    detail.value = null
  } finally {
    loadingDetail.value = false
  }
}

async function recordSession(id: string) {
  await loadSessions()
  await router.replace({ path: '/consultation', query: { session: id } })
  notifyHistoryRefresh()
}

async function toggleRag(val: boolean) {
  if (!activeId.value) return
  try {
    await consultationsApi.update(activeId.value, { rag_enabled: val })
  } catch {
    ragEnabled.value = !val
  }
}

function scrollToBottom() {
  nextTick(() => {
    if (chatBody.value) chatBody.value.scrollTop = chatBody.value.scrollHeight
  })
}

function pushTrace(partial: Partial<TraceEvent> & Pick<TraceEvent, 'type'>) {
  const last = liveTrace.value[liveTrace.value.length - 1]
  if (partial.type === 'thinking' && last?.type === 'thinking') {
    last.text += partial.text ?? ''
    liveTrace.value = [...liveTrace.value]
    return
  }
  liveTrace.value = [
    ...liveTrace.value,
    {
      type: partial.type,
      title: partial.title ?? '',
      text: partial.text ?? '',
      tool_name: partial.tool_name ?? '',
      arguments: partial.arguments ?? {},
      citations: partial.citations ?? [],
      ok: partial.ok ?? true,
      elapsed_ms: partial.elapsed_ms ?? 0,
    },
  ]
}

function applyStreamEvent(event: ConsultationStreamEvent) {
  switch (event.type) {
    case 'thinking':
      if (event.text) pushTrace({ type: 'thinking', title: '思考', text: event.text })
      break
    case 'tool_call':
      pushTrace({
        type: 'tool_call',
        title: `调用 ${event.tool_name}`,
        tool_name: event.tool_name,
        arguments: event.arguments,
      })
      break
    case 'tool_result':
      pushTrace({
        type: 'tool_result',
        title: `${event.tool_name} 结果`,
        tool_name: event.tool_name,
        text: event.summary,
        citations: event.citations || [],
        ok: event.ok,
        elapsed_ms: event.elapsed_ms,
      })
      break
    case 'delta':
      liveAnswer.value += event.text
      break
    default:
      break
  }

}

async function send(text?: string) {
  const question = (text ?? input.value).trim()
  if (!question || sending.value) return

  sending.value = true
  failedQuestion.value = ''
  lastError.value = ''
  input.value = ''
  pendingQuestion.value = question
  liveTrace.value = []
  liveAnswer.value = ''
  let streamErrorMessage = ''
  let sessionId = activeId.value
  let created = false
  let askCompleted = false
  controller = new AbortController()

  try {
    if (!sessionId) {
      const session = await consultationsApi.create(undefined, ragEnabled.value)
      sessionId = session.id
      created = true
      activeId.value = sessionId
      isDraft.value = false
    }

    await streamConsultation(
      sessionId,
      { question, rag_enabled: ragEnabled.value },
      (event) => {
        if (event.type === 'error') {
          streamErrorMessage = event.message || '回答生成失败'
          return
        }
        applyStreamEvent(event)
      },
      controller.signal,
    )
    if (streamErrorMessage) throw new Error(streamErrorMessage)

    askCompleted = true
    const loaded = await fetchSession(sessionId)
    if (loaded) detail.value = loaded
    await recordSession(sessionId)
  } catch (error) {
    if ((error as Error).name === 'AbortError') return
    lastError.value = (error as Error).message
    failedQuestion.value = question
    const loaded = await fetchSession(sessionId)
    if (loaded?.messages.length) {
      detail.value = loaded
      if (sessionId) await recordSession(sessionId)
    } else if (created && sessionId && !askCompleted) {
      try {
        await consultationsApi.remove(sessionId)
      } catch {}
      beginDraft()
      await router.replace({ path: '/consultation', query: { new: String(Date.now()) } })
    } else if (sessionId && askCompleted) {
      await recordSession(sessionId)
    }
  } finally {
    controller = null
    sending.value = false
    pendingQuestion.value = ''
    liveTrace.value = []
    liveAnswer.value = ''
    scrollToBottom()
  }
}

async function retrySend() {
  const question = failedQuestion.value
  if (!question || sending.value) return
  await send(question)
}

function usePrompt(prompt: string) {
  input.value = prompt
}

watch(
  () => detail.value?.messages.length,
  () => scrollToBottom(),
)

watch([liveAnswer, () => liveTrace.value.length], () => scrollToBottom())

async function syncSessionList() {
  await loadSessions()
  if (!activeId.value || sessions.value.some((session) => session.id === activeId.value)) return
  const targetId = sessions.value[0]?.id
  if (!targetId) {
    beginDraft()
    await router.replace({ path: '/consultation' })
    return
  }
  await selectSession(targetId)
  await router.replace({ path: '/consultation', query: { session: targetId } })
}

async function applyRouteState() {
  if (typeof route.query.new === 'string') {
    beginDraft()
    return
  }

  const queryId = typeof route.query.session === 'string' ? route.query.session : ''
  if (!queryId) {
    beginDraft()
    return
  }
  if (queryId && !sessions.value.some((session) => session.id === queryId)) await loadSessions()
  if (!sessions.value.length) {
    beginDraft()
    if (queryId) await router.replace({ path: '/consultation' })
    return
  }

  const targetId = sessions.value.some((session) => session.id === queryId)
    ? queryId
    : sessions.value[0].id
  if (targetId !== activeId.value) await selectSession(targetId)
  if (queryId !== targetId) await router.replace({ path: '/consultation', query: { session: targetId } })
}

watch(() => `${route.query.session ?? ''}|${route.query.new ?? ''}`, applyRouteState)

onMounted(async () => {
  window.addEventListener('la:history-refresh', syncSessionList)
  window.addEventListener('la:new-consultation', handleNewConsultation)
  void loadModelState()
  await loadSessions()
  await applyRouteState()
})

async function loadModelState() {
  try {
    const s = await settingsApi.getModel()
    modelIsMock.value = s.llm_provider === 'mock'
    modelLabel.value = s.llm_provider === 'mock' ? '模拟模型服务' : `${s.llm_model} 已配置`
  } catch {
    modelLabel.value = ''
  }
}

onUnmounted(() => {
  window.removeEventListener('la:history-refresh', syncSessionList)
  window.removeEventListener('la:new-consultation', handleNewConsultation)
  controller?.abort()
})

const canSend = computed(() => input.value.trim().length > 0 && !sending.value)
const chatTitle = computed(() => {
  if (isDraft.value) return '新会话'
  const selected = sessions.value.find((session) => session.id === activeId.value)
  return selected?.title || detail.value?.title || '法律咨询'
})
</script>

<template>
  <div class="page-container consult-page">
    <section class="panel chat-panel">
      <header class="chat-head">
        <div class="chat-title-wrap">
          <h2 class="chat-title">{{ chatTitle }}</h2>
          <span v-if="loadingDetail" class="chat-sub is-loading">
            <el-icon class="is-loading"><Loading /></el-icon>
            正在打开会话…
          </span>
          <span v-else class="chat-sub">可多轮检索法律知识库，思考与工具调用过程实时可见</span>
        </div>
        <div class="chat-head-actions">

          <label class="rag-toggle">
            <span class="rag-toggle-label">知识库</span>
            <el-switch v-model="ragEnabled" :disabled="sending" @change="toggleRag" />
          </label>
        </div>
      </header>


      <div ref="chatBody" class="chat-body">
        <div v-if="!loadingDetail && !sending && !lastError && (!activeId || !detail?.messages.length)" class="chat-empty">
          <EmptyState
            icon="ChatLineRound"
            title="今天想了解什么法律问题？"
            description="从下方输入问题，或选择一个常见问题；发送第一条消息后才会创建历史会话。"
          />
          <div class="quick-prompts">

            <button v-for="prompt in quickPrompts" :key="prompt" class="quick-prompt" @click="usePrompt(prompt)">
              {{ prompt }}
            </button>
          </div>
        </div>

        <template v-else>
          <div
            v-for="message in detail?.messages || []"
            :key="message.id"
            class="msg-row"
            :class="message.role === 'user' ? 'user' : 'assistant'"
          >
            <div v-if="message.role === 'assistant'" class="avatar ai">AI</div>
            <div v-if="message.role === 'user'" class="user-bubble">{{ message.content }}</div>
            <div v-else class="assistant-card">
              <AgentTrace v-if="message.trace && message.trace.length" :events="message.trace" />
              <ConsultationAnswer v-if="message.structure" :message="message" />
              <div v-else class="markdown-body" v-html="renderMarkdown(message.content)"></div>
              <div class="msg-time">{{ formatTime(message.created_at) }}</div>
            </div>
            <div v-if="message.role === 'user'" class="avatar user">我</div>
          </div>

          <div v-if="pendingQuestion" class="msg-row user">
            <div class="user-bubble">{{ pendingQuestion }}</div>
            <div class="avatar user">我</div>
          </div>

          <div v-if="sending" class="msg-row assistant">
            <div class="avatar ai">AI</div>
            <div class="assistant-card">
              <AgentTrace v-if="liveTrace.length" :events="liveTrace" running />
              <div
                v-if="liveAnswer"
                class="markdown-body live-answer"
                v-html="renderMarkdown(liveAnswer)"
              ></div>
              <div v-else class="thinking-card">
                <span class="dot" /><span class="dot" /><span class="dot" />
                <span class="text-tertiary">正在理解问题并检索法律条文…</span>
              </div>
            </div>
          </div>

          <div v-if="lastError" class="chat-error">
            <el-icon><WarningFilled /></el-icon>
            <div class="chat-error-main">
              <b>回答生成失败</b>
              <p>{{ lastError }}</p>
            </div>
            <el-button size="small" :loading="sending" @click="retrySend">重试</el-button>
          </div>
        </template>
      </div>

      <footer class="chat-input">
        <div class="chat-input-inner">
          <el-input
            v-model="input"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 6 }"
            resize="none"
            placeholder="请输入你的法律问题，例如：买方逾期付款，卖方可以主张什么？"
            :disabled="sending"
            @keydown.enter.exact.prevent="send()"
          />
          <div class="chat-input-bar">
            <div class="input-hints">
              <span class="chip">Enter 发送 · Shift + Enter 换行</span>
              <span class="rag-hint">
                <span class="status-dot" :class="ragEnabled ? 'ok' : ''" />
                知识库{{ ragEnabled ? '已开启' : '已关闭' }}
              </span>
              <span v-if="modelLabel" class="model-chip" :class="{ 'is-mock': modelIsMock }">
                <span class="dot" />
                <span class="chip-label">{{ modelLabel }}</span>
              </span>
            </div>
            <el-button type="primary" :loading="sending" :disabled="!canSend" @click="send()">
              <el-icon><Promotion /></el-icon>发送
            </el-button>
          </div>
        </div>
        <p class="chat-footnote">回答仅为辅助意见，须结合原始材料及现行有效法律人工复核。</p>
      </footer>
    </section>
  </div>
</template>