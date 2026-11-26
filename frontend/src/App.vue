<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { settingsApi } from './api'
import { useTheme } from './theme'

const route = useRoute()
const { themeId, displayMode, resolvedMode, themes, modeOptions, setTheme, setDisplayMode } =
  useTheme()

const navGroups = [
  {
    label: '工作空间',
    items: [
      { path: '/', label: '工作台', icon: 'HomeFilled' },
      { path: '/review', label: '合同审查', icon: 'Document' },
      { path: '/consultation', label: '法律咨询', icon: 'ChatDotRound' },
      { path: '/history', label: '历史记录', icon: 'Clock' },
    ],
  },
  {
    label: '系统',
    items: [
      { path: '/knowledge', label: '法律知识库', icon: 'Collection' },
      { path: '/settings', label: '模型设置', icon: 'Setting' },
    ],
  },
]

const mobileNavOpen = ref(false)
const providerLabel = ref('模型服务检测中')
const isMock = ref(false)

const pageTitle = computed(() => (route.meta?.title as string) || '工作台')
const pageGroup = computed(() =>
  route.path.startsWith('/knowledge') || route.path.startsWith('/settings') ? '系统' : '工作空间',
)

function isActive(path: string): boolean {
  if (path === '/') return route.path === '/'
  if (path === '/review') return route.path.startsWith('/review')
  return route.path.startsWith(path)
}

watch(
  () => route.fullPath,
  () => {
    mobileNavOpen.value = false
  },
)

onMounted(async () => {
  try {
    const s = await settingsApi.getModel()
    isMock.value = s.llm_provider === 'mock'
    providerLabel.value = s.llm_provider === 'mock' ? '模拟模型服务正常' : `${s.llm_model} 已配置`
  } catch {
    providerLabel.value = '模型服务状态未知'
  }
})
</script>

<template>
  <div class="app-shell">
    <aside class="app-sidebar">
      <div class="brand">
        <span class="brand-mark">衡</span>
        <span class="brand-text">
          <span class="brand-name">衡鉴</span>
          <span class="brand-sub">Legal Intelligence</span>
        </span>
      </div>

      <nav class="app-nav" aria-label="主导航">
        <div v-for="group in navGroups" :key="group.label" class="nav-group">
          <div class="nav-group-label">{{ group.label }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            :class="{ active: isActive(item.path) }"
            :aria-current="isActive(item.path) ? 'page' : undefined"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.label }}</span>
          </router-link>
        </div>
      </nav>

      <div class="app-footer-note">
        <strong>专业辅助，人工复核</strong>
        <span>分析结果仅供律师工作参考，请结合原始材料与现行法律核验。</span>
      </div>
    </aside>

    <div class="app-main">
      <header class="app-topbar">
        <button class="mobile-menu-btn" aria-label="打开导航" @click="mobileNavOpen = true">
          <el-icon><Menu /></el-icon>
        </button>

        <div class="topbar-breadcrumb" aria-label="当前位置">
          <span>{{ pageGroup }}</span>
          <span class="crumb-separator">/</span>
          <strong>{{ pageTitle }}</strong>
        </div>

        <div class="topbar-spacer" />

        <div class="topbar-right">
          <span class="model-chip" :class="{ 'is-mock': isMock }">
            <span class="dot" />
            <span class="chip-label">{{ providerLabel }}</span>
          </span>

          <el-dropdown trigger="click" :hide-on-click="false" placement="bottom-end">
            <button class="topbar-icon-btn" aria-label="外观设置" title="外观设置">
              <el-icon><component :is="resolvedMode === 'dark' ? 'Moon' : 'Sunny'" /></el-icon>
            </button>
            <template #dropdown>
              <div class="theme-panel">
                <div class="theme-panel-title">主题</div>
                <div class="mini-theme-grid">
                  <button
                    v-for="t in themes"
                    :key="t.id"
                    class="mini-theme"
                    :class="{ active: themeId === t.id }"
                    @click.stop="setTheme(t.id)"
                  >
                    <span class="mini-swatch">
                      <i :style="{ background: t.light[0] }" />
                      <i :style="{ background: t.light[2] }" />
                      <i :style="{ background: t.dark[1] }" />
                    </span>
                    <span>{{ t.name }}</span>
                  </button>
                </div>
                <div class="theme-panel-title">显示模式</div>
                <div class="mini-mode">
                  <button
                    v-for="m in modeOptions"
                    :key="m.id"
                    :class="{ active: displayMode === m.id }"
                    @click.stop="setDisplayMode(m.id)"
                  >
                    <el-icon><component :is="m.icon" /></el-icon>
                    {{ m.label }}
                  </button>
                </div>
              </div>
            </template>
          </el-dropdown>
        </div>
      </header>

      <main class="app-content">
        <router-view />
      </main>
    </div>

    <el-drawer
      v-model="mobileNavOpen"
      direction="ltr"
      size="264px"
      :with-header="false"
      class="mobile-nav-drawer"
    >
      <div class="mobile-nav">
        <div class="brand">
          <span class="brand-mark">衡</span>
          <span class="brand-text">
            <span class="brand-name">衡鉴</span>
            <span class="brand-sub">Legal Intelligence</span>
          </span>
        </div>
        <nav class="app-nav" aria-label="移动端主导航">
          <div v-for="group in navGroups" :key="group.label" class="nav-group">
            <div class="nav-group-label">{{ group.label }}</div>
            <router-link
              v-for="item in group.items"
              :key="item.path"
              :to="item.path"
              class="nav-item"
              :class="{ active: isActive(item.path) }"
              :aria-current="isActive(item.path) ? 'page' : undefined"
            >
              <el-icon><component :is="item.icon" /></el-icon>
              <span>{{ item.label }}</span>
            </router-link>
          </div>
        </nav>
        <div class="app-footer-note">
          <strong>专业辅助，人工复核</strong>
          <span>分析结果仅供律师工作参考，请结合原始材料与现行法律核验。</span>
        </div>
      </div>
    </el-drawer>
  </div>
</template>