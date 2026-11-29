<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import type { WorkbenchBlock, WorkbenchChange, WorkbenchComment } from '../../types'
import type { ViewMode } from '../../composables/useWorkbench'
import RiskBadge from '../RiskBadge.vue'

const props = defineProps<{
  blocks: WorkbenchBlock[]
  byBlock: Record<string, WorkbenchChange[]>
  changeMap: Record<string, WorkbenchChange>
  mode: ViewMode
  activeId: string
  failedChanges: WorkbenchChange[]
}>()

const emit = defineEmits<{
  (e: 'select', id: string): void
  (e: 'pick', id: string): void
}>()

interface Part {
  kind: 'text' | 'del' | 'ins'
  text: string
}

interface Piece {
  key: string
  changeId?: string
  state?: string
  title?: string
  parts: Part[]
}

function buildPiece(change: WorkbenchChange, blockText: string, start: number, end: number): Piece | null {
  const original = blockText.slice(start, end)
  const base: Omit<Piece, 'parts'> = { key: `c-${change.change_id}`, changeId: change.change_id }
  const reason = change.reason || change.risk_type || ''

  if (props.mode === 'original') {
    return { ...base, state: 'is-plain', title: reason, parts: [{ kind: 'text', text: original }] }
  }

  const revised = change.revised_text || original

  // 已采纳：黄色标出修改后的文本
  if (change.status === 'accepted') {
    if (change.op === 'delete') return null
    if (change.op === 'insert_before' || change.op === 'insert_clause') {
      return {
        ...base,
        state: 'is-accepted',
        title: reason,
        parts: [{ kind: 'ins', text: revised }, { kind: 'text', text: original }],
      }
    }
    if (change.op === 'insert_after') {
      return {
        ...base,
        state: 'is-accepted',
        title: reason,
        parts: [{ kind: 'text', text: original }, { kind: 'ins', text: revised }],
      }
    }
    return { ...base, state: 'is-accepted', title: reason, parts: [{ kind: 'text', text: revised }] }
  }

  // 已拒绝：保留原文，中性色标记；已忽略：原文弱化显示
  if (change.status === 'rejected') {
    return { ...base, state: 'is-rejected', title: '已拒绝', parts: [{ kind: 'text', text: original }] }
  }
  if (change.status === 'ignored') {
    return { ...base, state: 'is-ignored', title: '已忽略', parts: [{ kind: 'text', text: original }] }
  }

  // 待处理：红色删除线 + 绿色新增
  switch (change.op) {
    case 'delete':
      return { ...base, state: 'is-del', title: reason, parts: [{ kind: 'del', text: original }] }
    case 'insert_before':
    case 'insert_clause':
      return {
        ...base,
        state: 'is-ins',
        title: reason,
        parts: [
          { kind: 'ins', text: change.revised_text },
          { kind: 'text', text: original },
        ],
      }
    case 'insert_after':
      return {
        ...base,
        state: 'is-ins',
        title: reason,
        parts: [
          { kind: 'text', text: original },
          { kind: 'ins', text: change.revised_text },
        ],
      }
    case 'replace':
    case 'rewrite_block':
      return {
        ...base,
        state: 'is-replace',
        title: reason,
        parts: [
          { kind: 'del', text: original },
          { kind: 'ins', text: change.revised_text || original },
        ],
      }
    default:
      return { ...base, state: 'is-plain', title: reason, parts: [{ kind: 'text', text: original }] }
  }
}

const OP_ORDER: Record<string, number> = {
  insert_before: 0,
  insert_clause: 0,
  replace: 1,
  rewrite_block: 1,
  delete: 1,
  custom: 1,
  insert_after: 2,
}

function renderBlock(block: WorkbenchBlock): Piece[] {
  const list = [...(props.byBlock[block.block_id] || [])].sort((a, b) => {
    if (a.start !== b.start) return a.start - b.start
    return (OP_ORDER[a.op] ?? 1) - (OP_ORDER[b.op] ?? 1)
  })
  const pieces: Piece[] = []
  let cursor = 0

  // 变更范围常把条款标题包含在内，替换后标题会一起消失；这里把标题留在变更范围之外
  const heading = (block.heading || '').trim()
  const firstChange = list.find((c) => c.anchor_status !== 'failed' && c.start >= 0)
  if (heading && block.text.startsWith(heading) && firstChange && firstChange.start === 0) {
    const revised = (firstChange.revised_text || '').trim()
    if (!revised.startsWith(heading)) {
      let cut = heading.length
      while (cut < block.text.length && /\s/.test(block.text[cut])) cut += 1
      pieces.push({ key: `h-${block.block_id}`, parts: [{ kind: 'text', text: block.text.slice(0, cut) }] })
      cursor = cut
    }
  }

  for (const change of list) {
    if (change.anchor_status === 'failed' || change.start < 0) continue
    // 范围重叠时按已渲染位置收口，避免整条变更被静默丢弃
    const start = Math.max(change.start, cursor)
    const end = Math.max(change.end, start)
    if (start > cursor) {
      pieces.push({
        key: `t-${block.block_id}-${cursor}`,
        parts: [{ kind: 'text', text: block.text.slice(cursor, start) }],
      })
    }
    const piece = buildPiece(change, block.text, start, end)
    if (piece && piece.parts.length) pieces.push(piece)
    cursor = end
  }
  if (cursor < block.text.length) {
    pieces.push({
      key: `t-${block.block_id}-${cursor}`,
      parts: [{ kind: 'text', text: block.text.slice(cursor) }],
    })
  }
  return pieces
}

const hasFailed = computed(() => props.failedChanges.length > 0)

interface CommentPop {
  id: string
  comments: WorkbenchComment[]
  left: number
  top: number
}

const pop = ref<CommentPop | null>(null)
const popEl = ref<HTMLElement | null>(null)
const pinned = ref(false)
const POP_WIDTH = 300
let openTimer: number | null = null
let closeTimer: number | null = null

function clearOpenTimer() {
  if (openTimer !== null) {
    window.clearTimeout(openTimer)
    openTimer = null
  }
}

function clearCloseTimer() {
  if (closeTimer !== null) {
    window.clearTimeout(closeTimer)
    closeTimer = null
  }
}

function changeHasComments(id: string): boolean {
  return Boolean(props.changeMap[id]?.comments?.length)
}

function openComments(id: string, event: MouseEvent, pin = false) {
  // 已固定时不受其他段落的悬停影响
  if (pinned.value && !pin) return
  const change = props.changeMap[id]
  if (!change || !change.comments?.length) {
    if (pin) {
      pinned.value = false
      pop.value = null
    }
    return
  }
  if (pin) pinned.value = true
  clearCloseTimer()
  clearOpenTimer()
  const target = event.currentTarget as HTMLElement
  openTimer = window.setTimeout(async () => {
    openTimer = null
    const rect = target.getBoundingClientRect()
    // 与段落右端对齐，并限制在正文栏内，避免压到右侧风险列表
    const pane = target.closest('.wb-pane-body') as HTMLElement | null
    const paneRect = (pane ?? document.body).getBoundingClientRect()
    const maxLeft = paneRect.right - POP_WIDTH - 16
    const left = Math.max(paneRect.left + 16, Math.min(rect.right + 12, maxLeft))
    const estimate = 150
    pop.value = { id, comments: change.comments, left, top: Math.max(12, rect.top - estimate - 8) }

    // 渲染后按真实高度上移，让卡片完整落在段落上方；上方空间不足时改放到段落下方
    await nextTick()
    const height = popEl.value?.offsetHeight ?? estimate
    const paneTop = paneRect.top + 8
    let top = rect.top - height - 8
    if (top < paneTop) top = rect.bottom + 8
    pop.value = {
      id,
      comments: change.comments,
      left,
      top: Math.min(top, Math.max(12, window.innerHeight - height - 12)),
    }
  }, pin ? 0 : 120)
}

/** 点击段落：固定卡片，直到点击别处；无批注时仅取消之前的固定。 */
function pinComments(id: string, event: MouseEvent) {
  emit('pick', id)
  if (!changeHasComments(id)) {
    pinned.value = false
    pop.value = null
    return
  }
  openComments(id, event, true)
}

/** 鼠标离开后留一点缓冲，方便移到卡片上继续阅读；固定的卡片不关。 */
function scheduleClose() {
  if (pinned.value) return
  clearOpenTimer()
  clearCloseTimer()
  closeTimer = window.setTimeout(() => {
    closeTimer = null
    pop.value = null
  }, 160)
}

function keepOpen() {
  clearCloseTimer()
}

/** 滚动时卡片位置会与段落脱开，直接收起。 */
function onScroll(event: Event) {
  const target = event.target as HTMLElement | null
  if (target?.closest?.('.wb-comment-pop')) return
  if (!pop.value) return
  clearOpenTimer()
  pinned.value = false
  pop.value = null
}

/** 点击页面其他地方收起已固定的卡片。 */
function onDocumentClick(event: MouseEvent) {
  if (!pinned.value) return
  const target = event.target as HTMLElement | null
  if (target?.closest?.('.wb-comment-pop') || target?.closest?.('.wb-mark')) return
  pinned.value = false
  pop.value = null
}

onMounted(() => {
  document.addEventListener('scroll', onScroll, true)
  document.addEventListener('click', onDocumentClick)
})

onBeforeUnmount(() => {
  clearOpenTimer()
  clearCloseTimer()
  document.removeEventListener('scroll', onScroll, true)
  document.removeEventListener('click', onDocumentClick)
})

/** 条款正文本身常以标题开头，避免标题重复显示两遍。 */
function showHeading(block: WorkbenchBlock): boolean {
  const heading = (block.heading || '').trim()
  if (!heading) return false
  return !block.text.trimStart().startsWith(heading)
}
</script>

<template>
  <div class="wb-doc">
    <div v-if="hasFailed" class="wb-doc-alert">
      <el-icon><WarningFilled /></el-icon>
      <div>
        <strong>{{ failedChanges.length }} 条变更未能定位原文</strong>
        <span>原文已变化，请手动定位；这些条目已保留在右侧列表，不会被丢弃。</span>
        <ul class="wb-doc-alert-list">
          <li
            v-for="c in failedChanges"
            :key="c.change_id"
            :class="{ active: c.change_id === activeId }"
            @click="emit('select', c.change_id)"
          >
            <RiskBadge :level="c.risk_level" />
            <span class="failed-clause">{{ c.clause || '未定位' }}</span>
            <span class="failed-quote">{{ c.original_text || c.reason }}</span>
          </li>
        </ul>
      </div>
    </div>

    <article v-for="block in blocks" :id="`blk-${block.block_id}`" :key="block.block_id" class="wb-block">
      <div v-if="showHeading(block)" class="wb-block-head">
        <span class="wb-block-no">第 {{ block.clause_index }} 段</span>
        <span>{{ block.heading }}</span>
      </div>
      <p class="wb-block-text">
        <template v-for="piece in renderBlock(block)" :key="piece.key">
          <span v-if="!piece.changeId" class="wb-plain">{{ piece.parts.map((p) => p.text).join('') }}</span>
          <span
            v-else
            :id="`chg-${piece.changeId}`"
            class="wb-mark"
            :class="[
              piece.state,
              {
                'is-active': piece.changeId === activeId,
                'has-comment': changeHasComments(piece.changeId),
              },
            ]"
            role="button"
            tabindex="0"
            @click.stop="pinComments(piece.changeId!, $event)"
            @keydown.enter.prevent="emit('pick', piece.changeId!)"
            @mouseenter="openComments(piece.changeId!, $event)"
            @mouseleave="scheduleClose"
          >
            <span v-for="(part, i) in piece.parts" :key="i" :class="`part-${part.kind}`">{{ part.text }}</span>
          </span>
        </template>
      </p>
    </article>

    <p v-if="!blocks.length" class="wb-doc-empty">没有可显示的合同正文。</p>

    <div
      v-if="pop"
      ref="popEl"
      class="wb-comment-pop"
      :style="{ left: `${pop.left}px`, top: `${pop.top}px`, width: `${POP_WIDTH}px` }"
      @mouseenter="keepOpen"
      @mouseleave="scheduleClose"
    >
      <div class="wb-comment-pop-head">
        <strong>批注</strong>
        <span class="wb-comment-pop-count">{{ pop.comments.length }} 条</span>
      </div>
      <ul class="wb-comment-pop-list">
        <li v-for="c in pop.comments" :key="c.id">
          <p>{{ c.text }}</p>
          <small>{{ c.author === 'user' || !c.author ? '我' : c.author }} · {{ (c.created_at || '').replace('T', ' ').slice(0, 16) }}</small>
        </li>
      </ul>
    </div>
  </div>
</template>
