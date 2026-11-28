import { computed, readonly, ref } from 'vue'

export type ThemeId = 'firm' | 'saas' | 'ai' | 'warm'
export type DisplayMode = 'light' | 'dark' | 'system'
export type ResolvedMode = 'light' | 'dark'

export interface ThemeMeta {
  id: ThemeId
  name: string
  tagline: string
  /** 浅色模式缩略色板：[背景, 面板, 主色, 点缀色] */
  light: [string, string, string, string]
  /** 深色模式缩略色板 */
  dark: [string, string, string, string]
}

export const THEMES: ThemeMeta[] = [
  {
    id: 'saas',
    name: '极简 SaaS',
    tagline: '黑白灰 · 细边框 · 蓝色强调',
    light: ['#f7f7f5', '#ffffff', '#20201e', '#3e63dd'],
    dark: ['#121212', '#191919', '#edede8', '#8da2fb'],
  },
  {
    id: 'firm',
    name: '专业律所',
    tagline: '藏蓝 · 米白 · 金色点缀',
    light: ['#f3f1eb', '#fffefa', '#173e56', '#a57e3f'],
    dark: ['#10191f', '#18252c', '#b78d4e', '#c39b5e'],
  },
  {
    id: 'ai',
    name: 'AI 科技',
    tagline: '靛蓝 · 青色辅助 · 克制光感',
    light: ['#f3f6fc', '#ffffff', '#5145cd', '#078da5'],
    dark: ['#0c1120', '#141c32', '#8c83ff', '#55d8ed'],
  },
  {
    id: 'warm',
    name: '温和人文',
    tagline: '墨绿 · 暖白 · 暖棕点缀',
    light: ['#f4f2eb', '#fffdf8', '#315f50', '#aa6848'],
    dark: ['#151b17', '#1e2721', '#9abfa9', '#d29a79'],
  },
]

export const MODE_OPTIONS: { id: DisplayMode; label: string; icon: string }[] = [
  { id: 'light', label: '浅色', icon: 'Sunny' },
  { id: 'dark', label: '深色', icon: 'Moon' },
  { id: 'system', label: '跟随系统', icon: 'Monitor' },
]

const THEME_KEY = 'la_theme'
const MODE_KEY = 'la_mode'
const VALID_THEMES: ThemeId[] = ['firm', 'saas', 'ai', 'warm']
const VALID_MODES: DisplayMode[] = ['light', 'dark', 'system']

function readTheme(): ThemeId {
  try {
    const v = localStorage.getItem(THEME_KEY) as ThemeId | null
    if (v && VALID_THEMES.includes(v)) return v
  } catch {
    /* localStorage 不可用 */
  }
  return 'saas'
}

function readMode(): DisplayMode {
  try {
    const v = localStorage.getItem(MODE_KEY) as DisplayMode | null
    if (v && VALID_MODES.includes(v)) return v
  } catch {
    /* localStorage 不可用 */
  }
  return 'system'
}

const mql = typeof window !== 'undefined' ? window.matchMedia('(prefers-color-scheme: dark)') : null

const themeId = ref<ThemeId>(readTheme())
const displayMode = ref<DisplayMode>(readMode())
const systemPrefersDark = ref<boolean>(!!mql?.matches)

export const resolvedMode = computed<ResolvedMode>(() =>
  displayMode.value === 'system' ? (systemPrefersDark.value ? 'dark' : 'light') : displayMode.value,
)

function applyToDocument() {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  const resolved = resolvedMode.value
  root.dataset.theme = themeId.value
  root.dataset.mode = resolved
  root.classList.toggle('dark', resolved === 'dark')
  root.style.colorScheme = resolved
}

export function initTheme() {
  if (mql) {
    systemPrefersDark.value = mql.matches
    mql.addEventListener('change', (event) => {
      systemPrefersDark.value = event.matches
      if (displayMode.value === 'system') applyToDocument()
    })
  }
  applyToDocument()
}

export function setTheme(id: ThemeId) {
  if (!VALID_THEMES.includes(id)) return
  themeId.value = id
  try {
    localStorage.setItem(THEME_KEY, id)
  } catch {
    /* ignore */
  }
  applyToDocument()
}

export function setDisplayMode(mode: DisplayMode) {
  if (!VALID_MODES.includes(mode)) return
  displayMode.value = mode
  try {
    localStorage.setItem(MODE_KEY, mode)
  } catch {
    /* ignore */
  }
  applyToDocument()
}

export function useTheme() {
  return {
    themeId: readonly(themeId),
    displayMode: readonly(displayMode),
    resolvedMode,
    themes: THEMES,
    modeOptions: MODE_OPTIONS,
    setTheme,
    setDisplayMode,
  }
}