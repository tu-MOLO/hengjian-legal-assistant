<script setup lang="ts">
import { useTheme } from '../theme'

const { themeId, displayMode, themes, modeOptions, setTheme, setDisplayMode } = useTheme()
</script>

<template>
  <div class="theme-settings">
    <div class="theme-settings-block">
      <div class="theme-settings-label">主题</div>
      <div class="theme-cards">
        <button
          v-for="t in themes"
          :key="t.id"
          class="theme-card"
          :class="{ active: themeId === t.id }"
          @click="setTheme(t.id)"
        >
          <span class="theme-preview">
            <span class="preview-half" :style="{ background: t.light[0] }">
              <span class="mini-card" :style="{ background: t.light[1] }">
                <span class="mini-line" :style="{ background: t.light[2] }" />
                <span class="mini-line short" :style="{ background: t.light[2] }" />
                <span class="mini-dot" :style="{ background: t.light[3] }" />
              </span>
            </span>
            <span class="preview-half is-dark" :style="{ background: t.dark[0] }">
              <span class="mini-card" :style="{ background: t.dark[1] }">
                <span class="mini-line" :style="{ background: t.dark[2] }" />
                <span class="mini-line short" :style="{ background: t.dark[2] }" />
                <span class="mini-dot" :style="{ background: t.dark[3] }" />
              </span>
            </span>
          </span>
          <span class="theme-card-meta">
            <b>{{ t.name }}</b>
            <span>{{ t.tagline }}</span>
          </span>
          <el-icon v-if="themeId === t.id" class="theme-check"><CircleCheckFilled /></el-icon>
        </button>
      </div>
    </div>

    <div class="theme-settings-block">
      <div class="theme-settings-label">显示模式</div>
      <div class="mode-seg">
        <button
          v-for="m in modeOptions"
          :key="m.id"
          class="mode-btn"
          :class="{ active: displayMode === m.id }"
          @click="setDisplayMode(m.id)"
        >
          <el-icon><component :is="m.icon" /></el-icon>
          <span>{{ m.label }}</span>
        </button>
      </div>
      <p class="theme-note">
        切换立即生效。主题与显示模式分别保存，刷新页面后保持；选择“跟随系统”时会自动响应系统深浅色变化。
      </p>
    </div>
  </div>
</template>

<style scoped>
.theme-settings {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.theme-settings-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
  margin-bottom: 10px;
}

.theme-cards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.theme-card {
  position: relative;
  display: flex;
  flex-direction: column;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  overflow: hidden;
  cursor: pointer;
  text-align: left;
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast);
}

.theme-card:hover {
  border-color: var(--border-strong);
}

.theme-card.active {
  border-color: var(--accent);
  box-shadow: var(--focus-ring);
}

.theme-preview {
  display: flex;
  height: 62px;
}

.preview-half {
  flex: 1;
  padding: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
}

.mini-card {
  width: 100%;
  height: 100%;
  border-radius: 4px;
  padding: 6px 7px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.06);
  position: relative;
}

.preview-half.is-dark {
  border-left: 1px solid var(--border);
}

.preview-half.is-dark .mini-card {
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.09);
}

.mini-line {
  display: block;
  height: 4px;
  width: 62%;
  border-radius: 2px;
  opacity: 0.95;
}

.mini-line.short {
  width: 40%;
  opacity: 0.6;
}

.mini-dot {
  position: absolute;
  right: 6px;
  bottom: 6px;
  width: 7px;
  height: 7px;
  border-radius: 2px;
}

.theme-card-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 9px 11px 11px;
}

.theme-card-meta b {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text);
}

.theme-card-meta span {
  font-size: 10.5px;
  color: var(--text-tertiary);
  line-height: 1.4;
}

.theme-check {
  position: absolute;
  top: 6px;
  right: 6px;
  font-size: 16px;
  color: var(--accent);
  background: var(--panel);
  border-radius: 50%;
}

.mode-seg {
  display: inline-flex;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
  background: var(--panel-muted);
}

.mode-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border: none;
  border-right: 1px solid var(--border);
  background: transparent;
  color: var(--text-secondary);
  font-size: 12.5px;
  cursor: pointer;
  transition: background-color var(--transition-fast), color var(--transition-fast);
}

.mode-btn:last-child {
  border-right: none;
}

.mode-btn:hover {
  background: var(--panel-hover);
  color: var(--text);
}

.mode-btn.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}

.mode-btn .el-icon {
  font-size: 14px;
}

.theme-note {
  margin-top: 10px;
  font-size: 11.5px;
  color: var(--text-tertiary);
  line-height: 1.6;
}

@media (max-width: 900px) {
  .theme-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 520px) {
  .theme-cards {
    grid-template-columns: 1fr 1fr;
  }

  .mode-seg {
    display: flex;
    width: 100%;
  }

  .mode-btn {
    flex: 1;
    justify-content: center;
    padding: 8px 6px;
  }
}
</style>