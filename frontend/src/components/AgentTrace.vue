<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { TraceEvent } from '../types'
import CitationList from './CitationList.vue'

const props = defineProps<{ events: TraceEvent[]; running?: boolean }>()

// 运行中默认展开，结束后默认折叠；用户手动展开/收起优先于默认值
const open = ref(Boolean(props.running))

watch(
  () => props.running,
  (running) => {
    open.value = Boolean(running)
  },
)

const thinkingCount = computed(() => props.events.filter((event) => event.type === 'thinking').length)
const toolCount = computed(() => props.events.filter((event) => event.type === 'tool_call').length)

// 每个过程项默认折叠，点击行头展开详情
const openItems = ref<Record<number, boolean>>({})

function toggleItem(index: number) {
  openItems.value = { ...openItems.value, [index]: !openItems.value[index] }
}

function itemBrief(event: TraceEvent): string {
  if (event.type === 'thinking') {
    const text = event.text.replace(/\s+/g, ' ').trim()
    return text.length > 64 ? `${text.slice(0, 64)}…` : text
  }
  if (event.type === 'tool_call') {
    const keys = Object.keys(event.arguments || {})
    return keys.length ? `参数：${keys.join('、')}` : ''
  }
  if (event.sources?.length) {
    const label = `${event.sources.length} 条网页`
    return event.text ? `${event.text} · ${label}` : label
  }
  return event.text || (event.citations.length ? `${event.citations.length} 条条文` : '')
}

const summary = computed(() => {
  if (props.running) return '正在思考并检索法律条文…'
  const parts: string[] = []
  if (thinkingCount.value) parts.push(`${thinkingCount.value} 段思考`)
  if (toolCount.value) parts.push(`调用 ${toolCount.value} 次工具`)
  return parts.length ? parts.join(' · ') : '过程记录'
})

function eventLabel(event: TraceEvent): string {
  if (event.type === 'thinking') return '思考'
  if (event.type === 'tool_call') return event.tool_name ? `调用 ${event.tool_name}` : '调用工具'
  return event.tool_name ? `${event.tool_name} 结果` : '工具结果'
}

function formatArguments(args: Record<string, unknown>): string {
  return Object.entries(args || {})
    .map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`)
    .join('\n')
}
</script>

<template>
  <div class="agent-trace" :class="{ 'is-open': open, 'is-running': running }">
    <button type="button" class="agent-trace-head" @click="open = !open">
      <el-icon class="agent-trace-icon" :class="{ 'is-loading': running }">
        <component :is="running ? 'Loading' : 'Cpu'" />
      </el-icon>
      <span class="agent-trace-title">思考过程</span>
      <span class="agent-trace-summary">{{ summary }}</span>
      <el-icon class="agent-trace-caret" :class="{ 'is-open': open }"><ArrowRight /></el-icon>
    </button>

    <ol v-show="open" class="agent-trace-list">
      <li
        v-for="(event, index) in events"
        :key="index"
        class="agent-trace-item"
        :class="`is-${event.type}`"
      >
        <button type="button" class="agent-trace-item-head" @click="toggleItem(index)">
          <el-icon class="agent-trace-item-icon">
            <component
              :is="event.type === 'thinking' ? 'Cpu' : event.type === 'tool_call' ? 'Connection' : 'Document'"
            />
          </el-icon>
          <span class="agent-trace-item-label">{{ event.title || eventLabel(event) }}</span>
          <span class="agent-trace-item-brief">{{ itemBrief(event) }}</span>
          <span
            v-if="event.type === 'tool_result'"
            class="agent-trace-item-status"
            :class="event.ok ? 'is-ok' : 'is-bad'"
          >
            {{ event.ok ? '完成' : '失败' }}
            <template v-if="event.elapsed_ms"> · {{ event.elapsed_ms }}ms</template>
          </span>
          <el-icon class="agent-trace-item-caret" :class="{ 'is-open': openItems[index] }">
            <ArrowRight />
          </el-icon>
        </button>
        <div v-show="openItems[index]" class="agent-trace-item-body">
          <p v-if="event.text" class="agent-trace-text">{{ event.text }}</p>
          <pre
            v-if="event.type === 'tool_call'"
            class="agent-trace-args"
          >{{ formatArguments(event.arguments) }}</pre>
          <CitationList v-if="event.citations.length" :citations="event.citations" />
          <div v-if="event.sources?.length" class="agent-trace-sources">
            <a
              v-for="(source, sourceIndex) in event.sources"
              :key="`${source.url}-${sourceIndex}`"
              class="agent-trace-source"
              :href="source.url"
              target="_blank"
              rel="noopener noreferrer"
            >
              <span class="agent-trace-source-title">{{ source.title || source.url }}</span>
              <span v-if="source.site_name || source.date" class="agent-trace-source-meta">
                {{ [source.site_name, source.date].filter(Boolean).join(' · ') }}
              </span>
              <span v-if="source.snippet" class="agent-trace-source-snippet">{{ source.snippet }}</span>
            </a>
          </div>
        </div>
      </li>
    </ol>
  </div>
</template>

<style scoped>
.agent-trace {
  margin-bottom: 16px;
  background: var(--panel-muted);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.agent-trace.is-running {
  border-color: color-mix(in srgb, var(--accent) 30%, var(--border));
}

.agent-trace-head {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 9px 12px;
  color: var(--text-secondary);
  font-size: 12.5px;
  text-align: left;
  background: transparent;
  border: 0;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: background-color var(--transition-fast);
}

.agent-trace-head:hover {
  background: var(--panel-hover);
}

.agent-trace-icon {
  flex-shrink: 0;
  color: var(--accent);
  font-size: 14px;
}

.agent-trace-title {
  flex-shrink: 0;
  font-weight: 600;
}

.agent-trace-summary {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--text-tertiary);
  font-size: 11.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.agent-trace-caret {
  flex-shrink: 0;
  font-size: 12px;
  transition: transform var(--transition-fast);
}

.agent-trace-caret.is-open {
  transform: rotate(90deg);
}

.agent-trace-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 0;
  padding: 2px 12px 12px 13px;
  list-style: none;
  border-left: 2px solid var(--border);
  margin-left: 19px;
}

.agent-trace-item {
  min-width: 0;
}

.agent-trace-item-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  width: 100%;
  padding: 4px 2px;
  color: inherit;
  font: inherit;
  text-align: left;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.agent-trace-item-head:hover .agent-trace-item-label {
  color: var(--accent);
}

.agent-trace-item-icon {
  flex-shrink: 0;
  color: var(--text-tertiary);
  font-size: 13px;
}

.agent-trace-item-brief {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--text-tertiary);
  font-size: 11.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.agent-trace-item-caret {
  flex-shrink: 0;
  color: var(--text-tertiary);
  font-size: 11px;
  transition: transform var(--transition-fast);
}

.agent-trace-item-caret.is-open {
  transform: rotate(90deg);
}

.agent-trace-item-body {
  max-height: 320px;
  padding: 4px 0 2px 20px;
  overflow-y: auto;
}

.agent-trace-item-label {
  color: var(--text);
  font-size: 12px;
  font-weight: 600;
}

.agent-trace-item-status {
  padding: 1px 7px;
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
  border: 1px solid transparent;
  border-radius: 999px;
}

.agent-trace-item-status.is-ok {
  color: var(--ok);
  background: var(--ok-soft);
  border-color: color-mix(in srgb, var(--ok) 26%, transparent);
}

.agent-trace-item-status.is-bad {
  color: var(--danger);
  background: var(--danger-soft);
  border-color: color-mix(in srgb, var(--danger) 26%, transparent);
}

.agent-trace-text {
  margin: 5px 0 0;
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 1.75;
  white-space: pre-wrap;
  word-break: break-word;
}

.agent-trace-args {
  margin: 6px 0 0;
  padding: 8px 10px;
  overflow-x: auto;
  color: var(--text-secondary);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
  font-size: 11.5px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.agent-trace-item :deep(.citation-list) {
  margin-top: 7px;
}

.agent-trace-sources {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}

.agent-trace-source {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 7px 10px;
  color: inherit;
  text-decoration: none;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  transition: border-color var(--transition-fast), background-color var(--transition-fast);
}

.agent-trace-source:hover {
  background: var(--panel-hover);
  border-color: var(--accent-soft);
}

.agent-trace-source-title {
  color: var(--accent);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.5;
}

.agent-trace-source-meta {
  color: var(--text-tertiary);
  font-size: 11px;
}

.agent-trace-source-snippet {
  display: -webkit-box;
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 11.5px;
  line-height: 1.6;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

@media (max-width: 640px) {
  .agent-trace-list {
    padding: 2px 10px 10px 11px;
    margin-left: 15px;
  }
}
</style>