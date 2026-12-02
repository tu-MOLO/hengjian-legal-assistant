<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { consultationsApi, settingsApi } from '../api'
import { streamConsultation } from '../api/stream'
import type {
  ConsultationMessage,
  ConsultationSessionDetail,
  ConsultationSessionSummary,
  ConsultationStreamEvent,
  ModelProfile,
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
const webSearchEnabled = ref(false)
const searchConfigured = ref(false)
const input = ref('')
const pendingQuestion = ref('')
const sending = ref(false)
const loadingDetail = ref(false)
const chatBody = ref<HTMLElement | null>(null)
const switcherEl = ref<HTMLElement | null>(null)
const switcherOpen = ref(false)
const switchingId = ref('')
const profiles = ref<ModelProfile[]>([])
const activeProfileId = ref('')
const modelLabel = ref('')
const providerLabels = ref<Record<string, string>>({})

const activeProfile = computed(() => profiles.value.find((p) => p.id === activeProfileId.value))
const modelIsMock = computed(() => activeProfile.value?.llm_provider === 'mock')

const liveTrace = ref<TraceEvent[]>([])
const liveAnswer = ref('')
const regeneratingId = ref('')
const inputRef = ref<{ focus: () => void } | null>(null)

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
  // 新建草稿时按当前联网配置决定默认值，避免残留上一个会话的开关状态。
  webSearchEnabled.value = searchConfigured.value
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
    webSearchEnabled.value = loaded.web_search_enabled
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

async function toggleWebSearch(val: boolean) {
  if (!activeId.value) return
  try {
    await consultationsApi.update(activeId.value, { web_search_enabled: val })
  } catch {
    webSearchEnabled.value = !val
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
      sources: partial.sources ?? [],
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
        sources: event.sources || [],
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
  await runAsk(question, false)
}

async function runAsk(question: string, regenerate: boolean) {
  sending.value = true
  failedQuestion.value = ''
  lastError.value = ''
  input.value = ''
  pendingQuestion.value = regenerate ? '' : question
  liveTrace.value = []
  liveAnswer.value = ''
  let streamErrorMessage = ''
  let sessionId = activeId.value
  let created = false
  let askCompleted = false
  controller = new AbortController()

  try {
    if (!sessionId) {
      const session = await consultationsApi.create(
        undefined,
        ragEnabled.value,
        webSearchEnabled.value,
      )
      sessionId = session.id
      created = true
      activeId.value = sessionId
      isDraft.value = false
    }

    await streamConsultation(
      sessionId,
      {
        question,
        rag_enabled: ragEnabled.value,
        web_search_enabled: webSearchEnabled.value,
        regenerate,
      },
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

/** 重新生成期间隐藏被替换的旧回答，避免与流式内容并存。 */
const visibleMessages = computed(() =>
  (detail.value?.messages || []).filter((m) => m.id !== regeneratingId.value),
)

function isLastMessage(id: string): boolean {
  const list = visibleMessages.value
  return list.length > 0 && list[list.length - 1].id === id
}

/** 撤销只针对最新一轮提问，避免删除中间的历史对话。 */
function isLastUserMessage(id: string): boolean {
  const list = visibleMessages.value
  for (let i = list.length - 1; i >= 0; i -= 1) {
    if (list[i].role === 'user') return list[i].id === id
  }
  return false
}

async function copyText(text: string) {
  const content = (text || '').trim()
  if (!content) return
  try {
    await navigator.clipboard.writeText(content)
    ElMessage.success('已复制')
  } catch {
    const area = document.createElement('textarea')
    area.value = content
    area.setAttribute('readonly', '')
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    try {
      document.execCommand('copy')
      ElMessage.success('已复制')
    } catch {
      ElMessage.warning('当前环境不支持自动复制，请手动选择文本')
    }
    document.body.removeChild(area)
  }
}

async function regenerate(message: ConsultationMessage) {
  if (sending.value || !message.id) return
  const list = detail.value?.messages || []
  const index = list.findIndex((m) => m.id === message.id)
  if (index < 0) return
  const question = [...list.slice(0, index)].reverse().find((m) => m.role === 'user')?.content
  if (!question) {
    ElMessage.warning('未找到对应的提问，无法重新生成')
    return
  }
  regeneratingId.value = message.id
  try {
    await runAsk(question, true)
  } finally {
    regeneratingId.value = ''
  }
}

async function undoMessage(message: ConsultationMessage) {
  if (sending.value) return
  const sessionId = activeId.value
  if (!sessionId) return
  try {
    await consultationsApi.undoLastTurn(sessionId)
  } catch {
    ElMessage.error('撤销失败，请稍后重试')
    return
  }
  input.value = message.content
  pendingQuestion.value = ''
  lastError.value = ''
  failedQuestion.value = ''
  const loaded = await fetchSession(sessionId)
  if (loaded && loaded.messages.length) {
    detail.value = loaded
  } else {
    beginDraft()
    await router.replace({ path: '/consultation', query: { new: String(Date.now()) } })
  }
  notifyHistoryRefresh()
  await nextTick()
  inputRef.value?.focus()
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
    profiles.value = s.profiles || []
    activeProfileId.value = s.active_profile_id
    providerLabels.value = Object.fromEntries((s.provider_presets || []).map((p) => [p.key, p.label]))
    const current = profiles.value.find((p) => p.id === activeProfileId.value)
    modelLabel.value = current?.name || s.llm_model || '未配置模型'
    const searchProfile = (s.web_search_profiles || []).find((p) => p.is_active)
    const searchPreset = (s.web_search_presets || []).find((p) => p.key === searchProfile?.provider_preset)
    searchConfigured.value = Boolean(searchProfile?.web_search_base_url)
      && (!searchPreset?.require_key || Boolean(searchProfile?.api_key_configured))
    // 草稿态还没落库，配置加载后同步默认值；已打开会话保留它自己的开关。
    if (isDraft.value || !activeId.value) {
      webSearchEnabled.value = searchConfigured.value
    }
    window.dispatchEvent(new Event('la:model-changed'))
  } catch {
    modelLabel.value = ''
  }
}

async function switchModel(profile: ModelProfile) {
  switcherOpen.value = false
  if (profile.is_active || switchingId.value || sending.value) return
  switchingId.value = profile.id
  try {
    await settingsApi.activateModel(profile.id)
    ElMessage.success(`已切换为「${profile.name}」`)
    await loadModelState()
  } catch {
    /* */
  } finally {
    switchingId.value = ''
  }
}

function openModelManager() {
  switcherOpen.value = false
  void router.push('/settings')
}

function handleOutsideClick(event: MouseEvent) {
  if (!switcherOpen.value) return
  if (switcherEl.value?.contains(event.target as Node)) return
  switcherOpen.value = false
}

function handleEscape(event: KeyboardEvent) {
  if (event.key === 'Escape') switcherOpen.value = false
}

onMounted(() => {
  document.addEventListener('click', handleOutsideClick)
  document.addEventListener('keydown', handleEscape)
})

onUnmounted(() => {
  document.removeEventListener('click', handleOutsideClick)
  document.removeEventListener('keydown', handleEscape)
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

          <el-popover
            placement="bottom-end"
            :width="290"
            trigger="click"
            popper-class="tool-manager-popper"
          >
            <template #reference>
              <button class="tool-manager-btn" type="button">
                <el-icon><Setting /></el-icon>
                <span>工具管理</span>
                <el-icon class="tool-manager-caret"><ArrowDown /></el-icon>
              </button>
            </template>
            <div class="tool-manager">
              <div class="tool-manager-head">
                <strong>工具管理</strong>
                <span>按当前会话生效</span>
              </div>
              <label class="tool-row">
                <span class="tool-row-text">
                  <b>知识库检索</b>
                  <small>检索现行有效法律条文</small>
                </span>
                <el-switch v-model="ragEnabled" :disabled="sending" @change="toggleRag" />
              </label>
              <label class="tool-row">
                <span class="tool-row-text">
                  <b>联网检索</b>
                  <small>核实法规时效与最新发布</small>
                </span>
                <el-switch v-model="webSearchEnabled" :disabled="sending" @change="toggleWebSearch" />
              </label>
              <p v-if="!searchConfigured" class="tool-manager-tip">
                尚未配置联网搜索服务，请先在设置页添加。
              </p>
            </div>
          </el-popover>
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
            v-for="message in visibleMessages"
            :key="message.id"
            class="msg-row"
            :class="message.role === 'user' ? 'user' : 'assistant'"
          >
            <div v-if="message.role === 'assistant'" class="avatar ai">AI</div>
            <div v-if="message.role === 'user'" class="user-block">
              <div class="user-bubble">{{ message.content }}</div>
              <div class="msg-meta user-meta">
                <span class="msg-time">{{ formatTime(message.created_at) }}</span>
                <button class="msg-act" title="复制" @click="copyText(message.content)">
                  <el-icon><CopyDocument /></el-icon>
                </button>
                <button
                  v-if="isLastUserMessage(message.id) && !sending"
                  class="msg-act"
                  title="撤销，把问题放回输入框"
                  @click="undoMessage(message)"
                >
                  <el-icon><RefreshLeft /></el-icon>
                </button>
              </div>
            </div>
            <div v-else class="assistant-card">
              <AgentTrace v-if="message.trace && message.trace.length" :events="message.trace" />
              <ConsultationAnswer v-if="message.structure" :message="message" />
              <div v-else class="markdown-body" v-html="renderMarkdown(message.content)"></div>
              <div class="msg-meta">
                <div class="msg-acts">
                  <button class="msg-act" title="复制" @click="copyText(message.content)">
                    <el-icon><CopyDocument /></el-icon>
                  </button>
                  <button
                    v-if="isLastMessage(message.id) && !sending"
                    class="msg-act"
                    title="重新生成"
                    @click="regenerate(message)"
                  >
                    <el-icon><RefreshRight /></el-icon>
                  </button>
                </div>
                <div class="msg-meta-right">
                  <span v-if="message.model" class="msg-model">{{ message.model }}</span>
                  <span class="msg-time">{{ formatTime(message.created_at) }}</span>
                </div>
              </div>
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
            ref="inputRef"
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
              <span v-if="searchConfigured" class="rag-hint">
                <span class="status-dot" :class="webSearchEnabled ? 'ok' : ''" />
                联网{{ webSearchEnabled ? '已开启' : '已关闭' }}
              </span>
            </div>
            <div class="input-right">
              <div ref="switcherEl" class="model-switcher">
                <button
                  class="model-switcher-btn"
                  type="button"
                  :disabled="sending"
                  :title="`当前模型：${modelLabel}`"
                  @click.stop="switcherOpen = !switcherOpen"
                >
                  <span class="model-switcher-dot" :class="{ 'is-mock': modelIsMock }" />
                  <span class="model-switcher-label">{{ modelLabel || '未配置模型' }}</span>
                  <el-icon class="model-switcher-caret"><ArrowDown /></el-icon>
                </button>
                <div v-if="switcherOpen" class="model-menu" @click.stop>
                  <div class="model-menu-head">
                    <strong>切换模型</strong>
                    <span>共 {{ profiles.length }} 份配置</span>
                  </div>
                  <button
                    v-for="profile in profiles"
                    :key="profile.id"
                    class="model-menu-item"
                    :class="{ 'is-active': profile.is_active }"
                    type="button"
                    :disabled="!!switchingId"
                    @click="switchModel(profile)"
                  >
                    <span class="model-menu-check">
                      <el-icon v-if="profile.is_active"><Check /></el-icon>
                    </span>
                    <span class="model-menu-text">
                      <strong>{{ profile.name }}</strong>
                      <small>{{ profile.llm_model }} · {{ providerLabels[profile.provider_preset] || (profile.llm_provider === 'mock' ? '模拟模型' : 'OpenAI 兼容') }}</small>
                    </span>
                  </button>
                  <div class="model-menu-foot">
                    <button type="button" @click="openModelManager">
                      <el-icon><Setting /></el-icon>模型管理
                    </button>
                  </div>
                </div>
              </div>
              <el-button type="primary" :loading="sending" :disabled="!canSend" @click="send()">
                <el-icon><Promotion /></el-icon>发送
              </el-button>
            </div>
          </div>
        </div>
        <p class="chat-footnote">回答仅为辅助意见，须结合原始材料及现行有效法律人工复核。</p>
      </footer>
    </section>
  </div>
</template>