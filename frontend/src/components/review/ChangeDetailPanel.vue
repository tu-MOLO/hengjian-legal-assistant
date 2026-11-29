<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { WorkbenchChange } from '../../types'
import { CHANGE_STATUS_LABEL, OP_LABEL } from '../../types'
import CitationList from '../CitationList.vue'

const props = defineProps<{
  change: WorkbenchChange
  busy?: boolean
}>()

const emit = defineEmits<{
  (e: 'accept', id: string, revised: string): void
  (e: 'reject', id: string): void
  (e: 'ignore', id: string): void
  (e: 'save-revised', id: string, revised: string): void
  (e: 'comment', id: string, text: string): void
}>()

const draft = ref(props.change.revised_text || '')
const comment = ref('')

watch(
  () => props.change.change_id,
  () => {
    draft.value = props.change.revised_text || ''
    comment.value = ''
  },
)

watch(
  () => props.change.revised_text,
  (v) => {
    if (v !== draft.value) draft.value = v
  },
)

const dirty = computed(() => draft.value !== props.change.revised_text)
const statusLabel = computed(() => CHANGE_STATUS_LABEL[props.change.status])

function submitComment() {
  const text = comment.value.trim()
  if (!text) return
  emit('comment', props.change.change_id, text)
  comment.value = ''
}
</script>

<template>
  <div class="wb-detail">
    <div v-if="change.anchor_status !== 'ok'" class="wb-anchor-warn">
      <el-icon><WarningFilled /></el-icon>
      <div>
        <strong>{{ change.anchor_status === 'failed' ? '原文已变化，请手动定位' : '近似定位，请核对范围' }}</strong>
        <span>{{ change.anchor_note }}</span>
      </div>
    </div>

    <div class="wb-detail-meta">
      <span class="chip">{{ OP_LABEL[change.op] }}</span>
      <span class="chip wb-chip-status" :class="`is-${change.status}`">{{ statusLabel }}</span>
      <span v-if="change.confidence" class="chip">置信度 {{ Math.round(change.confidence * 100) }}%</span>
    </div>

    <section class="wb-detail-section">
      <h4>原文</h4>
      <blockquote class="wb-quote">{{ change.original_text || '（无原文锚点）' }}</blockquote>
    </section>

    <section class="wb-detail-section">
      <h4>风险说明</h4>
      <p class="wb-text">{{ change.reason || '—' }}</p>
    </section>

    <section class="wb-detail-section">
      <h4>修改建议</h4>
      <p class="wb-text">{{ change.suggestion || '—' }}</p>
    </section>

    <section class="wb-detail-section">
      <h4>
        建议修改文本
        <span v-if="!change.patchable" class="wb-hint">可直接编辑后采纳</span>
      </h4>
      <el-input
        v-model="draft"
        type="textarea"
        :rows="3"
        placeholder="填写替换后的条款文本；留空则仅标记处理状态"
      />
      <div class="wb-detail-inline">
        <el-button size="small" :disabled="!dirty" @click="emit('save-revised', change.change_id, draft)">
          保存建议
        </el-button>
        <el-button size="small" type="primary" :disabled="busy" @click="emit('accept', change.change_id, draft)">
          采纳此修改
        </el-button>
      </div>
    </section>

    <section v-if="change.suggestion_example" class="wb-detail-section">
      <h4>建议条款示例</h4>
      <div class="wb-suggest-box">{{ change.suggestion_example }}</div>
    </section>

    <section class="wb-detail-section">
      <h4>法律依据</h4>
      <CitationList :citations="change.legal_basis" />
    </section>

    <section class="wb-detail-section">
      <h4>我的批注</h4>
      <ul v-if="change.comments.length" class="wb-comment-list">
        <li v-for="c in change.comments" :key="c.id">{{ c.text }}</li>
      </ul>
      <div class="wb-comment-input">
        <el-input v-model="comment" size="small" placeholder="记录处理理由或待办" @keyup.enter="submitComment" />
        <el-button size="small" :disabled="!comment.trim()" @click="submitComment">添加</el-button>
      </div>
    </section>

    <div class="wb-detail-inline">
      <el-button size="small" :disabled="busy" @click="emit('reject', change.change_id)">拒绝</el-button>
      <el-button size="small" :disabled="busy" @click="emit('ignore', change.change_id)">忽略</el-button>
    </div>
  </div>
</template>
