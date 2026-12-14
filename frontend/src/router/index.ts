import { createRouter, createWebHistory } from 'vue-router'
import { adminSession } from '../api/admin'
import { http } from '../api/http'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/chat' },
    { path: '/chat', name: 'chat', component: () => import('../views/ChatView.vue') },
    { path: '/admin/login', name: 'admin-login', component: () => import('../views/admin/LoginView.vue') },
    {
      path: '/admin',
      component: () => import('../layouts/AdminLayout.vue'),
      redirect: '/admin/stats',
      meta: { requiresAdmin: true },
      children: [
        { path: 'stats', component: () => import('../views/admin/StatsView.vue') },
        { path: 'documents', component: () => import('../views/admin/DocumentsView.vue') },
        { path: 'graph', component: () => import('../views/admin/GraphView.vue') },
        { path: 'feedback', component: () => import('../views/admin/FeedbackView.vue') },
        { path: 'conversations', component: () => import('../views/admin/ConversationsView.vue') },
        { path: 'jobs', component: () => import('../views/admin/JobsView.vue') },
        { path: 'settings', component: () => import('../views/admin/SettingsView.vue') },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/chat' },
  ],
})

router.beforeEach(async (to) => {
  if (!to.meta.requiresAdmin) return
  try {
    const session = await adminSession()
    if (session.authenticated) {
      to.meta.devMode = session.dev_mode
      return
    }
  } catch {
    return { name: 'admin-login', query: { redirect: to.fullPath, offline: '1' } }
  }
  return { name: 'admin-login', query: { redirect: to.fullPath } }
})

http.interceptors.response.use(undefined, (error) => {
  const page = router.currentRoute.value
  if (error.response?.status === 401 && page.meta.requiresAdmin) {
    void router.replace({ name: 'admin-login', query: { redirect: page.fullPath, expired: '1' } })
  }
  return Promise.reject(error)
})

export default router
