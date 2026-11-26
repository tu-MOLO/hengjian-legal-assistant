<script setup lang="ts">
import type { Citation } from '../types'

defineProps<{ citations: Citation[]; emptyText?: string }>()
</script>

<template>
  <div class="citation-list">
    <template v-if="citations && citations.length">
      <el-collapse class="citation-collapse">
        <el-collapse-item v-for="(c, i) in citations" :key="i" :name="i">
          <template #title>
            <span class="citation-title" :class="c.status === 'verified' ? 'is-ok' : 'is-pending'">
              <el-icon class="citation-status-icon">
                <component :is="c.status === 'verified' ? 'CircleCheckFilled' : 'QuestionFilled'" />
              </el-icon>
              <template v-if="c.status === 'verified'">
                <span class="citation-law">{{ c.law_name }}</span>
                <span class="citation-article">{{ c.article_no }}</span>
                <span v-if="c.score !== null" class="citation-score">
                  相似度 {{ (c.score ?? 0).toFixed(2) }}
                </span>
              </template>
              <template v-else>
                <span class="citation-law">待人工核验</span>
                <span class="citation-article">未检索到可靠法律依据</span>
              </template>
            </span>
          </template>

          <div class="citation-body">
            <p class="citation-snippet">{{ c.snippet }}</p>
            <a
              v-if="c.source_url"
              :href="c.source_url"
              target="_blank"
              rel="noopener noreferrer"
              class="citation-source"
            >
              <el-icon><TopRight /></el-icon>
              查看来源
            </a>
          </div>
        </el-collapse-item>
      </el-collapse>
    </template>
    <div v-else class="citation-empty">{{ emptyText || '未检索到法律依据，待人工核验。' }}</div>
  </div>
</template>

<style scoped>
.citation-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.citation-collapse {
  border: none;
}

.citation-collapse :deep(.el-collapse-item) {
  margin-bottom: 6px;
}

.citation-collapse :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 42px;
  padding: 6px 12px;
  line-height: 1.5;
  background: var(--panel-muted);
  border: 1px solid var(--border);
  border-left: 2px solid var(--border-strong);
  border-radius: var(--radius-sm);
  transition: border-color var(--transition-fast), background-color var(--transition-fast);
}

.citation-collapse :deep(.el-collapse-item__header:hover) {
  border-color: var(--border-strong);
  background: var(--panel-hover);
}

.citation-collapse :deep(.el-collapse-item__header.is-active) {
  border-left-color: var(--accent);
  border-radius: var(--radius-sm) var(--radius-sm) 0 0;
  border-bottom-color: transparent;
}

.citation-collapse :deep(.el-collapse-item__wrap) {
  border: 1px solid var(--border);
  border-top: none;
  border-radius: 0 0 var(--radius-sm) var(--radius-sm);
  background: var(--panel);
}

.citation-collapse :deep(.el-collapse-item__content) {
  padding: 10px 12px 12px;
}

.citation-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  min-width: 0;
}

.citation-status-icon {
  font-size: 14px;
  flex-shrink: 0;
}

.is-ok .citation-status-icon {
  color: var(--ok);
}

.is-pending .citation-status-icon {
  color: var(--warn);
}

.citation-law {
  font-weight: 600;
  color: var(--text);
}

.citation-article {
  color: var(--text-secondary);
}

.is-pending .citation-article {
  color: var(--text-tertiary);
  font-size: 12px;
}

.citation-score {
  font-size: 11px;
  color: var(--text-secondary);
  border: 1px solid var(--border);
  background: var(--panel-muted);
  border-radius: 999px;
  padding: 1px 7px;
  font-variant-numeric: tabular-nums;
}

.citation-snippet {
  margin: 0 0 8px;
  color: var(--text);
  font-size: 13px;
  line-height: 1.72;
  background: var(--panel-muted);
  border-left: 3px solid var(--accent);
  padding: 9px 12px;
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  white-space: pre-wrap;
}

.citation-source {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--accent);
}

.citation-source:hover {
  text-decoration: underline;
}

.citation-source .el-icon {
  font-size: 12px;
}

.citation-empty {
  font-size: 12.5px;
  color: var(--text-tertiary);
  padding: 6px 0;
}
</style>