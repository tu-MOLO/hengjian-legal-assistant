<script setup lang="ts">
import { computed } from 'vue'
import type { WorkbenchBlock, WorkbenchChange } from '../../types'
import type { ViewMode } from '../../composables/useWorkbench'
import RiskBadge from '../RiskBadge.vue'

const props = defineProps<{
  blocks: WorkbenchBlock[]
  byBlock: Record<string, WorkbenchChange[]>
  mode: ViewMode
  activeId: string
  failedChanges: WorkbenchChange[]
}>()

const emit = defineEmits<{ (e: 'select', id: string): void }>()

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

function buildPiece(change: WorkbenchChange, blockText: string): Piece {
  const original = blockText.slice(change.start, change.end)
  const base: Omit<Piece, 'parts'> = { key: `c-${change.change_id}`, changeId: change.change_id }

  if (change.status === 'rejected' || change.status === 'ignored') {
    return { ...base, state: 'is-muted', title: '已' + (change.status === 'rejected' ? '拒绝' : '忽略'), parts: [{ kind: 'text', text: original }] }
  }

  if (props.mode === 'original' || props.mode === 'hidden') {
    return {
      ...base,
      state: props.mode === 'hidden' ? 'is-hidden' : 'is-plain',
      title: change.reason,
      parts: [{ kind: 'text', text: original }],
    }
  }

  if (props.mode === 'revised') {
    if (change.status !== 'accepted' && change.status !== 'pending') {
      return { ...base, parts: [{ kind: 'text', text: original }] }
    }
    const revised = change.revised_text || original
    if (change.op === 'delete') return { ...base, parts: [] }
    if (change.op === 'insert_before' || change.op === 'insert_clause') {
      return { ...base, parts: [{ kind: 'text', text: revised }, { kind: 'text', text: original }] }
    }
    if (change.op === 'insert_after') {
      return { ...base, parts: [{ kind: 'text', text: original }, { kind: 'text', text: revised }] }
    }
    return { ...base, parts: [{ kind: 'text', text: revised }] }
  }

  // revision：显示修订痕迹
  switch (change.op) {
    case 'delete':
      return { ...base, state: 'is-del', title: change.reason, parts: [{ kind: 'del', text: original }] }
    case 'insert_before':
    case 'insert_clause':
      return {
        ...base,
        state: 'is-ins',
        title: change.reason,
        parts: [
          { kind: 'ins', text: change.revised_text },
          { kind: 'text', text: original },
        ],
      }
    case 'insert_after':
      return {
        ...base,
        state: 'is-ins',
        title: change.reason,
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
        title: change.reason,
        parts: [
          { kind: 'del', text: original },
          { kind: 'ins', text: change.revised_text || original },
        ],
      }
    default:
      return { ...base, state: 'is-plain', title: change.reason, parts: [{ kind: 'text', text: original }] }
  }
}

function renderBlock(block: WorkbenchBlock): Piece[] {
  const list = props.byBlock[block.block_id] || []
  const pieces: Piece[] = []
  let cursor = 0
  for (const change of list) {
    if (change.anchor_status === 'failed' || change.start < 0 || change.start < cursor) continue
    if (change.start > cursor) {
      pieces.push({
        key: `t-${block.block_id}-${cursor}`,
        parts: [{ kind: 'text', text: block.text.slice(cursor, change.start) }],
      })
    }
    const piece = buildPiece(change, block.text)
    if (piece.parts.length) pieces.push(piece)
    cursor = change.end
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
            :class="[piece.state, { 'is-active': piece.changeId === activeId }]"
            :title="piece.title"
            role="button"
            tabindex="0"
            @click="emit('select', piece.changeId!)"
            @keydown.enter.prevent="emit('select', piece.changeId!)"
          >
            <span v-for="(part, i) in piece.parts" :key="i" :class="`part-${part.kind}`">{{ part.text }}</span>
          </span>
        </template>
      </p>
    </article>

    <p v-if="!blocks.length" class="wb-doc-empty">没有可显示的合同正文。</p>
  </div>
</template>
