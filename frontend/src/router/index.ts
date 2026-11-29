import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'dashboard', component: () => import('../views/DashboardView.vue'), meta: { title: '工作台' } },
  { path: '/review', name: 'review', component: () => import('../views/ContractReviewView.vue'), meta: { title: '合同审查' } },
  { path: '/review/:id/legacy', name: 'review-result-legacy', component: () => import('../views/ReviewResultLegacyView.vue'), meta: { title: '审查结果（旧版）' } },
  { path: '/review/:id', name: 'review-result', component: () => import('../views/ReviewResultView.vue'), meta: { title: '审查工作台' } },
  { path: '/consultation', name: 'consultation', component: () => import('../views/ConsultationView.vue'), meta: { title: '法律咨询' } },
  { path: '/history', name: 'history', component: () => import('../views/HistoryView.vue'), meta: { title: '历史记录' } },
  { path: '/knowledge', name: 'knowledge', component: () => import('../views/KnowledgeBaseView.vue'), meta: { title: '知识库状态' } },
  { path: '/settings', name: 'settings', component: () => import('../views/SettingsView.vue'), meta: { title: '系统设置' } },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router