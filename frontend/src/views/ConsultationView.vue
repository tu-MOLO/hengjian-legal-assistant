<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { consultationsApi } from '../api'
import type { ConsultationSessionDetail, ConsultationSessionSummary } from '../types'
import { formatTime } from '../utils/format'
import { renderMarkdown } from '../utils/markdown'
import CitationList from '../components/CitationList.vue'
import ConsultationAnswer from '../components/ConsultationAnswer.vue'
import DisclaimerBar from '../components/DisclaimerBar.vue'
import EmptyState from '../components/EmptyState.vue'
import '../styles/pages/consultation.css'

const route = useRoute()
const router = useRouter()

const sessions = ref<ConsultationSessionSummary[]>([])
const activeId = ref('')
const detail = ref<ConsultationSessionDetail | null>(null)
const ragEnabled = ref(true)
const input = ref('')
const sending = ref(false)
const loadingList = ref(false)
const loadingDetail = ref(false)
const chatBody = ref<HTMLElement | null>(null)

const failedQuestion = ref('')
const lastError = ref('')

const quickPrompts = [
  '买方逾期付款，卖方可以主张什么？',
  '劳动合同试用期最长可以约定多久？',
  '租赁合同中押金条款需要注意什么？',
]

async function loadSessions() {
  loadingList.value = true
  try {
    sessions.value = await consultationsApi.list()
  } catch {
    /* 全局提示 */
  } finally {
    loadingList.value = false
  }
}

async function selectSession(id: string) {
  activeId.value = id
  loadingDetail.value = true
  failedQuestion.value = ''
  lastError.value = ''
  try {
    const d = await consultationsApi.get(id)
    detail.value = d
    ragEnabled.value = d.rag_enabled
    scrollToBottom()
  } catch {
    detail.value = null
  } finally {
    loadingDetail.value = false
  }
}

async function newSession() {
  try {
    const s = await consultationsApi.create(undefined, ragEnabled.value)
    sessions.value.unshift(s)
    await selectSession(s.id)
  } catch {
    /* */
  }
}

async function clearAll() {
  try {
    await ElMessageBox.confirm('确定清空全部咨询会话吗？此操作不可恢复。', '清空会话', {
      type: 'warning',
      confirmButtonText: '确定清空',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await consultationsApi.clear()
    sessions.value = []
    detail.value = null
    activeId.value = ''
    failedQuestion.value = ''
    lastError.value = ''
    ElMessage.success('已清空全部会话')
  } catch {
    /* */
  }
}

async function removeSession(id: string, e: Event) {
  e.stopPropagation()
  try {
    await ElMessageBox.confirm('确定删除该会话吗？此操作不可恢复。', '删除会话', { type: 'warning' })
  } catch {
    return
  }
  try {
    await consultationsApi.remove(id)
    sessions.value = sessions.value.filter((s) => s.id !== id)
    if (activeId.value === id) {
      detail.value = null
      activeId.value = sessions.value[0]?.id || ''
      if (activeId.value) await selectSession(activeId.value)
    }
    ElMessage.success('已删除')
  } catch {
    /* */
  }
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

async function send(text?: string) {
  const question = (text ?? input.value).trim()
  if (!question || sending.value) return
  if (!activeId.value) {
    await newSession()
    if (!activeId.value) return
  }

  sending.value = true
  failedQuestion.value = ''
  lastError.value = ''
  input.value = ''
  try {
    await consultationsApi.ask(activeId.value, question, ragEnabled.value)
    const d = await consultationsApi.get(activeId.value)
    detail.value = d
    scrollToBottom()
    await loadSessions()
  } catch (e) {
    lastError.value = (e as Error).message
    failedQuestion.value = question
    try {
      detail.value = await consultationsApi.get(activeId.value)
    } catch {
      /* */
    }
    scrollToBottom()
  } finally {
    sending.value = false
  }
}

async function retrySend() {
  const q = failedQuestion.value
  if (!q || sending.value) return
  await send(q)
}

function usePrompt(p: string) {
  input.value = p
}

watch(
  () => detail.value?.messages.length,
  () => scrollToBottom(),
)

onMounted(async () => {
  await loadSessions()
  const q = route.query.session as string | undefined
  if (q && sessions.value.some((s) => s.id === q)) {
    await selectSession(q)
  } else if (sessions.value.length) {
    await selectSession(sessions.value[0].id)
  }
  if (q) router.replace({ path: '/consultation' })
})

const canSend = computed(() => input.value.trim().length > 0 && !sending.value)
</script>

<template>
  <div class="page-container consult-page">
    <div class="consult-grid">
      <aside class="panel session-panel">
        <div class="session-head">
          <span class="session-head-title">咨询会话</span>
          <el-button size="small" text type="danger" :disabled="!sessions.length" @click="clearAll">
            清空
          </el-button>
        </div>
        <el-button class="new-session-btn" type="primary" plain @click="newSession">
          <el-icon><Plus /></el-icon>新建会话
        </el-button>

        <div class="session-list" v-loading="loadingList">
          <EmptyState
            v-if="!sessions.length"
            icon="ChatDotRound"
            title="暂无会话"
            description="点击上方“新建会话”开始咨询。"
            compact
          />
          <div
            v-for="s in sessions"
            :key="s.id"
            class="session-item"
            :class="{ active: s.id === activeId }"
            tabindex="0"
            role="button"
            @click="selectSession(s.id)"
            @keydown.enter="selectSession(s.id)"
          >
            <div class="session-item-main">
              <div class="session-title">{{ s.title }}</div>
              <div class="session-sub">{{ s.message_count }} 条 · {{ formatTime(s.updated_at) }}</div>
            </div>
            <el-icon class="session-del" title="删除会话" @click="removeSession(s.id, $event)">
              <Delete />
            </el-icon>
          </div>
        </div>
      </aside>

      <section class="panel chat-panel">
        <header class="chat-head">
          <div class="chat-title-wrap">
            <h2 class="chat-title">{{ detail?.title || '法律咨询' }}</h2>
            <span class="chat-sub">结论 · 分析 · 法律依据 · 处理建议 · 补充信息 · 风险提示</span>
          </div>
          <label class="rag-toggle">
            <span class="rag-toggle-label">知识库</span>
            <el-switch v-model="ragEnabled" :disabled="!activeId || sending" @change="toggleRag" />
          </label>
        </header>

        <div class="chat-disclaimer">
          <DisclaimerBar text="回答仅为辅助意见，须结合原始材料及现行有效法律人工复核。" />
        </div>

        <div ref="chatBody" class="chat-body" v-loading="loadingDetail">
          <div v-if="!activeId" class="chat-empty">
            <EmptyState
              icon="ChatLineRound"
              title="开始一次法律咨询"
              description="选择一个会话，或新建会话后提问；可结合法律知识库获取可追溯依据。"
            >
              <el-button type="primary" @click="newSession">新建会话</el-button>
            </EmptyState>
            <div class="quick-prompts">
              <span class="quick-prompts-label">常见问题</span>
              <button v-for="p in quickPrompts" :key="p" class="quick-prompt" @click="usePrompt(p)">
                {{ p }}
              </button>
            </div>
          </div>

          <template v-else>
            <div
              v-for="m in detail?.messages || []"
              :key="m.id"
              class="msg-row"
              :class="m.role === 'user' ? 'user' : 'assistant'"
            >
              <div v-if="m.role === 'assistant'" class="avatar ai">AI</div>

              <div v-if="m.role === 'user'" class="user-bubble">{{ m.content }}</div>

              <div v-else class="assistant-card">
                <ConsultationAnswer v-if="m.structure" :message="m" />
                <div v-else class="markdown-body" v-html="renderMarkdown(m.content)"></div>
                <div class="msg-time">{{ formatTime(m.created_at) }}</div>
              </div>

              <div v-if="m.role === 'user'" class="avatar user">我</div>
            </div>

            <div v-if="sending" class="msg-row assistant">
              <div class="avatar ai">AI</div>
              <div class="thinking-card">
                <span class="dot" /><span class="dot" /><span class="dot" />
                <span class="text-tertiary">正在检索法律依据并生成回答…</span>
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
            </div>
            <el-button type="primary" :loading="sending" :disabled="!canSend" @click="send()">
              <el-icon><Promotion /></el-icon>发送
            </el-button>
          </div>
        </footer>
      </section>
    </div>
  </div>
</template>