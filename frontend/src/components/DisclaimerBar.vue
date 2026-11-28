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
  display: block;
  padding: 0;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.6;
  text-align: center;
  background: none;
  border: 0;
}

.disclaimer-icon {
  display: none;
}

.disclaimer-text {
  display: inline;
}

.disclaimer-slot:empty {
  display: none;
}
</style>