<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { settingsApi } from './api'
import BrandMark from './components/BrandMark.vue'
import SidebarHistory from './components/SidebarHistory.vue'
import { useTheme } from './theme'

type HistoryKind = 'review' | 'session'

interface NavItem {
  path: string
  label: string
  icon: string
  history?: HistoryKind
}

const route = useRoute()
const router = useRouter()
const { themeId, displayMode, resolvedMode, themes, modeOptions, setTheme, setDisplayMode } =
  useTheme()

const navGroups: { label: string; items: NavItem[] }[] = [
  {
    label: '工作空间',
    items: [
      { path: '/', label: '工作台', icon: 'HomeFilled' },
      { path: '/review', label: '合同审查', icon: 'Document', history: 'review' },
      { path: '/consultation', label: '法律咨询', icon: 'ChatDotRound', history: 'session' },
    ],
  },
  {
    label: '系统',
    items: [
      { path: '/knowledge', label: '法律知识库', icon: 'Collection' },
      { path: '/settings', label: '系统设置', icon: 'Setting' },
    ],
  },
]

const SIDEBAR_KEY = 'la_sidebar_collapsed'
const mobileNavOpen = ref(false)
const providerLabel = ref('')
const isMock = ref(false)
const sidebarCollapsed = ref(false)
const expandedHistory = ref<Record<HistoryKind, boolean>>({
  review: route.path.startsWith('/review'),
  session: route.path === '/consultation',
})

try {
  sidebarCollapsed.value = localStorage.getItem(SIDEBAR_KEY) === 'true'
} catch {}

const pageTitle = computed(() => (route.meta?.title as string) || '工作台')
const isConsultation = computed(() => route.name === 'consultation')
const pageGroup = computed(() =>
  route.path.startsWith('/knowledge') || route.path.startsWith('/settings') ? '系统' : '工作空间',
)

function isActive(path: string): boolean {
  if (path === '/') return route.path === '/'
  if (path === '/review') return route.path.startsWith('/review')
  return route.path.startsWith(path)
}

function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  try {
    localStorage.setItem(SIDEBAR_KEY, String(sidebarCollapsed.value))
  } catch {}
}

function toggleHistory(kind: HistoryKind) {
  expandedHistory.value[kind] = !expandedHistory.value[kind]
}

function newReview() {
  expandedHistory.value.review = true
  router.push({ path: '/review', query: { new: String(Date.now()) } })
}

function newSession() {
  expandedHistory.value.session = true
  router.push({ path: '/consultation', query: { new: String(Date.now()) } })
}

function handleNavClick(item: { path: string }, event: MouseEvent) {
  if (item.path !== '/consultation' || route.name !== 'consultation') return
  event.preventDefault()
  window.dispatchEvent(new Event('la:new-consultation'))
  if (route.query.session || route.query.new) {
    router.replace({ path: '/consultation' })
  }
}

function preloadHistoryPages() {
  Promise.allSettled([import('./views/ReviewResultView.vue'), import('./views/ConsultationView.vue')])
}

watch(
  () => route.fullPath,
  () => {
    mobileNavOpen.value = false
  },
)

watch(
  () => route.path,
  (path) => {
    if (path.startsWith('/review')) expandedHistory.value.review = true
    if (path === '/consultation') expandedHistory.value.session = true
  },
)

onMounted(() => {
  window.setTimeout(preloadHistoryPages, 800)
})

async function loadProviderLabel() {
  try {
    const s = await settingsApi.getModel()
    isMock.value = s.llm_provider === 'mock'
    providerLabel.value = s.llm_provider === 'mock' ? '模拟模型服务正常' : `${s.llm_model} 已配置`
  } catch {
    providerLabel.value = '模型服务状态未知'
  }
}

onMounted(loadProviderLabel)

// 切换或编辑模型后由设置页、咨询页广播，顶栏状态随之刷新
onMounted(() => {
  window.addEventListener('la:model-changed', loadProviderLabel)
})
onBeforeUnmount(() => {
  window.removeEventListener('la:model-changed', loadProviderLabel)
})
</script>

<template>
  <div
    class="app-shell"
    :class="{
      'sidebar-collapsed': sidebarCollapsed,
      'has-workbench': route.name === 'review-result' || route.name === 'review',
    }"
  >
    <aside class="app-sidebar">
      <div class="brand">
        <span class="brand-mark"><BrandMark /></span>
        <span class="brand-text">
          <span class="brand-name">衡鉴</span>
          <span class="brand-sub">Legal Intelligence</span>
        </span>
      </div>

      <nav class="app-nav" aria-label="主导航">
        <div v-for="group in navGroups" :key="group.label" class="nav-group">
          <div class="nav-group-label">{{ group.label }}</div>
          <div v-for="item in group.items" :key="item.path" class="nav-entry-group">
            <div class="nav-entry" :class="{ 'has-history': item.history, 'is-active': isActive(item.path) }">
              <router-link
                :to="item.path"
                class="nav-item"
                :class="{ active: isActive(item.path) }"
                :aria-current="isActive(item.path) ? 'page' : undefined"
                :title="sidebarCollapsed ? item.label : undefined"
                @click="handleNavClick(item, $event)"
              >
                <el-icon><component :is="item.icon" /></el-icon>
                <span>{{ item.label }}</span>
              </router-link>
              <div v-if="item.history" class="nav-entry-actions">
                <button
                  class="nav-quick-create"

                  :title="item.history === 'review' ? '新建合同审查' : '新建会话'"
                  :aria-label="item.history === 'review' ? '新建合同审查' : '新建会话'"
                  @click="item.history === 'review' ? newReview() : newSession()"
                >
                  <el-icon><Plus /></el-icon>
                </button>
                <button
                  class="nav-history-toggle"
                  :aria-label="`${expandedHistory[item.history] ? '收起' : '展开'}${item.label}记录`"
                  :aria-expanded="expandedHistory[item.history]"
                  :aria-controls="`desktop-${item.history}-history`"
                  @click="toggleHistory(item.history)"
                >
                  <el-icon><component :is="expandedHistory[item.history] ? 'ArrowDown' : 'ArrowRight'" /></el-icon>
                </button>
              </div>
            </div>
            <SidebarHistory
              v-if="item.history && expandedHistory[item.history] && !sidebarCollapsed"
              :id="`desktop-${item.history}-history`"
              :kind="item.history"
            />
          </div>
        </div>
      </nav>

      <div class="sidebar-bottom">
        <div v-if="!sidebarCollapsed" class="app-footer-note">
          <strong>专业辅助，人工复核</strong>
          <span>分析结果仅供律师工作参考，请结合原始材料与现行法律核验。</span>
          <span class="app-footer-sign">© 2026 Molo</span>
        </div>
        <el-dropdown
          class="sidebar-theme-dropdown"
          trigger="click"
          :hide-on-click="false"
          placement="top-start"
        >
          <button class="sidebar-theme-btn" type="button" aria-label="外观设置" title="外观设置">
            <el-icon><component :is="resolvedMode === 'dark' ? 'Moon' : 'Sunny'" /></el-icon>
            <span v-if="!sidebarCollapsed">外观设置</span>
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
        <button
          class="sidebar-collapse-footer"
          :aria-label="sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'"
          :aria-pressed="sidebarCollapsed"
          :title="sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'"
          @click="toggleSidebar"
        >
          <el-icon><component :is="sidebarCollapsed ? 'Expand' : 'Fold'" /></el-icon>
          <span v-if="!sidebarCollapsed">收起侧边栏</span>
        </button>
      </div>
    </aside>

    <div class="app-main">
      <button
        v-if="isConsultation"
        class="mobile-menu-btn consultation-menu-btn"
        aria-label="打开导航"
        @click="mobileNavOpen = true"
      >
        <el-icon><Menu /></el-icon>
      </button>
      <header v-if="!isConsultation" class="app-topbar">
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
          <span v-if="providerLabel" class="model-chip" :class="{ 'is-mock': isMock }">
            <span class="dot" />
            <span class="chip-label">{{ providerLabel }}</span>
          </span>
        </div>
      </header>

      <main
        class="app-content"
        :class="{
          'is-consultation': route.name === 'consultation',
          'is-workbench': route.name === 'review-result' || route.name === 'review',
        }"
      >
        <router-view />
      </main>
    </div>

    <el-drawer
      v-model="mobileNavOpen"
      direction="ltr"
      size="280px"
      :with-header="false"
      class="mobile-nav-drawer"
    >
      <div class="mobile-nav">
        <div class="brand">
          <span class="brand-mark"><BrandMark /></span>
          <span class="brand-text">
            <span class="brand-name">衡鉴</span>
            <span class="brand-sub">Legal Intelligence</span>
          </span>
        </div>
        <nav class="app-nav" aria-label="移动端主导航">
          <div v-for="group in navGroups" :key="group.label" class="nav-group">
            <div class="nav-group-label">{{ group.label }}</div>
            <div v-for="item in group.items" :key="item.path" class="nav-entry-group">
              <div class="nav-entry" :class="{ 'has-history': item.history, 'is-active': isActive(item.path) }">
                <router-link
                  :to="item.path"
                  class="nav-item"
                  :class="{ active: isActive(item.path) }"
                  :aria-current="isActive(item.path) ? 'page' : undefined"
                >
                  <el-icon><component :is="item.icon" /></el-icon>
                  <span>{{ item.label }}</span>
                </router-link>
                <div v-if="item.history" class="nav-entry-actions">
                  <button
                    class="nav-quick-create"

                    :title="item.history === 'review' ? '新建合同审查' : '新建会话'"
                    :aria-label="item.history === 'review' ? '新建合同审查' : '新建会话'"
                    @click="item.history === 'review' ? newReview() : newSession()"
                  >
                    <el-icon><Plus /></el-icon>
                  </button>
                  <button
                    class="nav-history-toggle"
                    :aria-label="`${expandedHistory[item.history] ? '收起' : '展开'}${item.label}记录`"
                    :aria-expanded="expandedHistory[item.history]"
                    :aria-controls="`mobile-${item.history}-history`"
                    @click="toggleHistory(item.history)"
                  >
                    <el-icon><component :is="expandedHistory[item.history] ? 'ArrowDown' : 'ArrowRight'" /></el-icon>
                  </button>
                </div>
              </div>
              <SidebarHistory
                v-if="item.history && expandedHistory[item.history]"
                :id="`mobile-${item.history}-history`"
                :kind="item.history"
              />
            </div>
          </div>
        </nav>
        <div class="app-footer-note">
          <strong>专业辅助，人工复核</strong>
          <span>分析结果仅供律师工作参考，请结合原始材料与现行法律核验。</span>
          <span class="app-footer-sign">© 2026 Molo</span>
        </div>
      </div>
    </el-drawer>
  </div>
</template>