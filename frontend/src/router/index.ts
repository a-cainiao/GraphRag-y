import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/chat' },
    { path: '/chat', name: 'chat', component: () => import('../views/ChatView.vue') },
    { path: '/admin/login', name: 'admin-login', component: () => import('../views/admin/LoginView.vue') },
    {
      path: '/admin',
      component: () => import('../layouts/AdminLayout.vue'),
      redirect: '/admin/documents',
      children: [
        { path: 'documents', name: 'admin-documents', component: () => import('../views/admin/DocumentsView.vue') },
        { path: 'graph', name: 'admin-graph', component: () => import('../views/admin/GraphView.vue') },
        { path: 'feedback', name: 'admin-feedback', component: () => import('../views/admin/FeedbackView.vue') },
        { path: 'stats', name: 'admin-stats', component: () => import('../views/admin/StatsView.vue') },
      ],
    },
  ],
})

export default router
