<template>
  <div class="conversation-list">
    <div class="header">
      <span>会话记录</span>
      <el-button size="small" type="primary" plain @click="$emit('new')">+ 新会话</el-button>
    </div>
    <div
      v-for="c in conversations"
      :key="c.id"
      class="item"
      :class="{ active: c.id === currentId }"
      @click="$emit('open', c.id)"
    >
      <div class="title">{{ c.title }}</div>
      <div class="actions">
        <el-icon class="del" @click.stop="$emit('remove', c.id)"><Delete /></el-icon>
      </div>
    </div>
    <el-empty v-if="!conversations.length" description="暂无会话" :image-size="60" />
  </div>
</template>

<script setup lang="ts">
import { Delete } from '@element-plus/icons-vue'
import type { Conversation } from '../types'

defineProps<{ conversations: Conversation[]; currentId: number | null }>()
defineEmits<{ (e: 'open', id: number): void; (e: 'new'): void; (e: 'remove', id: number): void }>()
</script>

<style scoped>
.conversation-list {
  width: 220px;
  background: #fff;
  border-right: 1px solid #e4e7ed;
  display: flex;
  flex-direction: column;
  overflow-y: auto;
}
.header {
  padding: 14px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-weight: 600;
  border-bottom: 1px solid #f0f2f5;
}
.item {
  padding: 10px 14px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #fafafa;
}
.item:hover {
  background: #f5f7fa;
}
.item.active {
  background: #ecf5ff;
}
.title {
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}
.del {
  color: #c0c4cc;
  display: none;
}
.item:hover .del {
  display: block;
}
.del:hover {
  color: #f56c6c;
}
</style>
