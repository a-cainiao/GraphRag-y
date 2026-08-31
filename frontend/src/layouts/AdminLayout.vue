<template>
  <el-container class="layout">
    <el-aside width="200px">
      <div class="brand">GraphRAG 管理台</div>
      <el-menu router :default-active="$route.path" class="menu">
        <el-menu-item index="/admin/documents">📄 文档管理</el-menu-item>
        <el-menu-item index="/admin/graph">🕸️ 知识图谱</el-menu-item>
        <el-menu-item index="/admin/feedback">💬 反馈审查</el-menu-item>
        <el-menu-item index="/admin/stats">📊 数据统计</el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header class="header">
        <span>{{ title }}</span>
        <el-link href="/chat" type="primary">客服对话页 →</el-link>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const titles: Record<string, string> = {
  '/admin/documents': '知识文档管理（数据输入 → 模型抽取 → 图谱更新）',
  '/admin/graph': '知识图谱可视化与实体管理',
  '/admin/feedback': '反馈审查与知识补录（反馈优化闭环）',
  '/admin/stats': '数据统计与知识缺口',
}
const title = computed(() => titles[route.path] || '管理后台')
</script>

<style scoped>
.layout {
  height: 100%;
}
.brand {
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  color: #fff;
  background: #1d2b3a;
  font-size: 15px;
}
.el-aside {
  background: #263445;
}
.menu {
  border-right: none;
  background: #263445;
}
.menu :deep(.el-menu-item) {
  color: #cfd8e3;
}
.menu :deep(.el-menu-item.is-active) {
  background: #409eff;
  color: #fff;
}
.menu :deep(.el-menu-item:hover) {
  background: #33445c;
}
.header {
  background: #fff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #e4e7ed;
  font-weight: 600;
}
.main {
  background: #f5f7fa;
}
</style>
