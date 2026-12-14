<template>
  <div class="ops">
    <aside class="sidebar">
      <div class="brand"><AmeLogo :size="32" /><strong>Ame</strong><span>管理台</span></div>
      <nav aria-label="管理菜单">
        <template v-for="item in menu" :key="item.path">
          <small v-if="item.group">{{ item.group }}</small>
          <RouterLink :to="'/admin/' + item.path"><component :is="item.icon" :size="18"/>{{ item.label }}</RouterLink>
        </template>
      </nav>
      <div class="account">
        <span class="ops-icon"><ShieldCheck :size="18"/></span>
        <div>管理员<div class="ops-note">{{ route.meta.devMode ? '开发模式' : '已登录' }}</div></div>
        <button v-if="!route.meta.devMode" class="ops-icon-btn" title="退出登录" aria-label="退出登录" @click="logout"><LogOut :size="17"/></button>
      </div>
    </aside>
    <div class="workspace">
      <header class="bar">
        <button class="ops-icon-btn mobile" aria-label="管理菜单" @click="open = true"><Menu :size="20"/></button>
        <span class="desktop">管理台</span><ChevronRight :size="14" class="desktop"/>
        <span class="section-name">{{ current?.label }}</span>
        <div class="ops-row">
          <ThemeSwitch />
          <RouterLink to="/chat" class="back"><MessagesSquare :size="16"/>客服对话</RouterLink>
        </div>
      </header>
      <main ref="main"><div class="view"><RouterView /></div></main>
    </div>
    <el-drawer v-model="open" direction="ltr" size="min(276px,90vw)" title="管理菜单" class="ops-menu">
      <nav aria-label="管理菜单">
        <template v-for="item in menu" :key="item.path">
          <small v-if="item.group">{{ item.group }}</small>
          <RouterLink :to="'/admin/' + item.path" @click="open = false"><component :is="item.icon" :size="18"/>{{ item.label }}</RouterLink>
        </template>
        <small v-if="route.meta.devMode">开发模式</small>
        <el-button v-else text @click="logout"><LogOut :size="16"/>退出登录</el-button>
      </nav>
    </el-drawer>
  </div>
</template>
<script setup lang="ts">
import { ElButton, ElDrawer } from 'element-plus'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChartNoAxesCombined, Files, Network, MessagesSquare, MessageCircleMore, ListChecks, SlidersHorizontal, ThumbsUp, Menu, LogOut, ChevronRight, ShieldCheck } from 'lucide-vue-next'
import AmeLogo from '../components/AmeLogo.vue'
import ThemeSwitch from '../components/ThemeSwitch.vue'
import { adminLogout } from '../api/admin'
import { report } from '../views/admin/admin'
import './admin.css'

const menu = [
  { path: 'stats', label: '数据概览', icon: ChartNoAxesCombined },
  { path: 'documents', label: '知识文档', icon: Files, group: '知识库' },
  { path: 'graph', label: '知识图谱', icon: Network },
  { path: 'jobs', label: '任务中心', icon: ListChecks },
  { path: 'conversations', label: '对话管理', icon: MessageCircleMore, group: '客服运营' },
  { path: 'feedback', label: '反馈管理', icon: ThumbsUp },
  { path: 'settings', label: '系统设置', icon: SlidersHorizontal, group: '系统' },
]
const open = ref(false)
const route = useRoute()
const router = useRouter()
const main = ref<HTMLElement>()
const current = computed(() => menu.find((item) => route.path === '/admin/' + item.path))
watch(() => route.path, () => main.value?.scrollTo(0, 0))
async function logout() {
  try {
    await adminLogout()
    await router.replace('/admin/login')
  } catch (e) { report(e) }
}
</script>
<style scoped>
.ops { height: 100%; display: flex; background: var(--ame-bg); color: var(--ame-text); font: inherit; font-size: 14px }
.sidebar { width: 218px; display: flex; flex-direction: column; background: var(--ame-surface); border-right: 1px solid var(--ame-border); overflow: auto; padding: 0 14px; flex-shrink: 0 }
.brand, .account, .bar, .back, nav a { display: flex; align-items: center; gap: 10px }
.brand { margin: 20px 10px 30px; color: var(--ame-muted); font-size: 13px }
.brand strong { color: var(--ame-text); font-size: 22px; letter-spacing: -.7px }
nav { flex: 1; padding-bottom: 24px }
nav small { display:block; margin: 24px 12px 8px; color: var(--ame-muted); font-size: 12px }
nav a { color: var(--ame-muted); text-decoration: none; margin: 4px 0; border-radius: 10px; padding: 12px 14px; line-height: 1.4 }
nav a:hover { background: var(--ame-bg); color: var(--ame-text) }
nav a.router-link-active { background: var(--ame-tint); color: var(--ame-brand); font-weight: 600 }
.account { border-top: 1px solid var(--ame-border); padding: 18px 6px }
.account button { margin-left:auto }
.workspace { min-width: 0; flex: 1; display: flex; flex-direction: column }
.bar { height: 64px; flex: none; padding: 0 clamp(20px,3vw,46px); background: var(--ame-surface); border-bottom: 1px solid var(--ame-border); color: var(--ame-muted); font-size: 13px }
.section-name { color: var(--ame-text); font-weight: 500 }
.bar .ops-row { margin-left: auto }
.back { color: var(--ame-text); text-decoration:none; gap: 6px; padding: 8px; border-radius: 8px }
.back:hover { background: var(--ame-tint); color: var(--ame-brand) }
main { flex: 1; overflow: auto }
.view { padding: 28px clamp(20px,3vw,46px) 46px; max-width: 1510px; margin: auto; container-type: inline-size }
.ops .mobile { display: none }
@media(max-width:880px) {
 .sidebar, .desktop { display: none }
 .ops .mobile { display: inline-flex }
 .bar { height: 56px; padding: 0 12px; gap:4px }
 .view { padding: 18px 14px 36px }
}
</style>
