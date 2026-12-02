<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import type { UploadFile } from 'element-plus'
import { contractsApi, type ReviewPayload } from '../api'
import { streamReview } from '../api/stream'
import type {
  ClauseSegment,
  ContractParseResult,
  ContractReviewResponse,
  ContractType,
  RetrievedArticle,
  ReviewStreamEvent,
  SampleContract,
  Stance,
} from '../types'
import DisclaimerBar from '../components/DisclaimerBar.vue'
import EmptyState from '../components/EmptyState.vue'
import ReviewWorkflow from '../components/ReviewWorkflow.vue'
import '../styles/pages/contract-review.css'

const route = useRoute()
const router = useRouter()

const mode = ref<'upload' | 'paste' | 'sample'>('upload')
const contractType = ref<ContractType>('sales')
const customContractType = ref('')
const typeDetected = ref(false)
const stance = ref<Stance>('neutral')
const ragEnabled = ref(true)

const uploadedText = ref('')
const uploadName = ref('')
const parsePreview = ref<ContractParseResult | null>(null)
const parsing = ref(false)

const OCR_HINT_EXTS = new Set([
  '.pdf',
  '.png',
  '.jpg',
  '.jpeg',
  '.bmp',
  '.tif',
  '.tiff',
  '.webp',
])
const parsingHint = computed(() => {
  const name = uploadName.value.toLowerCase()
  const dot = name.lastIndexOf('.')
  const ext = dot >= 0 ? name.slice(dot) : ''
  return OCR_HINT_EXTS.has(ext)
    ? '正在解析文件…（扫描件/图片需本地 OCR，可能需要数十秒）'
    : '正在解析文件…'
})

const pasteText = ref('')
const samples = ref<SampleContract[]>([])
const sampleId = ref('')

const submitting = ref(false)
let timer: number | undefined
let controller: AbortController | null = null

type ReviewPhaseName = 'parse' | 'retrieve' | 'generate' | 'finalize'

interface WorkflowPhase {
  phase: ReviewPhaseName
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

function createWorkflow(): WorkflowState {
  return {
    running: false,
    reviewId: '',
    title: '',
    ragEnabled: true,
    clauses: [],
    charCount: 0,
    phases: [{ phase: 'parse', status: 'start', title: '解析合同条款', detail: '' }],
    retrieval: null,
    output: '',
    review: null,
    error: '',
    elapsed: 0,
  }
}

const workflow = reactive<WorkflowState>(createWorkflow())

function resetWorkflow() {
  Object.assign(workflow, createWorkflow())
}

type TypeOption = { value: ContractType; label: string; desc: string }

const typeOptions: TypeOption[] = [
  { value: 'sales', label: '买卖合同', desc: '货物买卖、采购' },
  { value: 'lease', label: '租赁合同', desc: '房屋、设备租赁' },
  { value: 'service', label: '服务合同', desc: '服务外包、成果交付' },
  { value: 'labor', label: '劳动合同', desc: '用工与劳动关系' },
  { value: 'construction', label: '建设工程合同', desc: '施工、工程承包' },
  { value: 'technology', label: '技术合同', desc: '技术开发与转让' },
  { value: 'ip', label: '知识产权合同', desc: '专利、著作权许可' },
  { value: 'transport', label: '运输合同', desc: '货运与承运' },
  { value: 'investment', label: '投资借贷合同', desc: '出资、借款、融资租赁' },
  { value: 'guarantee', label: '担保合同', desc: '保证、抵押、质押' },
  { value: 'other', label: '自定义类型…', desc: '如保密协议、合作协议等' },
]

const commonOptions = typeOptions.filter((o) =>
  ['sales', 'lease', 'service', 'labor'].includes(o.value),
)
const moreOptions = typeOptions.filter(
  (o) => !['sales', 'lease', 'service', 'labor', 'other'].includes(o.value),
)

const stanceOptions: { value: Stance; label: string; desc: string }[] = [
  { value: 'neutral', label: '中立审查', desc: '平衡识别双方风险' },
  { value: 'party_a', label: '甲方立场', desc: '侧重甲方权益保护' },
  { value: 'party_b', label: '乙方立场', desc: '侧重乙方权益保护' },
]

const reviewDimensions = [
  '合同主体',
  '价款与支付',
  '交付验收',
  '期限',
  '解除终止',
  '违约责任',
  '保密',
  '争议解决',
]

async function loadSamples() {
  try {
    samples.value = await contractsApi.samples()
  } catch {
    /* 全局错误提示 */
  }
}
onMounted(loadSamples)

async function applyDetectedType(text: string) {
  if (!text.trim()) return
  // 用户手动选了自定义类型并填了名字，尊重手动选择，不再自动覆盖。
  if (contractType.value === 'other' && customContractType.value.trim() && !typeDetected.value) {
    return
  }
  try {
    const detected = await contractsApi.detectType(text)
    if (detected.contract_type) {
      contractType.value = detected.contract_type
      if (detected.contract_type === 'other' && detected.suggested_name) {
        customContractType.value = detected.suggested_name
      }
      typeDetected.value = true
    } else {
      typeDetected.value = false
    }
  } catch {
    // 识别失败不影响用户手动选择。
    typeDetected.value = false
  }
}

async function onFileChange(file: UploadFile) {
  const raw = file.raw
  if (!raw) return
  parsing.value = true
  uploadedText.value = ''
  parsePreview.value = null
  uploadName.value = raw.name
  try {
    const result = await contractsApi.parseFile(raw)
    uploadedText.value = result.raw_text
    parsePreview.value = result
    void applyDetectedType(result.raw_text)
    ElMessage.success('文件解析成功')
  } catch {
    uploadName.value = ''
  } finally {
    parsing.value = false
  }
}

function selectSample(id: string) {
  const target = samples.value.find((s) => s.id === id)
  if (!target) return
  sampleId.value = id
  contractType.value = target.contract_type
}

const pasteLength = computed(() => pasteText.value.trim().length)

let detectTimer: number | undefined
watch(pasteText, (value) => {
  if (detectTimer !== undefined) window.clearTimeout(detectTimer)
  detectTimer = window.setTimeout(() => {
    if (mode.value === 'paste') void applyDetectedType(value)
  }, 700)
})
onBeforeUnmount(() => {
  if (detectTimer !== undefined) window.clearTimeout(detectTimer)
})

const canSubmit = computed(() => {
  if (submitting.value) return false
  if (mode.value === 'upload') return !!uploadedText.value
  if (mode.value === 'paste') return pasteLength.value > 10
  return !!sampleId.value
})

function startTimer() {
  stopTimer()
  workflow.elapsed = 0
  timer = window.setInterval(() => {
    workflow.elapsed += 1
  }, 1000)
}

function stopTimer() {
  if (timer !== undefined) {
    window.clearInterval(timer)
    timer = undefined
  }
}

onBeforeUnmount(() => {
  stopTimer()
  controller?.abort()
})

function resetForNewEntry() {
  if (submitting.value) return
  mode.value = 'upload'
  contractType.value = 'sales'
  customContractType.value = ''
  typeDetected.value = false
  stance.value = 'neutral'
  ragEnabled.value = true
  uploadedText.value = ''
  uploadName.value = ''
  parsePreview.value = null
  pasteText.value = ''
  sampleId.value = ''
  resetWorkflow()
}

watch(
  () => route.query.new,
  (value, previous) => {
    if (value && value !== previous) resetForNewEntry()
  },
)

function upsertPhase(phase: ReviewPhaseName, status: 'start' | 'done', title: string, detail: string) {
  const existing = workflow.phases.find((item) => item.phase === phase)
  if (existing) {
    existing.status = status
    if (title) existing.title = title
    existing.detail = detail
    return
  }
  workflow.phases.push({ phase, status, title, detail })
}

function onReviewEvent(event: ReviewStreamEvent) {
  switch (event.type) {
    case 'start':
      workflow.reviewId = event.review_id
      workflow.title = event.title
      break
    case 'clauses':
      workflow.clauses = event.clauses
      workflow.charCount = event.char_count
      upsertPhase('parse', 'done', '解析合同条款', `${event.clauses.length} 个条款 · ${event.char_count} 字符`)
      break
    case 'phase':
      upsertPhase(event.phase, event.status, event.title, event.detail)
      break
    case 'retrieval':
      workflow.retrieval = {
        rag_enabled: event.rag_enabled,
        rag_supported: event.rag_supported,
        message: event.message,
        articles: event.articles,
      }
      break
    case 'delta':
      workflow.output += event.text
      break
    case 'result':
      workflow.review = event.review
      workflow.reviewId = event.review.id
      workflow.running = false
      ElMessage.success('审查完成')
      break
    case 'error':
      workflow.error = event.message
      workflow.running = false
      ElMessage.error(event.message)
      break
  }
}

function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError'
}

function openReport() {
  if (workflow.review) router.push(`/review/${workflow.review.id}`)
}

async function submit() {
  if (!canSubmit.value) {
    ElMessage.warning('请先提供合同内容')
    return
  }
  const payload: ReviewPayload = {
    contract_type: contractType.value,
    custom_contract_type:
      contractType.value === 'other' && customContractType.value.trim()
        ? customContractType.value.trim()
        : undefined,
    stance: stance.value,
    rag_enabled: ragEnabled.value,
  }
  if (mode.value === 'sample') {
    payload.sample_id = sampleId.value
  } else if (mode.value === 'upload') {
    payload.raw_text = uploadedText.value
    payload.source_type = 'upload'
    payload.title = uploadName.value || '合同审查'
    payload.warnings = parsePreview.value?.warnings ?? []
  } else {
    payload.raw_text = pasteText.value
    payload.source_type = 'paste'
    payload.title = '粘贴合同'
  }

  resetWorkflow()
  workflow.ragEnabled = ragEnabled.value
  workflow.running = true
  submitting.value = true
  startTimer()
  controller = new AbortController()
  try {
    await streamReview(payload, onReviewEvent, controller.signal)
  } catch (error) {
    if (!isAbortError(error)) {
      const message = error instanceof Error ? error.message : '审查请求失败'
      if (!workflow.error) workflow.error = message
      workflow.running = false
      ElMessage.error(message)
    }
  } finally {
    stopTimer()
    workflow.running = false
    submitting.value = false
    controller = null
    if (workflow.reviewId) window.dispatchEvent(new Event('la:history-refresh'))
  }
}
</script>

<template>
  <div class="page-container review-entry page-stack">
    <div class="entry-grid">
      <div class="entry-main page-stack">
        <section class="panel">
          <div class="step-head">
            <span class="step-no">1</span>
            <div class="step-copy">
              <h3 class="step-title">提供合同内容</h3>
              <p class="step-desc">上传文件、粘贴文本或直接使用内置示例合同</p>
            </div>
          </div>

          <el-radio-group v-model="mode" class="mode-switch" :disabled="submitting">
            <el-radio-button value="upload">上传文件</el-radio-button>
            <el-radio-button value="paste">粘贴文本</el-radio-button>
            <el-radio-button value="sample">示例合同</el-radio-button>
          </el-radio-group>

          <div v-if="mode === 'upload'" class="mode-body">
            <el-upload
              drag
              :auto-upload="false"
              :show-file-list="false"
              :disabled="submitting || parsing"
              accept=".docx,.pdf,.txt,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp"
              :on-change="onFileChange"
            >
              <el-icon class="upload-icon"><UploadFilled /></el-icon>
              <div class="el-upload__text">将文件拖到此处，或<em>点击选择文件</em></div>
              <template #tip>
                <div class="upload-tip">
                  支持 DOCX、TXT、PDF（含扫描件自动 OCR）及图片（PNG/JPG/BMP/TIFF/WEBP），单个文件不超过 10MB。
                </div>
              </template>
            </el-upload>

            <div v-if="parsing" class="file-summary is-loading">
              <el-icon class="is-loading"><Loading /></el-icon>
              <div class="file-main">
                <div class="file-name">{{ parsingHint }}</div>
              </div>
            </div>

            <div v-else-if="parsePreview" class="file-summary">
              <span class="file-icon"><el-icon><Document /></el-icon></span>
              <div class="file-main">
                <div class="file-name">{{ uploadName }}</div>
                <div class="file-meta">
                  {{ parsePreview.clauses.length }} 个条款 · {{ parsePreview.char_count }} 字符
                </div>
                <div v-if="parsePreview.warnings.length" class="file-warning">
                  <el-icon><Warning /></el-icon>
                  <span>{{ parsePreview.warnings.join('；') }}</span>
                </div>
              </div>
              <span class="file-ok"><el-icon><CircleCheckFilled /></el-icon>已解析</span>
            </div>
          </div>

          <div v-else-if="mode === 'paste'" class="mode-body">
            <el-input
              v-model="pasteText"
              type="textarea"
              :rows="12"
              :disabled="submitting"
              placeholder="在此粘贴合同全文，系统将按条款切分并定位风险原文…"
              resize="vertical"
            />
            <div class="paste-meta">
              <span class="text-tertiary">已输入 {{ pasteLength }} 字符</span>
              <span class="text-tertiary">建议包含完整条款，便于原文定位</span>
            </div>
          </div>

          <div v-else class="mode-body">
            <div v-if="!samples.length" class="text-tertiary sample-loading">示例合同加载中…</div>
            <div v-else class="sample-list">
              <button
                v-for="s in samples"
                :key="s.id"
                class="sample-card"
                :class="{ active: sampleId === s.id }"
                :disabled="submitting"
                @click="selectSample(s.id)"
              >
                <div class="sample-card-head">
                  <span class="sample-title">{{ s.title }}</span>
                  <el-icon v-if="sampleId === s.id" class="sample-check"><CircleCheckFilled /></el-icon>
                </div>
                <span class="sample-desc">{{ s.description }}</span>
              </button>
            </div>
          </div>
        </section>

        <section class="panel">
          <div class="step-head">
            <span class="step-no">2</span>
            <div class="step-copy">
              <h3 class="step-title">审查设置</h3>
              <p class="step-desc">选择合同类型、审查立场，并决定是否启用法律知识库</p>
            </div>
          </div>

          <div class="field-block">
            <label class="field-label">合同类型</label>
            <el-select
              v-model="contractType"
              class="type-select"
              placeholder="请选择合同类型"
              :disabled="submitting"
              @change="typeDetected = false"
            >
              <el-option-group label="常用类型">
                <el-option
                  v-for="o in commonOptions"
                  :key="o.value"
                  :label="o.label"
                  :value="o.value"
                >
                  <span>{{ o.label }}</span>
                  <span class="type-option-desc">{{ o.desc }}</span>
                </el-option>
              </el-option-group>
              <el-option-group label="更多类型">
                <el-option
                  v-for="o in moreOptions"
                  :key="o.value"
                  :label="o.label"
                  :value="o.value"
                >
                  <span>{{ o.label }}</span>
                  <span class="type-option-desc">{{ o.desc }}</span>
                </el-option>
                <el-option label="自定义类型…" value="other">
                  <span>自定义类型…</span>
                  <span class="type-option-desc">如保密协议、合作协议等</span>
                </el-option>
              </el-option-group>
            </el-select>
            <el-input
              v-if="contractType === 'other'"
              v-model="customContractType"
              class="custom-type-input"
              placeholder="请输入合同类型名称，如：保密协议"
              maxlength="60"
              :disabled="submitting"
              @input="typeDetected = false"
            />
            <p v-if="typeDetected" class="type-hint">
              {{
                contractType === 'other'
                  ? '未匹配到预设类型，已归为自定义，可修改名称'
                  : '已根据合同标题自动推荐，可手动修改'
              }}
            </p>
          </div>

          <div class="field-block">
            <label class="field-label">审查立场</label>
            <div class="option-grid stance-grid">
              <button
                v-for="o in stanceOptions"
                :key="o.value"
                class="option-btn option-btn--stance"
                :class="{ active: stance === o.value }"
                :disabled="submitting"
                @click="stance = o.value"
              >
                <span class="option-name">{{ o.label }}</span>
                <span class="option-desc">{{ o.desc }}</span>
              </button>
            </div>
          </div>

          <div class="rag-row">
            <div class="rag-copy">
              <div class="rag-title">
                <el-icon><Collection /></el-icon>
                启用法律知识库
              </div>
              <div class="rag-desc">
                开启后将检索法律条文作为审查依据；关闭则仅由模型分析，便于对比。
              </div>
            </div>
            <el-switch v-model="ragEnabled" :disabled="submitting" />
          </div>

          <div class="submit-bar">
            <el-button
              type="primary"
              size="large"
              :loading="submitting"
              :disabled="!canSubmit"
              @click="submit"
            >
              <el-icon v-if="!submitting"><Search /></el-icon>
              {{ submitting ? '正在审查…' : '开始审查' }}
            </el-button>
            <span class="submit-hint">审查约需数秒至数十秒，期间请勿关闭页面。</span>
          </div>
        </section>
      </div>

      <aside class="entry-aside">
        <ReviewWorkflow
          v-if="workflow.running || workflow.reviewId || workflow.error"
          :state="workflow"
          @view="openReport"
        />

        <section v-else class="panel scope-panel">
          <h3 class="section-title"><el-icon><InfoFilled /></el-icon>审查说明</h3>
          <p class="scope-desc">
            系统会将合同按条款切分，识别风险并标注真实原文位置；启用的知识库依据可展开查看来源。
          </p>
          <div class="scope-block">
            <div class="scope-label">检查维度</div>
            <div class="scope-chips">
              <span v-for="d in reviewDimensions" :key="d" class="chip">{{ d }}</span>
            </div>
          </div>
          <div class="scope-block">
            <div class="scope-label">处理流程</div>
            <ol class="scope-flow">
              <li>按条款切分并保留原文与位置序号</li>
              <li>检索相关法律条文（可关闭）</li>
              <li>生成风险等级、说明与修改建议</li>
              <li>提示缺失条款并支持导出 DOCX</li>
            </ol>
          </div>
        </section>
      </aside>
    </div>

    <DisclaimerBar />
  </div>
</template>