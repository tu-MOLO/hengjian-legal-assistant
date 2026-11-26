<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    title?: string
    description?: string
    icon?: string
    compact?: boolean
  }>(),
  { title: '', description: '', icon: 'Files', compact: false },
)

const mainText = computed(() => props.title || props.description || '暂无内容')
const subText = computed(() => (props.title && props.description ? props.description : ''))
</script>

<template>
  <div class="empty-state" :class="{ 'is-compact': compact }">
    <span class="empty-icon">
      <el-icon><component :is="icon" /></el-icon>
    </span>
    <div class="empty-main">{{ mainText }}</div>
    <div v-if="subText" class="empty-sub">{{ subText }}</div>
    <div v-if="$slots.default" class="empty-action">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 44px 20px;
  color: var(--text-tertiary);
}

.empty-state.is-compact {
  padding: 22px 16px;
}

.empty-icon {
  width: 46px;
  height: 46px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--panel-muted);
  border: 1px solid var(--border);
  margin-bottom: 12px;
}

.empty-icon .el-icon {
  font-size: 22px;
  color: var(--text-tertiary);
}

.empty-main {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text-secondary);
}

.empty-sub {
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--text-tertiary);
  max-width: 360px;
  line-height: 1.6;
}

.empty-action {
  margin-top: 14px;
}

.is-compact .empty-icon {
  width: 36px;
  height: 36px;
  margin-bottom: 8px;
}

.is-compact .empty-icon .el-icon {
  font-size: 17px;
}
</style>