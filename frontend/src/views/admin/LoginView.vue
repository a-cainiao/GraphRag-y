<template>
  <div class="login-page">
    <el-card class="card">
      <h2>GraphRAG 管理后台</h2>
      <p class="tip">管理知识文档、查看图谱、审查反馈、补录知识</p>
      <el-input v-model="password" type="password" placeholder="管理密码（开发模式可直接进入）" show-password @keyup.enter="login" />
      <el-button type="primary" style="width: 100%; margin-top: 14px" :loading="loading" @click="login">
        进入后台
      </el-button>
      <el-link style="margin-top: 12px" href="/chat">← 返回客服对话</el-link>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { adminLogin } from '../../api/admin'

const router = useRouter()
const password = ref('')
const loading = ref(false)

async function login() {
  loading.value = true
  try {
    if (password.value) localStorage.setItem('admin_password', password.value)
    await adminLogin(password.value)
    router.push('/admin/documents')
  } catch (e: any) {
    localStorage.removeItem('admin_password')
    ElMessage.error(e?.response?.data?.detail || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}
.card {
  width: 380px;
  text-align: center;
}
.tip {
  color: #909399;
  font-size: 13px;
  margin-bottom: 18px;
}
</style>
