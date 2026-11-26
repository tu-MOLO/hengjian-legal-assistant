<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ConsultationMessage } from '../types'
import { renderMarkdown } from '../utils/markdown'
import CitationList from './CitationList.vue'

const props = defineProps<{ message: ConsultationMessage }>()

const openSections = ref<string[]>(['analysis'])
const structure = computed(() => props.message.structure)
</script>

<template>
  <div v-if="structure" class="answer">
    <div class="answer-status">
      <span class="answer-status-tag" :class="message.rag_used ? 'is-ok' : 'is-neutral'">
        <el-icon>
          <component :is="message.rag_used ? 'CircleCheckFilled' : 'InfoFilled'" />
        </el-icon>
        {{ message.rag_used ? '已结合法律知识库' : '未获得知识库支持' }}
      </span>
    </div>

    <div class="conclusion">
      <div class="answer-label">结论</div>
      <div class="markdown-body" v-html="renderMarkdown(structure.conclusion)"></div>
    </div>

    <el-collapse v-model="openSections" class="answer-collapse">
      <el-collapse-item name="analysis">
        <template #title>
          <span class="answer-section-title"><el-icon><Document /></el-icon>分析</span>
        </template>
        <div class="markdown-body" v-html="renderMarkdown(structure.analysis)"></div>
      </el-collapse-item>

      <el-collapse-item name="basis">
        <template #title>
          <span class="answer-section-title">
            <el-icon><Reading /></el-icon>法律依据
            <span class="answer-count">{{ message.citations.length }}</span>
          </span>
        </template>
        <CitationList :citations="message.citations" />
      </el-collapse-item>

      <el-collapse-item v-if="structure.recommendations.length" name="rec">
        <template #title>
          <span class="answer-section-title"><el-icon><Check /></el-icon>处理建议</span>
        </template>
        <ol class="answer-list">
          <li v-for="(r, i) in structure.recommendations" :key="i">{{ r }}</li>
        </ol>
      </el-collapse-item>

      <el-collapse-item v-if="structure.missing_info.length" name="miss">
        <template #title>
          <span class="answer-section-title"><el-icon><QuestionFilled /></el-icon>需要补充的信息</span>
        </template>
        <ul class="answer-list">
          <li v-for="(r, i) in structure.missing_info" :key="i">{{ r }}</li>
        </ul>
      </el-collapse-item>
    </el-collapse>

    <div v-if="structure.risk_warning" class="answer-risk">
      <el-icon><WarningFilled /></el-icon>
      <span>{{ structure.risk_warning }}</span>
    </div>
  </div>
</template>

<style scoped>
.answer {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.answer-status {
  display: flex;
  align-items: center;
}

.answer-status-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  padding: 2px 9px;
  border-radius: 999px;
  border: 1px solid transparent;
}

.answer-status-tag .el-icon {
  font-size: 12px;
}

.answer-status-tag.is-ok {
  color: var(--ok);
  background: var(--ok-soft);
  border-color: color-mix(in srgb, var(--ok) 26%, transparent);
}

.answer-status-tag.is-neutral {
  color: var(--text-tertiary);
  background: var(--info-soft);
  border-color: var(--border);
}

.conclusion {
  background: var(--accent-soft);
  border-left: 3px solid var(--accent);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  padding: 11px 14px;
}

.answer-label {
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.08em;
  color: var(--accent);
  margin-bottom: 4px;
}

.answer-collapse {
  border: none;
}

.answer-collapse :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 38px;
  padding: 4px 10px;
  background: var(--panel-muted);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  margin-bottom: 6px;
  font-size: 12.5px;
}

.answer-collapse :deep(.el-collapse-item__header:hover) {
  border-color: var(--border-strong);
  background: var(--panel-hover);
}

.answer-collapse :deep(.el-collapse-item__wrap) {
  border: none;
}

.answer-collapse :deep(.el-collapse-item.is-active .el-collapse-item__wrap) {
  border: 1px solid var(--border);
  border-top: none;
  border-radius: 0 0 var(--radius-sm) var(--radius-sm);
  background: var(--panel-muted);
}

.answer-collapse :deep(.el-collapse-item__content) {
  padding: 2px 4px 10px;
}

.answer-section-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: var(--text-secondary);
}

.answer-section-title .el-icon {
  color: var(--accent);
  font-size: 14px;
}

.answer-count {
  font-size: 10.5px;
  color: var(--text-secondary);
  background: var(--panel-muted);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 0 6px;
  font-variant-numeric: tabular-nums;
}

.answer-list {
  margin: 0;
  padding-left: 20px;
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--text);
}

.answer-risk {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
  background: var(--warn-soft);
  border: 1px solid color-mix(in srgb, var(--warn) 22%, var(--border));
  border-radius: var(--radius-sm);
  padding: 8px 12px;
}

.answer-risk .el-icon {
  color: var(--warn);
  font-size: 13px;
  margin-top: 2px;
  flex-shrink: 0;
}
</style>