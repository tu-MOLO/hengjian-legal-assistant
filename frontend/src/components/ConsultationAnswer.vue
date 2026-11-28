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
  gap: 16px;
}

.answer-status {
  display: flex;
  align-items: center;
}

.answer-status-tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  font-size: 11.5px;
  border: 1px solid transparent;
  border-radius: 999px;
}

.answer-status-tag .el-icon {
  font-size: 13px;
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
  padding: 16px 18px;
  background: var(--accent-soft);
  border-left: 3px solid var(--accent);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
}

.answer-label {
  margin-bottom: 7px;
  color: var(--accent);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
}

.answer-collapse {
  border: none;
}

.answer-collapse :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 46px;
  margin-bottom: 8px;
  padding: 8px 14px;
  font-size: 13px;
  background: var(--panel-muted);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}

.answer-collapse :deep(.el-collapse-item__header:hover) {
  background: var(--panel-hover);
  border-color: var(--border-strong);
}

.answer-collapse :deep(.el-collapse-item__wrap) {
  border: none;
}

.answer-collapse :deep(.el-collapse-item.is-active .el-collapse-item__wrap) {
  background: var(--panel-muted);
  border: 1px solid var(--border);
  border-top: none;
  border-radius: 0 0 var(--radius-sm) var(--radius-sm);
}

.answer-collapse :deep(.el-collapse-item__content) {
  padding: 4px 10px 16px;
}

.answer-section-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--text-secondary);
  font-weight: 600;
}

.answer-section-title .el-icon {
  color: var(--accent);
  font-size: 15px;
}

.answer-count {
  padding: 1px 7px;
  color: var(--text-secondary);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
  background: var(--panel-muted);
  border: 1px solid var(--border);
  border-radius: 999px;
}

.answer-list {
  margin: 0;
  padding-left: 22px;
  color: var(--text);
  font-size: 14px;
  line-height: 1.9;
}

.answer-risk {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 12px 14px;
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 1.75;
  background: var(--warn-soft);
  border: 1px solid color-mix(in srgb, var(--warn) 22%, var(--border));
  border-radius: var(--radius-sm);
}

.answer-risk .el-icon {
  flex-shrink: 0;
  margin-top: 3px;
  color: var(--warn);
  font-size: 14px;
}

@media (max-width: 640px) {
  .answer {
    gap: 13px;
  }

  .conclusion {
    padding: 13px 14px;
  }

  .answer-collapse :deep(.el-collapse-item__content) {
    padding: 3px 5px 12px;
  }
}
</style>