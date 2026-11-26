<script setup lang="ts">
import type { RiskLevel } from '../types'
import { RISK_LEVEL_LABEL } from '../types'

defineProps<{ level: RiskLevel; label?: string }>()

const ICONS: Record<RiskLevel, string> = {
  high: 'WarningFilled',
  medium: 'Warning',
  low: 'InfoFilled',
  info: 'InfoFilled',
}

const FULL_LABEL: Record<RiskLevel, string> = {
  high: '高风险',
  medium: '中风险',
  low: '低风险',
  info: '提示',
}
</script>

<template>
  <span class="risk-badge" :class="`risk-${level}`" :title="FULL_LABEL[level]">
    <el-icon><component :is="ICONS[level]" /></el-icon>
    <span>{{ label || RISK_LEVEL_LABEL[level] }}</span>
  </span>
</template>