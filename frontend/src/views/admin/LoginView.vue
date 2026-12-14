<template>
  <main class="login">
    <article>
      <div class="top"><AmeLogo :size="42"/><ThemeSwitch/></div>
      <h1>Ame 管理台</h1>
      <p>管理知识库，查看对话与用户反馈</p>
      <el-alert v-if="route.query.expired" type="warning" :closable="false" title="登录已过期，请重新登录"/>
      <el-alert v-else-if="route.query.offline" type="warning" :closable="false" title="暂时无法连接服务，请稍后重试"/>
      <form @submit.prevent="login">
        <label for="admin-pass">管理密码</label>
        <el-input id="admin-pass" v-model="password" type="password" placeholder="输入管理密码" size="large" show-password autocomplete="current-password" />
        <el-button type="primary" size="large" native-type="submit" :loading="busy">进入管理台</el-button>
      </form>
      <RouterLink to="/chat"><ArrowLeft :size="16"/>返回客服对话</RouterLink>
    </article>
  </main>
</template>
<script setup lang="ts">
import { ElAlert, ElButton, ElInput } from 'element-plus'
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ArrowLeft } from 'lucide-vue-next'
import { adminLogin } from '../../api/admin'
import { report } from './admin'
import AmeLogo from '../../components/AmeLogo.vue'
import ThemeSwitch from '../../components/ThemeSwitch.vue'

const router = useRouter()
const route = useRoute()
const password = ref('')
const busy = ref(false)
async function login() {
  if (busy.value) return
  busy.value = true
  try {
    await adminLogin(password.value)
    const to = route.query.redirect
    await router.replace(typeof to === 'string' && to.startsWith('/admin/') && router.resolve(to).meta.requiresAdmin ? to : '/admin')
  } catch (e) { report(e) }
  finally { busy.value = false }
}
</script>
<style scoped>
.login { display:grid; min-height:100%; place-items:center; padding:16px; background:radial-gradient(ellipse at top,var(--ame-tint),transparent 72%),var(--ame-bg); color:var(--ame-text) }
article { width:min(100%,404px); padding:clamp(24px,5vw,36px); background:var(--ame-surface); border-radius:22px; box-shadow:0 20px 80px #0225230c; border:1px solid var(--ame-border) }
.top,a { display:flex; align-items:center; justify-content:space-between }
h1 { margin:24px 0 6px; font-size:26px }
p,a { font-size:14px; color:var(--ame-muted); margin:0 0 16px }
form { margin:24px 0; display:grid; gap:10px; font-size:14px }
.el-button { margin-top:12px }
a { justify-content:center; gap:6px; text-decoration:none; margin:0 }
a:hover { color:var(--ame-brand) }
</style>
