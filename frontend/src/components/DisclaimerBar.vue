<script setup lang="ts">
withDefaults(
  defineProps<{ text?: string }>(),
  {
    text: '本结果仅供专业人员参考，须结合原始材料及现行有效法律进行人工复核。',
  },
)
</script>

<template>
  <div class="disclaimer-bar" role="note">
    <span class="disclaimer-icon">
      <el-icon><WarningFilled /></el-icon>
    </span>
    <span class="disclaimer-text">{{ text }}</span>
    <span class="disclaimer-slot"><slot /></span>
  </div>
</template>

<style scoped>
.disclaimer-bar {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  background: var(--warn-soft);
  border: 1px solid color-mix(in srgb, var(--warn) 28%, var(--border));
  border-radius: var(--radius-sm);
  padding: 9px 14px;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-secondary);
}

.disclaimer-icon {
  color: var(--warn);
  display: inline-flex;
  margin-top: 1px;
  flex-shrink: 0;
}

.disclaimer-icon .el-icon {
  font-size: 14px;
}

.disclaimer-text {
  flex: 1;
  min-width: 0;
}

.disclaimer-slot:empty {
  display: none;
}
</style>