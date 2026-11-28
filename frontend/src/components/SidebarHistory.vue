<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { consultationsApi, contractsApi } from '../api'

type HistoryKind = 'review' | 'session'

interface HistoryItem {
  id: string
  title: string
  timestamp: number
  to: string
}

const props = defineProps<{ kind: HistoryKind }>()
const route = useRoute()
const router = useRouter()
const items = ref<HistoryItem[]>([])
const loading = ref(true)
const loadFailed = ref(false)
const removingId = ref('')

async function load() {
  if (!items.value.length) loading.value = true
  loadFailed.value = false
  try {
    if (props.kind === 'review') {
      const reviews = await contractsApi.list()
      items.value = reviews.map((review) => ({
        id: review.id,
        title: review.title,
        timestamp: new Date(review.created_at).getTime(),
        to: `/review/${review.id}`,
      }))
    } else {
      const sessions = await consultationsApi.list()
      items.value = sessions
        .filter((session) => session.message_count > 0)
        .map((session) => ({
          id: session.id,
          title: session.title,
          timestamp: new Date(session.updated_at).getTime(),
          to: `/consultation?session=${encodeURIComponent(session.id)}`,
        }))
    }
    items.value.sort((a, b) => b.timestamp - a.timestamp)
    items.value = items.value.slice(0, 6)
  } catch {
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}

function isActive(item: HistoryItem): boolean {
  if (props.kind === 'review') return route.path === `/review/${item.id}`
  return route.path === '/consultation' && route.query.session === item.id
}

async function removeItem(item: HistoryItem) {
  const isReview = props.kind === 'review'
  try {
    await ElMessageBox.confirm(
      `确定删除${isReview ? '该审查记录' : '该咨询会话'}“${item.title}”吗？此操作不可恢复。`,
      isReview ? '删除审查记录' : '删除会话',
      { type: 'warning', confirmButtonText: '确定删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  removingId.value = item.id
  try {
    if (isReview) await contractsApi.remove(item.id)
    else await consultationsApi.remove(item.id)
    items.value = items.value.filter((entry) => entry.id !== item.id)
    if (isActive(item) && isReview) await router.push('/review')
    window.dispatchEvent(new Event('la:history-refresh'))
    ElMessage.success('已删除')
  } catch (error) {
    ElMessage.error((error as Error).message || '删除失败')
  } finally {
    removingId.value = ''
  }
}


watch(
  () => route.fullPath,
  () => {
    load()
  },
)

onMounted(() => {
  load()
  window.addEventListener('la:history-refresh', load)
})

onUnmounted(() => {
  window.removeEventListener('la:history-refresh', load)
})
</script>

<template>
  <section class="sidebar-history-list" :aria-label="props.kind === 'review' ? '合同审查记录' : '法律咨询记录'">
    <span v-if="loading" class="sidebar-history-empty">正在读取…</span>
    <span v-else-if="loadFailed" class="sidebar-history-empty">记录暂时无法读取</span>
    <span v-else-if="!items.length" class="sidebar-history-empty">暂无记录</span>
    <div
      v-for="item in items"
      v-else
      :key="item.id"
      class="sidebar-history-row"
      :class="{ active: isActive(item) }"
    >
      <router-link :to="item.to" class="sidebar-history-item" :title="item.title">
        {{ item.title }}
      </router-link>
      <button
        class="sidebar-history-delete"
        :class="{ 'is-removing': removingId === item.id }"
        :disabled="removingId === item.id"
        :aria-label="`删除${props.kind === 'review' ? '审查记录' : '咨询会话'}：${item.title}`"
        :title="props.kind === 'review' ? '删除审查记录' : '删除会话'"
        @click.stop="removeItem(item)"
      >
        <el-icon><Delete /></el-icon>
      </button>
    </div>
  </section>
</template>

<style scoped>
.sidebar-history-list {
  margin: 0 0 7px 22px;
  padding: 2px 0 3px 10px;
  border-left: 1px solid var(--sidebar-border);
}

.sidebar-history-row {
  display: flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
}

.sidebar-history-item {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  padding: 6px 4px 6px 8px;
  color: var(--sidebar-muted);
  font-size: 11.5px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: color var(--transition-fast);
}

.sidebar-history-item:hover {
  color: var(--sidebar-active-text);
  text-decoration: none;
}

.sidebar-history-row.active .sidebar-history-item {
  color: var(--sidebar-active-bar);
  font-weight: 600;
}

.sidebar-history-delete {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  padding: 0;
  color: var(--sidebar-muted);
  background: transparent;
  border: 0;
  border-radius: calc(var(--radius-sm) - 3px);
  cursor: pointer;
  opacity: 0.55;
  transition: color var(--transition-fast), background-color var(--transition-fast), opacity var(--transition-fast);
}

.sidebar-history-row:hover .sidebar-history-delete,
.sidebar-history-delete:focus-visible {
  opacity: 1;
}

.sidebar-history-delete:hover {
  color: #e8897d;
  background: color-mix(in srgb, var(--danger) 16%, transparent);
}

.sidebar-history-delete.is-removing {
  cursor: wait;
  opacity: 0.35;
}

.sidebar-history-delete .el-icon {
  font-size: 12px;
}

.sidebar-history-empty {
  display: block;
  padding: 6px 8px;
  overflow: hidden;
  color: var(--sidebar-muted);
  font-size: 11px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>